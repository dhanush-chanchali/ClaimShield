"""File-Versioned Prompt Registry for ClaimShield (Release v0.4 / CO4).

Loads immutable `(system, user)` prompt pairs from `prompts/<version>/`:
- `extraction` (`extraction_system.md`, `extraction_user.md`)
- `clause_audit` (`clause_audit_system.md`, `clause_audit_user.md`)
- `appeal` in `en`, `te`, `hi` (`appeal_<lang>_system.md`, `appeal_<lang>_user.md`)
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

PromptVersion = Literal["v1", "v2"]
PromptTask = Literal["extraction", "clause_audit", "appeal"]
AppealLanguage = Literal["en", "te", "hi"]

PROMPTS_ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class PromptTemplate:
    """Loaded versioned prompt pair with deterministic SHA-256 content fingerprint."""

    version: str
    task: str
    language: str
    system_prompt: str
    user_template: str
    system_path: Path
    user_path: Path
    sha256: str

    def render_user(self, **variables: object) -> str:
        """Render the user prompt template with explicit placeholder values."""
        return self.user_template.format(**variables)


class PromptRegistry:
    """File-backed prompt registry enforcing explicit version + task + language lookup."""

    def __init__(self, root_dir: str | Path = PROMPTS_ROOT) -> None:
        self.root_dir = Path(root_dir)

    def list_versions(self) -> list[str]:
        """Return sorted available prompt version directories (e.g. `['v1', 'v2']`)."""
        return sorted(
            d.name
            for d in self.root_dir.iterdir()
            if d.is_dir() and d.name.startswith("v") and d.name[1:].isdigit()
        )

    def get(
        self,
        version: PromptVersion,
        task: PromptTask,
        language: AppealLanguage = "en",
    ) -> PromptTemplate:
        """Load the `(system, user)` prompt files for `(version, task, language)`."""
        ver_dir = self.root_dir / version
        if not ver_dir.is_dir():
            raise FileNotFoundError(f"Prompt version '{version}' not found under {self.root_dir}")

        if task == "appeal":
            prefix = f"appeal_{language}"
        else:
            prefix = task if language == "en" else f"{task}_{language}"

        sys_path = ver_dir / f"{prefix}_system.md"
        usr_path = ver_dir / f"{prefix}_user.md"
        if not sys_path.is_file() or not usr_path.is_file():
            raise FileNotFoundError(
                f"Missing prompt files for ({version}, {task}, {language}): {sys_path.name}, {usr_path.name}"
            )

        sys_text = sys_path.read_text(encoding="utf-8").strip()
        usr_text = usr_path.read_text(encoding="utf-8").strip()
        digest = hashlib.sha256(f"{sys_text}\n---\n{usr_text}".encode()).hexdigest()[:16]

        return PromptTemplate(
            version=version,
            task=task,
            language=language,
            system_prompt=sys_text,
            user_template=usr_text,
            system_path=sys_path,
            user_path=usr_path,
            sha256=digest,
        )
