"""Page-scoped chunking, escaped FTS5 BM25 search, fastembed ONNX vectors, and NumPy cosine."""

from __future__ import annotations

import re
from typing import Protocol

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth.scope import Scope
from app.models import Chunk, Document, Page
from app.retrieval.fusion import RankedHit, reciprocal_rank_fusion

TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


class Embedder(Protocol):
    model_name: str

    def embed(self, texts: list[str]) -> np.ndarray: ...


class FastEmbedder:
    """Lazy ONNX fastembed wrapper (BAAI/bge-small-en-v1.5, Decision D3)."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        self.model_name = model_name
        self._model = None

    def _load(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name)
        return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        model = self._load()
        vecs = list(model.embed(texts))
        return np.asarray(vecs, dtype=np.float32)


def serialize_vector(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def deserialize_vector(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


def chunk_page_text(
    page_text: str,
    *,
    target_words: int = 180,
    overlap_words: int = 30,
) -> list[str]:
    """Split one page's text into overlapping chunks without ever crossing pages."""
    words = page_text.split()
    if not words:
        return []
    if len(words) <= target_words:
        return [" ".join(words)]
    step = max(1, target_words - overlap_words)
    chunks: list[str] = []
    start = 0
    while start < len(words):
        piece = words[start : start + target_words]
        if piece:
            chunks.append(" ".join(piece))
        if start + target_words >= len(words):
            break
        start += step
    return chunks


def escape_fts_query(query: str) -> str:
    """Convert raw user query into safe quoted FTS5 OR terms (no operator injection)."""
    tokens = [t.lower() for t in TOKEN_RE.findall(query) if len(t) >= 2]
    if not tokens:
        return ""
    dedup = list(dict.fromkeys(tokens))[:16]
    return " OR ".join(f'"{t}"' for t in dedup)


def index_document_chunks(
    db: Session,
    document: Document,
    *,
    embedder: Embedder | None = None,
) -> int:
    """Create page-scoped chunks, populate chunks_fts, and optionally store ONNX embeddings."""
    pages = db.scalars(
        select(Page).where(Page.document_id == document.id).order_by(Page.page_no)
    ).all()
    new_chunks: list[Chunk] = []
    for page in pages:
        if not page.text:
            continue
        pieces = chunk_page_text(page.text)
        for ordinal, piece in enumerate(pieces):
            chunk = Chunk(
                family_id=document.family_id,
                member_id=document.member_id,
                document_id=document.id,
                page_no=page.page_no,
                ordinal=ordinal,
                text=piece,
            )
            db.add(chunk)
            new_chunks.append(chunk)
    db.flush()

    if embedder is not None and new_chunks:
        vectors = embedder.embed([c.text for c in new_chunks])
        for chunk, vec in zip(new_chunks, vectors, strict=True):
            chunk.embedding = serialize_vector(vec)
            chunk.embedding_model = embedder.model_name

    for chunk in new_chunks:
        db.execute(
            text("INSERT INTO chunks_fts (text, chunk_id) VALUES (:txt, :cid)"),
            {"txt": chunk.text, "cid": chunk.id},
        )
    db.commit()
    return len(new_chunks)


def bm25_search(
    db: Session,
    scope: Scope,
    query: str,
    *,
    limit: int = 10,
) -> list[RankedHit]:
    """FTS5 BM25 search with scope filtering joined and applied BEFORE ranking LIMIT."""
    fts_q = escape_fts_query(query)
    if not fts_q:
        return []

    if scope.role == "head":
        rows = db.execute(
            text(
                """
                SELECT c.id, c.document_id, c.page_no, c.text, bm25(chunks_fts) AS rank_score
                FROM chunks_fts
                JOIN chunks c ON c.id = chunks_fts.chunk_id
                WHERE chunks_fts MATCH :q
                  AND c.family_id = :fam
                ORDER BY rank_score ASC
                LIMIT :lim
                """
            ),
            {"q": fts_q, "fam": scope.family_id, "lim": limit},
        ).all()
    else:
        member_list = list(scope.member_ids)
        if not member_list:
            return []
        placeholders = ", ".join(f":m{i}" for i in range(len(member_list)))
        params: dict[str, object] = {"q": fts_q, "fam": scope.family_id, "lim": limit}
        for i, mid in enumerate(member_list):
            params[f"m{i}"] = mid
        rows = db.execute(
            text(
                f"""
                SELECT c.id, c.document_id, c.page_no, c.text, bm25(chunks_fts) AS rank_score
                FROM chunks_fts
                JOIN chunks c ON c.id = chunks_fts.chunk_id
                WHERE chunks_fts MATCH :q
                  AND c.family_id = :fam
                  AND c.member_id IN ({placeholders})
                ORDER BY rank_score ASC
                LIMIT :lim
                """
            ),
            params,
        ).all()

    return [
        RankedHit(
            chunk_id=str(r[0]),
            document_id=str(r[1]),
            page_no=int(r[2]),
            text=str(r[3]),
            score=float(-r[4]),
            method="bm25",
        )
        for r in rows
    ]


def vector_search(
    db: Session,
    scope: Scope,
    query: str,
    embedder: Embedder,
    *,
    limit: int = 10,
) -> list[RankedHit]:
    """Exact NumPy cosine similarity over scope-filtered chunk embeddings (Decision D4)."""
    stmt = select(Chunk).where(
        Chunk.family_id == scope.family_id,
        Chunk.embedding.is_not(None),
    )
    if scope.role != "head":
        stmt = stmt.where(Chunk.member_id.in_(scope.member_ids))
    candidates = db.scalars(stmt).all()
    if not candidates:
        return []

    q_vec = embedder.embed([query])[0].astype(np.float32)
    q_norm = float(np.linalg.norm(q_vec))
    if q_norm == 0.0:
        return []

    mat = np.vstack([deserialize_vector(c.embedding) for c in candidates if c.embedding])
    norms = np.linalg.norm(mat, axis=1)
    denom = np.where(norms == 0.0, 1.0, norms * q_norm)
    sims = (mat @ q_vec) / denom

    order = np.argsort(-sims)[:limit]
    return [
        RankedHit(
            chunk_id=candidates[int(i)].id,
            document_id=candidates[int(i)].document_id,
            page_no=candidates[int(i)].page_no,
            text=candidates[int(i)].text,
            score=float(sims[int(i)]),
            method="vector",
        )
        for i in order
    ]


def hybrid_search(
    db: Session,
    scope: Scope,
    query: str,
    *,
    embedder: Embedder | None = None,
    top_n: int = 5,
) -> tuple[list[RankedHit], list[RankedHit], list[RankedHit]]:
    """Run scoped BM25 + optional NumPy cosine search and merge with RRF."""
    bm25_hits = bm25_search(db, scope, query, limit=top_n * 2)
    vec_hits = vector_search(db, scope, query, embedder, limit=top_n * 2) if embedder else []
    if vec_hits:
        fused = reciprocal_rank_fusion(bm25_hits, vec_hits, top_n=top_n)
    else:
        fused = reciprocal_rank_fusion(bm25_hits, top_n=top_n)
    return bm25_hits, vec_hits, fused
