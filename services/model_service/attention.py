"""Clean PyTorch Scaled Dot-Product & Multi-Head Attention module (Release v0.2 / CO2).

Designed for clarity and viva explainability:
    Attention(Q, K, V) = softmax((Q @ K^T) / sqrt(d_k) + mask) @ V
"""

from __future__ import annotations

import math

import torch
import torch.nn.functional as F
from torch import Tensor, nn


def create_causal_mask(seq_len: int, device: torch.device | None = None) -> Tensor:
    """Create a lower-triangular boolean mask of shape `(1, 1, seq_len, seq_len)`.

    `True` marks allowed positions (j <= i); `False` marks masked future tokens (j > i).
    """
    if seq_len <= 0:
        raise ValueError(f"seq_len must be positive, got {seq_len}")
    mask = torch.tril(torch.ones((seq_len, seq_len), dtype=torch.bool, device=device))
    return mask.unsqueeze(0).unsqueeze(0)


def scaled_dot_product_attention(
    query: Tensor,
    key: Tensor,
    value: Tensor,
    mask: Tensor | None = None,
    dropout_p: float = 0.0,
    training: bool = False,
) -> tuple[Tensor, Tensor]:
    """Compute Scaled Dot-Product Attention.

    Args:
        query: Shape `(..., seq_q, d_k)`
        key: Shape `(..., seq_k, d_k)`
        value: Shape `(..., seq_k, d_v)`
        mask: Optional boolean mask broadcastable to `(..., seq_q, seq_k)` where `False`
            indicates positions to mask out (`-inf` before softmax), OR an additive float mask.
        dropout_p: Optional dropout probability applied to attention weights during training.
        training: Whether dropout should be active.

    Returns:
        Tuple `(context, attention_weights)` where:
            - `context` has shape `(..., seq_q, d_v)`
            - `attention_weights` has shape `(..., seq_q, seq_k)` and sums to 1 along the last dim.
    """
    d_k = query.size(-1)
    scores = torch.matmul(query, key.transpose(-2, -1)) / math.sqrt(d_k)

    if mask is not None:
        if mask.dtype == torch.bool:
            scores = scores.masked_fill(~mask, float("-inf"))
        else:
            scores = scores + mask

    attn_weights = F.softmax(scores, dim=-1)
    if dropout_p > 0.0 and training:
        attn_weights = F.dropout(attn_weights, p=dropout_p, training=True)

    context = torch.matmul(attn_weights, value)
    return context, attn_weights


class MultiHeadAttention(nn.Module):
    """Standard Transformer Multi-Head Attention (Vaswani et al., 2017)."""

    def __init__(
        self,
        d_model: int,
        num_heads: int,
        dropout_p: float = 0.0,
        bias: bool = True,
    ) -> None:
        super().__init__()
        if d_model <= 0 or num_heads <= 0:
            raise ValueError("d_model and num_heads must be positive integers")
        if d_model % num_heads != 0:
            raise ValueError(
                f"d_model ({d_model}) must be divisible by num_heads ({num_heads})"
            )

        self.d_model = d_model
        self.num_heads = num_heads
        self.d_k = d_model // num_heads
        self.dropout_p = dropout_p

        self.w_q = nn.Linear(d_model, d_model, bias=bias)
        self.w_k = nn.Linear(d_model, d_model, bias=bias)
        self.w_v = nn.Linear(d_model, d_model, bias=bias)
        self.w_o = nn.Linear(d_model, d_model, bias=bias)

    def _split_heads(self, x: Tensor) -> Tensor:
        batch_size, seq_len, _ = x.shape
        return x.view(batch_size, seq_len, self.num_heads, self.d_k).transpose(1, 2)

    def _combine_heads(self, x: Tensor) -> Tensor:
        batch_size, _, seq_len, _ = x.shape
        return x.transpose(1, 2).contiguous().view(batch_size, seq_len, self.d_model)

    def forward(
        self,
        query: Tensor,
        key: Tensor | None = None,
        value: Tensor | None = None,
        mask: Tensor | None = None,
    ) -> tuple[Tensor, Tensor]:
        """Apply Multi-Head Self-Attention or Cross-Attention.

        Args:
            query: Tensor of shape `(batch, seq_q, d_model)`.
            key: Optional key tensor `(batch, seq_k, d_model)` (defaults to `query`).
            value: Optional value tensor `(batch, seq_k, d_model)` (defaults to `key`).
            mask: Optional mask broadcastable to `(batch, num_heads, seq_q, seq_k)`.

        Returns:
            Tuple `(output, attn_weights)` with shapes:
                - `output`: `(batch, seq_q, d_model)`
                - `attn_weights`: `(batch, num_heads, seq_q, seq_k)`
        """
        k_in = query if key is None else key
        v_in = k_in if value is None else value

        q = self._split_heads(self.w_q(query))
        k = self._split_heads(self.w_k(k_in))
        v = self._split_heads(self.w_v(v_in))

        context, attn_weights = scaled_dot_product_attention(
            query=q,
            key=k,
            value=v,
            mask=mask,
            dropout_p=self.dropout_p,
            training=self.training,
        )
        output = self.w_o(self._combine_heads(context))
        return output, attn_weights
