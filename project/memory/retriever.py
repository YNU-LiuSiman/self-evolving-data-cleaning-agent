"""Three-Stage Hybrid Memory Retriever:
Stage 1: Structured Table-Feature Hard Gate (zero mis-matched schemas / retired memories).
Stage 2: Multi-Signal Hybrid Scoring (FeatureOverlap + BM25 + Cached Embedding [auto-fallback char n-gram] + Trust).
Stage 3: Contraindication Filter + Top-K / Token Budget Cap + Full Audit Logging.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from project import config
from project.memory.schemas import Memory, RetrievalResult, text_sha256
from project.memory.store import MemoryStore


def _tokenize(text: str) -> list[str]:
    """Mixed English word + Chinese bigram tokenizer for BM25."""
    s = (text or "").lower()
    en = re.findall(r"[a-z0-9_]{2,}", s)
    zh_runs = re.findall(r"[\u4e00-\u9fff]+", s)
    zh: list[str] = []
    for run in zh_runs:
        if len(run) == 1:
            zh.append(run)
        else:
            for i in range(len(run) - 1):
                zh.append(run[i : i + 2])
    return en + zh


def _char_ngrams(text: str, n: int = 3) -> Counter[str]:
    s = re.sub(r"\s+", " ", (text or "").lower().strip())
    if len(s) < n:
        return Counter([s] if s else [])
    return Counter(s[i : i + n] for i in range(len(s) - n + 1))


def _cosine_counter(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    dot = sum(a[k] * b[k] for k in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na > 0 and nb > 0 else 0.0


def _cosine_vec(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na > 0 and nb > 0 else 0.0


def _bm25_scores(query_tokens: list[str], docs_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    n_docs = len(docs_tokens)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs
    avgdl = sum(len(d) for d in docs_tokens) / max(n_docs, 1)
    df: Counter[str] = Counter()
    for d in docs_tokens:
        for t in set(d):
            df[t] += 1
    raw_scores: list[float] = []
    for d in docs_tokens:
        tf = Counter(d)
        dl = len(d)
        s = 0.0
        for q in query_tokens:
            if q not in tf:
                continue
            idf = math.log(1.0 + (n_docs - df[q] + 0.5) / (df[q] + 0.5))
            num = tf[q] * (k1 + 1.0)
            den = tf[q] + k1 * (1.0 - b + b * dl / max(avgdl, 1.0))
            s += idf * (num / den)
        raw_scores.append(s)
    mx = max(raw_scores) if raw_scores else 0.0
    return [x / mx if mx > 0 else 0.0 for x in raw_scores]


def _feature_overlap(mem: Memory, table_features: dict[str, Any]) -> float:
    tf = mem.trigger_features or {}
    scores: list[float] = []

    req_fd = tf.get("requires_fd")
    if req_fd is True:
        scores.append(1.0 if table_features.get("has_fd") else 0.0)
    elif req_fd is False:
        scores.append(1.0)

    target_kinds = set(tf.get("target_col_kinds") or [])
    present_kinds = set(table_features.get("present_col_kinds") or [])
    if target_kinds:
        scores.append(len(target_kinds & present_kinds) / len(target_kinds))

    mem_errs = set(tf.get("error_types") or [])
    task_errs = set(table_features.get("error_types") or [])
    if mem_errs and task_errs:
        scores.append(len(mem_errs & task_errs) / len(mem_errs))

    return sum(scores) / len(scores) if scores else 0.5


def _trust_score(mem: Memory) -> float:
    base = max(0.0, min(1.0, float(mem.confidence)))
    total_fb = mem.helped_count + mem.harmed_count
    if total_fb == 0:
        return base
    # Penalize memories with harm records
    emp = (mem.helped_count + 1.0) / (total_fb + 2.0)
    penalty = 0.25 * mem.harmed_count
    return max(0.0, min(1.0, 0.5 * base + 0.5 * emp - penalty))


class EmbeddingProvider:
    """OpenAI-Next Embedding client with SQLite cache and graceful local fallback."""

    def __init__(self, store: MemoryStore | None = None, enabled: bool | None = None):
        self.store = store
        self.enabled = config.USE_EMBEDDINGS if enabled is None else enabled
        self.model = config.EMBED_MODEL
        self._client: Any = None
        self._failed_once = False

    def embed(self, text: str) -> list[float] | None:
        if not self.enabled or self._failed_once:
            return None
        clean = (text or "").strip()[:3000]
        if not clean:
            return None
        h = text_sha256(clean)
        if self.store is not None:
            cached = self.store.get_cached_embedding(h, self.model)
            if cached is not None:
                return cached
        try:
            if self._client is None:
                self._client = config.make_openai_client()
            resp = self._client.embeddings.create(model=self.model, input=clean)
            vec = list(resp.data[0].embedding)
            if self.store is not None:
                self.store.put_cached_embedding(h, self.model, vec)
            return vec
        except Exception:
            self._failed_once = True
            return None


class MemoryRetriever:
    """Three-stage hybrid funnel retriever with full audit logging."""

    WEIGHTS = {
        "feature": 0.35,
        "bm25": 0.30,
        "semantic": 0.15,
        "trust": 0.20,
    }

    def __init__(
        self,
        store: MemoryStore,
        *,
        top_k: int = 4,
        max_chars: int = 3600,
        min_score: float = 0.20,
        use_embeddings: bool | None = None,
    ):
        self.store = store
        self.top_k = top_k
        self.max_chars = max_chars
        self.min_score = min_score
        self.embedder = EmbeddingProvider(store=store, enabled=use_embeddings)

    def _hard_gate(self, mem: Memory, table_features: dict[str, Any]) -> tuple[bool, str]:
        if mem.status != "ACTIVE":
            return False, f"status={mem.status} != ACTIVE"
        tf = mem.trigger_features or {}
        if tf.get("requires_fd") is True and not table_features.get("has_fd"):
            return False, "requires_fd=True but table has no FD rules"
        target_kinds = set(tf.get("target_col_kinds") or [])
        present_kinds = set(table_features.get("present_col_kinds") or [])
        if target_kinds and present_kinds and not (target_kinds & present_kinds):
            return False, f"target_col_kinds={sorted(target_kinds)} absent in table"
        # Stage 3 contraindication hard check on table-level exclusive kinds
        excl_all = set(tf.get("exclude_when_only_kinds") or [])
        if excl_all and present_kinds and present_kinds.issubset(excl_all):
            return False, f"table kinds {sorted(present_kinds)} excluded by contraindication"
        return True, ""

    def retrieve(
        self,
        table_features: dict[str, Any],
        *,
        run_id: str = "",
        pool: list[Memory] | None = None,
        log_to_store: bool = True,
    ) -> RetrievalResult:
        """Run Stage 1 -> Stage 2 -> Stage 3 retrieval."""
        all_mems = list(pool) if pool is not None else self.store.latest(status="ACTIVE")
        passed: list[Memory] = []
        filtered_out: list[dict[str, Any]] = []

        # Stage 1: Hard Gate
        for m in all_mems:
            ok, reason = self._hard_gate(m, table_features)
            if ok:
                passed.append(m)
            else:
                filtered_out.append({"memory_id": m.memory_id, "version": m.version, "reason": reason})

        if not passed:
            res = RetrievalResult(
                task_id=table_features.get("task_id", ""),
                run_id=run_id,
                mode="empty",
                selected=[],
                candidates_scored=[],
                filtered_out=filtered_out,
            )
            if log_to_store and run_id:
                self.store.log_retrieval(res.to_log_dict())
            return res

        # Stage 2: Multi-Signal Hybrid Scoring
        q_text = table_features.get("query_text", "")
        q_toks = _tokenize(q_text)
        docs_toks = [_tokenize(m.searchable_text()) for m in passed]
        bm25_list = _bm25_scores(q_toks, docs_toks)

        q_vec = self.embedder.embed(q_text)
        used_emb = q_vec is not None
        q_ng = _char_ngrams(q_text)

        scored_items: list[tuple[float, Memory, dict[str, Any]]] = []
        for idx, m in enumerate(passed):
            f_score = _feature_overlap(m, table_features)
            b_score = bm25_list[idx]
            t_score = _trust_score(m)

            if used_emb and q_vec is not None:
                m_vec = self.embedder.embed(m.searchable_text())
                if m_vec is not None:
                    sem_score = max(0.0, _cosine_vec(q_vec, m_vec))
                else:
                    sem_score = _cosine_counter(q_ng, _char_ngrams(m.searchable_text()))
                    used_emb = False
            else:
                sem_score = _cosine_counter(q_ng, _char_ngrams(m.searchable_text()))

            total = (
                self.WEIGHTS["feature"] * f_score
                + self.WEIGHTS["bm25"] * b_score
                + self.WEIGHTS["semantic"] * sem_score
                + self.WEIGHTS["trust"] * t_score
            )
            detail = {
                "memory_id": m.memory_id,
                "version": m.version,
                "type": m.memory_type,
                "title": m.title,
                "total": round(total, 4),
                "feature": round(f_score, 4),
                "bm25": round(b_score, 4),
                "semantic": round(sem_score, 4),
                "trust": round(t_score, 4),
            }
            if total >= self.min_score:
                scored_items.append((total, m, detail))
            else:
                filtered_out.append({
                    "memory_id": m.memory_id,
                    "version": m.version,
                    "reason": f"score={total:.3f} < min_score={self.min_score}",
                })

        # Sort descending; slight priority to GUARDRAIL ties for safety
        scored_items.sort(key=lambda x: (x[0], 1 if x[1].memory_type == "GUARDRAIL" else 0), reverse=True)

        # Stage 3: Top-K + Character Budget Cap (reserve at least 1 slot for top GUARDRAIL if present)
        selected: list[Memory] = []
        used_chars = 0
        # Ensure highest-scoring GUARDRAIL gets priority if exists
        ordered = list(scored_items)
        guard_first = [x for x in ordered if x[1].memory_type == "GUARDRAIL"][:1]
        rest = [x for x in ordered if x not in guard_first]
        for _, m, _ in guard_first + rest:
            if len(selected) >= self.top_k:
                break
            est_len = len(m.title) + len(m.condition) + len(m.contraindications) + len(m.recommended_action) + len(m.code_template) + 120
            if selected and used_chars + est_len > self.max_chars:
                continue
            selected.append(m)
            used_chars += est_len

        mode = "embedding+bm25+feature" if used_emb else "ngram+bm25+feature"
        res = RetrievalResult(
            task_id=table_features.get("task_id", ""),
            run_id=run_id,
            mode=mode,
            selected=selected,
            candidates_scored=[d for _, _, d in scored_items],
            filtered_out=filtered_out,
        )
        if log_to_store and run_id:
            self.store.log_retrieval(res.to_log_dict())
            for m in selected:
                self.store.record_usage(m.memory_id, m.version, retrieved=1)
        return res
