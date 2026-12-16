"""三阶段混合记忆检索器（Three-Stage Hybrid Memory Retriever）：
Stage 1（第一阶段 - 结构化硬门控）：基于表结构特征与记忆状态做硬过滤，零容忍状态非 ACTIVE 或表结构不匹配的记忆（例如无 FD 表自动拦截 requires_fd=True 的技能）。
Stage 2（第二阶段 - 多信号混合打分）：融合四个维度计算综合得分——表特征重合度(FeatureOverlap) + 词法匹配(BM25) + 语义向量(Cached Embedding，离线自动降级为字符 n-gram) + 历史信任度(Trust)。
Stage 3（第三阶段 - 安全优先截断与全量审计）：护栏(GUARDRAIL)优先重排 + Top-K 与字符预算双上限截断 + 检索全流程写入 SQLite 审计日志。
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
    """中英混合分词器（供 BM25 词法匹配使用）。

    - 英文/数字/下划线：按长度 >= 2 的完整词切分（如 `journal_title`, `fd`, `mode`）
    - 中文：对连续汉字串采用二元切分（bigram，如 `解析失败` -> `['解析', '析失', '失败']`），兼顾无分词词典下的召回精度。
    """
    s = (text or "").lower()
    # 匹配长度 >= 2 的英文单词、数字或下划线标识符
    en = re.findall(r"[a-z0-9_]{2,}", s)
    # 提取所有连续中文字符片段
    zh_runs = re.findall(r"[\u4e00-\u9fff]+", s)
    zh: list[str] = []
    for run in zh_runs:
        if len(run) == 1:
            zh.append(run)
        else:
            # 滑动窗口生成中文 bigram
            for i in range(len(run) - 1):
                zh.append(run[i : i + 2])
    return en + zh


def _char_ngrams(text: str, n: int = 3) -> Counter[str]:
    """提取字符级 n-gram 词频统计（当 Embedding API 不可用或关闭时的本地语义降级方案）。"""
    # 将连续空白折叠为单空格并转小写
    s = re.sub(r"\s+", " ", (text or "").lower().strip())
    if len(s) < n:
        return Counter([s] if s else [])
    return Counter(s[i : i + n] for i in range(len(s) - n + 1))


def _cosine_counter(a: Counter[str], b: Counter[str]) -> float:
    """计算两个稀疏词频字典（Counter）之间的余弦相似度，范围 [0.0, 1.0]。"""
    if not a or not b:
        return 0.0
    # 仅遍历共有键，加速稀疏向量点积
    common = set(a.keys()) & set(b.keys())
    dot = sum(a[k] * b[k] for k in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na > 0 and nb > 0 else 0.0


def _cosine_vec(a: list[float], b: list[float]) -> float:
    """计算两个稠密浮点向量（Embedding 向量）之间的余弦相似度。"""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na > 0 and nb > 0 else 0.0


def _bm25_scores(query_tokens: list[str], docs_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """计算查询词序列对候选记忆文本集合的 BM25 相关性得分，并做最大值归一化到 [0.0, 1.0]。

    参数:
        query_tokens: 当前数据表特征描述文本的分词结果
        docs_tokens: 每条候选记忆可检索文本的分词结果列表
        k1: 词频饱和度调节参数（默认 1.5）
        b: 文档长度归一化系数（默认 0.75）
    """
    n_docs = len(docs_tokens)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs
    # 计算候选记忆集合的平均词数
    avgdl = sum(len(d) for d in docs_tokens) / max(n_docs, 1)
    # 统计每个词在多少条记忆中出现过（文档频率 DF）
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
            # 标准 Robertson-Sparck Jones IDF 公式（加 1 平滑防止负值）
            idf = math.log(1.0 + (n_docs - df[q] + 0.5) / (df[q] + 0.5))
            # BM25 词频项与长度惩罚项
            num = tf[q] * (k1 + 1.0)
            den = tf[q] + k1 * (1.0 - b + b * dl / max(avgdl, 1.0))
            s += idf * (num / den)
        raw_scores.append(s)
    # 最大值归一化，使 BM25 分数与其余三个信号处于同一 [0, 1] 量纲
    mx = max(raw_scores) if raw_scores else 0.0
    return [x / mx if mx > 0 else 0.0 for x in raw_scores]


def _feature_overlap(mem: Memory, table_features: dict[str, Any]) -> float:
    """计算记忆的触发特征（trigger_features）与目标表结构特征（table_features）的重合度，范围 [0.0, 1.0]。

    主要考察三个结构维度：
    1. 函数依赖要求（requires_fd vs has_fd）
    2. 目标列类型覆盖率（target_col_kinds vs present_col_kinds）
    3. 预期错误类型重合率（error_types）
    """
    tf = mem.trigger_features or {}
    scores: list[float] = []

    # 维度 1：FD 匹配度（若不要求 FD，视为通用兼容得 1.0）
    req_fd = tf.get("requires_fd")
    if req_fd is True:
        scores.append(1.0 if table_features.get("has_fd") else 0.0)
    elif req_fd is False:
        scores.append(1.0)

    # 维度 2：目标列语义类型（如 low_card_categorical, datetime_like 等）的命中比例
    target_kinds = set(tf.get("target_col_kinds") or [])
    present_kinds = set(table_features.get("present_col_kinds") or [])
    if target_kinds:
        scores.append(len(target_kinds & present_kinds) / len(target_kinds))

    # 维度 3：错误类型（如 missing_value, format_inconsistency 等）的命中比例
    mem_errs = set(tf.get("error_types") or [])
    task_errs = set(table_features.get("error_types") or [])
    if mem_errs and task_errs:
        scores.append(len(mem_errs & task_errs) / len(mem_errs))

    # 若记忆未声明任何结构特征，给予中性基准分 0.5
    return sum(scores) / len(scores) if scores else 0.5


def _trust_score(mem: Memory) -> float:
    """计算记忆的历史信任度得分，范围 [0.0, 1.0]。

    综合考虑：
    - 初始/当前置信度（mem.confidence）
    - 贝叶斯平滑后的历史正向收益比例：(helped + 1) / (helped + harmed + 2)
    - 负面伤害重罚：每发生一次 harmed_count 直接扣减 0.25，防止有害记忆反复被召回
    """
    base = max(0.0, min(1.0, float(mem.confidence)))
    total_fb = mem.helped_count + mem.harmed_count
    if total_fb == 0:
        return base
    # 存在历史反馈时，按 50% 置信度 + 50% 经验胜率融合，并对伤害记录施加惩罚
    emp = (mem.helped_count + 1.0) / (total_fb + 2.0)
    penalty = 0.25 * mem.harmed_count
    return max(0.0, min(1.0, 0.5 * base + 0.5 * emp - penalty))


class EmbeddingProvider:
    """语义向量提供器：封装 OpenAI-Next Embedding 接口，支持 SQLite 本地缓存与失败自动降级。"""

    def __init__(self, store: MemoryStore | None = None, enabled: bool | None = None):
        self.store = store
        self.enabled = config.USE_EMBEDDINGS if enabled is None else enabled
        self.model = config.EMBED_MODEL
        self._client: Any = None
        # 一旦远程 API 调用失败，当前检索器实例自动熔断，避免后续重复超时
        self._failed_once = False

    def embed(self, text: str) -> list[float] | None:
        """获取输入文本的稠密向量；优先命中 SQLite 缓存，未命中时调用远程接口并回写缓存。"""
        if not self.enabled or self._failed_once:
            return None
        # 截断过长文本以符合 Embedding 接口长度限制
        clean = (text or "").strip()[:3000]
        if not clean:
            return None
        # 1. 先计算文本 SHA-256，查 SQLite 的 embedding_cache 表
        h = text_sha256(clean)
        if self.store is not None:
            cached = self.store.get_cached_embedding(h, self.model)
            if cached is not None:
                return cached
        # 2. 缓存未命中则请求远程 Embedding API，并持久化缓存
        try:
            if self._client is None:
                self._client = config.make_openai_client()
            resp = self._client.embeddings.create(model=self.model, input=clean)
            vec = list(resp.data[0].embedding)
            if self.store is not None:
                self.store.put_cached_embedding(h, self.model, vec)
            return vec
        except Exception:
            # 异常熔断，返回 None 触发上层降级为字符 n-gram
            self._failed_once = True
            return None


class MemoryRetriever:
    """三阶段漏斗式混合记忆检索器（带完整 SQLite 审计日志）。"""

    # Stage 2 四信号加权融合权重（总和为 1.0）
    WEIGHTS = {
        "feature": 0.35,   # 表结构特征重合度（最高权重，保证领域/列类型契合）
        "bm25": 0.30,      # 词法关键词匹配
        "semantic": 0.15,  # 语义向量（或 n-gram）相似度
        "trust": 0.20,     # 历史验证置信度与奖惩信任分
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
        """初始化检索器与预算约束参数。

        参数:
            store: SQLite 记忆存储实例
            top_k: 单次最多注入的记忆条数上限（默认 4 条）
            max_chars: 注入提示词的记忆总字符数上限（默认 3600 字符，防止上下文过载）
            min_score: Stage 2 综合得分最低准入阈值（默认 0.20）
            use_embeddings: 是否启用远程 Embedding（None 时读取全局配置）
        """
        self.store = store
        self.top_k = top_k
        self.max_chars = max_chars
        self.min_score = min_score
        self.embedder = EmbeddingProvider(store=store, enabled=use_embeddings)

    def _hard_gate(self, mem: Memory, table_features: dict[str, Any]) -> tuple[bool, str]:
        """Stage 1 核心方法：执行结构化表特征硬门控。

        返回:
            (是否通过, 若被拦截则给出可读的拒绝原因)
        """
        # 1. 状态硬门控：只允许已通过验证的 ACTIVE 记忆参与检索
        if mem.status != "ACTIVE":
            return False, f"status={mem.status} != ACTIVE"
        tf = mem.trigger_features or {}
        # 2. 函数依赖硬门控：例如 flights_2 无 FD，直接拦截 requires_fd=True 的 FD 技能
        if tf.get("requires_fd") is True and not table_features.get("has_fd"):
            return False, "requires_fd=True but table has no FD rules"
        # 3. 列语义类型交集门控：记忆要求的目标列类型必须在当前表中存在至少一种
        target_kinds = set(tf.get("target_col_kinds") or [])
        present_kinds = set(table_features.get("present_col_kinds") or [])
        if target_kinds and present_kinds and not (target_kinds & present_kinds):
            return False, f"target_col_kinds={sorted(target_kinds)} absent in table"
        # 4. 禁忌独占类型检查（Contraindication Hard Check）：若整张表的列类型完全落入禁忌集合，直接拦截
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
        """执行完整检索流水线：Stage 1 硬门控 -> Stage 2 多信号打分 -> Stage 3 安全优先截断与审计落库。"""
        # 若未指定隔离快照池（如 Group B 冻结 v1），则从 SQLite 读取最新 ACTIVE 记忆
        all_mems = list(pool) if pool is not None else self.store.latest(status="ACTIVE")
        passed: list[Memory] = []
        filtered_out: list[dict[str, Any]] = []

        # ================= Stage 1: 结构化表特征硬门控 =================
        for m in all_mems:
            ok, reason = self._hard_gate(m, table_features)
            if ok:
                passed.append(m)
            else:
                # 记录被拦截的记忆 ID、版本与原因，用于后续可解释性审计
                filtered_out.append({"memory_id": m.memory_id, "version": m.version, "reason": reason})

        # 若所有记忆都在 Stage 1 被过滤，直接返回空结果并记录检索日志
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

        # ================= Stage 2: 四信号混合打分 =================
        q_text = table_features.get("query_text", "")
        # 2.1 准备 BM25 词法打分
        q_toks = _tokenize(q_text)
        docs_toks = [_tokenize(m.searchable_text()) for m in passed]
        bm25_list = _bm25_scores(q_toks, docs_toks)

        # 2.2 准备语义向量（优先远程/缓存 Embedding，失败时自动降级为字符 3-gram）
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
                    # 运行中若发生异常，平滑降级为字符 n-gram 余弦相似度
                    sem_score = _cosine_counter(q_ng, _char_ngrams(m.searchable_text()))
                    used_emb = False
            else:
                sem_score = _cosine_counter(q_ng, _char_ngrams(m.searchable_text()))

            # 2.3 按权重计算综合得分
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
            # 2.4 最低分准入阈值过滤
            if total >= self.min_score:
                scored_items.append((total, m, detail))
            else:
                filtered_out.append({
                    "memory_id": m.memory_id,
                    "version": m.version,
                    "reason": f"score={total:.3f} < min_score={self.min_score}",
                })

        # 按总分降序排列；总分相同时优先保留 GUARDRAIL（安全护栏优先策略）
        scored_items.sort(key=lambda x: (x[0], 1 if x[1].memory_type == "GUARDRAIL" else 0), reverse=True)

        # ================= Stage 3: Top-K 与字符预算截断 + 审计落库 =================
        selected: list[Memory] = []
        used_chars = 0
        # 强制为得分最高的 GUARDRAIL 预留首位名额，确保至少有一条安全护栏进入注入集合
        ordered = list(scored_items)
        guard_first = [x for x in ordered if x[1].memory_type == "GUARDRAIL"][:1]
        rest = [x for x in ordered if x not in guard_first]
        for _, m, _ in guard_first + rest:
            if len(selected) >= self.top_k:
                break
            # 估算该记忆注入 Prompt 后的字符占用（正文 + 120 字符格式开销）
            est_len = len(m.title) + len(m.condition) + len(m.contraindications) + len(m.recommended_action) + len(m.code_template) + 120
            # 若已有选中记忆且加上本条会超出 max_chars 预算，则跳过本条继续尝试后续较短记忆
            if selected and used_chars + est_len > self.max_chars:
                continue
            selected.append(m)
            used_chars += est_len

        # 标记本次检索实际使用的模态组合
        mode = "embedding+bm25+feature" if used_emb else "ngram+bm25+feature"
        res = RetrievalResult(
            task_id=table_features.get("task_id", ""),
            run_id=run_id,
            mode=mode,
            selected=selected,
            candidates_scored=[d for _, _, d in scored_items],
            filtered_out=filtered_out,
        )
        # 写入 SQLite retrieval_logs 审计表，并更新选中记忆的 retrieved_count 计数
        if log_to_store and run_id:
            self.store.log_retrieval(res.to_log_dict())
            for m in selected:
                self.store.record_usage(m.memory_id, m.version, retrieved=1)
        return res
