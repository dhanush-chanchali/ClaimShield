"""ClaimShield Model Microservice — FastAPI OpenAPI Service (Port 8002, Release v1.0 / CO6).

Exposes:
- `GET  /health`
- `POST /v1/route`           — Learned 3-tier query/item router with strict Privacy Mode override
- `POST /v1/tools/execute`   — Controlled allow-listed Python tools (`calc_bill_totals`, `detect_duplicate_charges`,
                               `calc_proportionate_deduction`, `check_irdai_non_payable`)
- `POST /v1/generate`        — Provider-agnostic LLM invocation (enforcing local-only in Privacy Mode)
- `POST /v1/appeal/generate` — Grounded multilingual Appeal Letter generator (`en` / `te` / `hi`)
"""

from __future__ import annotations

import time
from typing import Any, Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationError

from prompts.registry import PromptRegistry
from services.model_service.audit_schemas import AppealDraft, AppealLanguageCode
from services.model_service.client import LLMClient, LLMConfig
from services.model_service.router import DEFAULT_ROUTER_ARTIFACT, LearnedRouter
from services.model_service.schemas import ChatMessage
from services.model_service.structured_output import (
    StructuredOutputRunner,
    safe_fallback_appeal_draft,
)
from services.model_service.tools import (
    ToolExecutor,
    ToolNotAllowedError,
)
from services.observability import TraceManager, get_global_tracer


class RouteRequest(BaseModel):
    query: str = Field(..., min_length=2)
    bill_context: str = ""
    privacy_mode: bool = False


class RouteResponse(BaseModel):
    trace_id: str
    target_tier: str
    raw_predicted_tier: str
    confidence: float
    probabilities: dict[str, float]
    privacy_override: bool
    estimated_cost_usd: float
    reason: str


class ToolExecuteRequest(BaseModel):
    tool_name: str = Field(..., min_length=2)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolExecuteResponse(BaseModel):
    trace_id: str
    tool_name: str
    result: dict[str, Any]
    latency_ms: float


class GenerateRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    top_k: int | None = Field(default=20, ge=1, le=500)
    top_p: float | None = Field(default=0.85, gt=0.0, le=1.0)
    max_tokens: int = Field(default=384, ge=1, le=4096)
    privacy_mode: bool = False
    provider_override: Literal["gemini", "openai", "groq", "ollama", "heuristic"] | None = None


class GenerateResponse(BaseModel):
    trace_id: str
    content: str
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: float
    estimated_cost_usd: float


class AppealGenerateRequest(BaseModel):
    bill_id: str = Field(..., min_length=2)
    policy_id: str = Field(..., min_length=2)
    language: AppealLanguageCode = "en"
    disputed_amount_inr: int = Field(..., ge=0)
    cited_clauses: list[str] = Field(default_factory=list)
    findings_summary: str = Field(..., min_length=5)
    privacy_mode: bool = False


class AppealGenerateResponse(BaseModel):
    trace_id: str
    appeal: AppealDraft
    attempts: int
    used_fallback: bool


def create_model_app(
    llm_client: LLMClient | None = None,
    router: LearnedRouter | None = None,
    tool_executor: ToolExecutor | None = None,
    tracer: TraceManager | None = None,
) -> FastAPI:
    """Create the ClaimShield Model, Router & Tool Microservice FastAPI app."""
    api = FastAPI(
        title="ClaimShield Model, Router & Tools Microservice",
        version="1.0.0",
        description="Provider-agnostic LLM client, learned 3-tier router, allow-listed math tools, and EN/TE/HI appeals.",
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    if llm_client is None:
        cfg = LLMConfig.from_env()
        cfg.provider = "heuristic"
        cfg.model = "claimshield-rule-v0.1"
        active_client = LLMClient(config=cfg)
    else:
        active_client = llm_client

    active_router = router or LearnedRouter(DEFAULT_ROUTER_ARTIFACT)
    active_tools = tool_executor or ToolExecutor()
    active_tracer = tracer or get_global_tracer()
    prompt_registry = PromptRegistry()

    @api.get("/health")
    def health() -> dict[str, object]:
        return {
            "service": "claimshield-model-service",
            "version": "1.0.0",
            "status": "ok",
            "provider": active_client.config.provider,
            "model": active_client.config.model,
            "allowed_tools": list(active_tools.allow_list),
            "prompt_versions": prompt_registry.list_versions(),
        }

    @api.post("/v1/route", response_model=RouteResponse)
    def route_query(
        req: RouteRequest,
        x_claimshield_trace_id: str | None = Header(default=None),
    ) -> RouteResponse:
        trace = active_tracer.start_trace(
            name="model.route",
            trace_id=x_claimshield_trace_id,
            privacy_mode=req.privacy_mode,
        )
        t0 = time.perf_counter()
        decision = active_router.route(
            query=req.query,
            bill_context=req.bill_context,
            privacy_mode=req.privacy_mode,
        )
        lat_ms = (time.perf_counter() - t0) * 1000.0
        trace.add_span(
            service="model_service",
            name="learned_router",
            latency_ms=lat_ms,
            metadata={"target_tier": decision.target_tier, "confidence": decision.confidence},
        )
        trace.finish(status="ok", route_tier=decision.target_tier)

        return RouteResponse(
            trace_id=trace.trace_id,
            target_tier=decision.target_tier,
            raw_predicted_tier=decision.raw_predicted_tier,
            confidence=decision.confidence,
            probabilities=decision.probabilities,
            privacy_override=decision.privacy_override,
            estimated_cost_usd=decision.estimated_cost_usd,
            reason=decision.reason,
        )

    @api.post("/v1/tools/execute", response_model=ToolExecuteResponse)
    def execute_tool(
        req: ToolExecuteRequest,
        x_claimshield_trace_id: str | None = Header(default=None),
    ) -> ToolExecuteResponse:
        trace = active_tracer.start_trace(
            name=f"tool.{req.tool_name}",
            trace_id=x_claimshield_trace_id,
        )
        t0 = time.perf_counter()
        try:
            result = active_tools.execute(req.tool_name, req.arguments)
        except ToolNotAllowedError as exc:
            trace.add_span(
                service="model_service",
                name=f"tool.{req.tool_name}",
                latency_ms=(time.perf_counter() - t0) * 1000.0,
                status="blocked",
            )
            trace.finish(status="blocked", route_tier="local_small_ft")
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValidationError as exc:
            trace.finish(status="validation_error", route_tier="local_small_ft")
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        lat_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        trace.add_span(
            service="model_service",
            name=f"tool.{req.tool_name}",
            latency_ms=lat_ms,
            metadata={"status": "ok"},
        )
        trace.finish(status="ok", route_tier="local_small_ft")

        return ToolExecuteResponse(
            trace_id=trace.trace_id,
            tool_name=req.tool_name,
            result=result,
            latency_ms=lat_ms,
        )

    @api.post("/v1/generate", response_model=GenerateResponse)
    def generate(
        req: GenerateRequest,
        x_claimshield_trace_id: str | None = Header(default=None),
    ) -> GenerateResponse:
        trace = active_tracer.start_trace(
            name="model.generate",
            trace_id=x_claimshield_trace_id,
            privacy_mode=req.privacy_mode,
        )
        client = active_client
        if req.privacy_mode and client.config.provider not in {"ollama", "heuristic"}:
            local_cfg = LLMConfig.from_env()
            local_cfg.provider = "heuristic"
            local_cfg.model = "claimshield-local-privacy-v1.0"
            client = LLMClient(config=local_cfg)

        resp = client.chat(
            messages=req.messages,
            temperature=req.temperature,
            top_k=req.top_k,
            top_p=req.top_p,
            max_tokens=req.max_tokens,
        )
        trace.add_span(
            service="model_service",
            name="llm_call",
            latency_ms=resp.latency_ms,
            tokens_in=resp.tokens_in,
            tokens_out=resp.tokens_out,
            cost_usd=resp.estimated_cost_usd,
            metadata={"provider": resp.provider, "model": resp.model},
        )
        trace.finish(
            status="ok",
            route_tier="local_small_ft" if req.privacy_mode else "frontier_hosted",
        )
        return GenerateResponse(
            trace_id=trace.trace_id,
            content=resp.content,
            provider=resp.provider,
            model=resp.model,
            tokens_in=resp.tokens_in,
            tokens_out=resp.tokens_out,
            latency_ms=resp.latency_ms,
            estimated_cost_usd=resp.estimated_cost_usd,
        )

    @api.post("/v1/appeal/generate", response_model=AppealGenerateResponse)
    def generate_appeal(
        req: AppealGenerateRequest,
        x_claimshield_trace_id: str | None = Header(default=None),
    ) -> AppealGenerateResponse:
        trace = active_tracer.start_trace(
            name=f"model.appeal.{req.language}",
            trace_id=x_claimshield_trace_id,
            privacy_mode=req.privacy_mode,
        )
        t0 = time.perf_counter()
        tmpl = prompt_registry.get("v2", "appeal", language=req.language)
        user_prompt = tmpl.render_user(
            policy_id=req.policy_id,
            bill_id=req.bill_id,
            disputed_amount_inr=req.disputed_amount_inr,
            cited_clauses=", ".join(req.cited_clauses) or "Applicable Policy Clauses",
            findings_summary=req.findings_summary,
        )
        runner = StructuredOutputRunner(active_client, max_validation_retries=1)
        result = runner.run(
            model_cls=AppealDraft,
            system_prompt=tmpl.system_prompt,
            user_prompt=user_prompt,
            fallback_factory=lambda _att, _errs: safe_fallback_appeal_draft(
                bill_id=req.bill_id,
                policy_id=req.policy_id,
                language=req.language,
                disputed_amount_inr=req.disputed_amount_inr,
                cited_clauses=req.cited_clauses,
            ),
            max_tokens=512,
        )
        lat_ms = (time.perf_counter() - t0) * 1000.0
        trace.add_span(
            service="model_service",
            name="appeal_generator",
            latency_ms=lat_ms,
            metadata={"language": req.language, "fallback": result.used_fallback},
        )
        trace.finish(
            status="ok",
            route_tier="local_small_ft" if req.privacy_mode else "frontier_hosted",
        )
        return AppealGenerateResponse(
            trace_id=trace.trace_id,
            appeal=result.data,
            attempts=result.attempts,
            used_fallback=result.used_fallback,
        )

    return api


app = create_model_app()
