"""Reciprocal Rank Fusion (RRF) merging BM25 and cosine similarity rankings."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RankedHit:
    chunk_id: str
    document_id: str
    page_no: int
    text: str
    score: float
    method: str  # bm25 | vector | rrf


def reciprocal_rank_fusion(
    *rankings: list[RankedHit],
    k: int = 60,
    top_n: int = 5,
) -> list[RankedHit]:
    """Merge ranked hit lists via sum(1 / (k + rank)) with 1-indexed rank."""
    scores: dict[str, float] = {}
    meta: dict[str, RankedHit] = {}
    for hit_list in rankings:
        seen_in_list: set[str] = set()
        rank = 0
        for hit in hit_list:
            if hit.chunk_id in seen_in_list:
                continue
            seen_in_list.add(hit.chunk_id)
            rank += 1
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + (1.0 / (k + rank))
            meta.setdefault(hit.chunk_id, hit)

    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n]
    return [
        RankedHit(
            chunk_id=cid,
            document_id=meta[cid].document_id,
            page_no=meta[cid].page_no,
            text=meta[cid].text,
            score=round(score, 6),
            method="rrf",
        )
        for cid, score in ordered
    ]
