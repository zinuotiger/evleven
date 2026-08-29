"""
evleven - 跨模态融合模块
多模态检索协调器。接收跨模态查询，路由到 CLIP/文本/Whisper/AST 四个后端并行检索，
收集结果后进行加权融合排序。
"""

import logging
from typing import Optional, List, Dict, Any, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger("evleven.xmodal")

# 错误码
ERR_MOD_007 = "ERR-MOD-007"  # All retrieval backends unavailable

# 支持的模态
MODALITIES = {"text", "image", "audio", "code", "all"}

# 默认权重
DEFAULT_WEIGHTS = {
    "text": 0.4,
    "image": 0.3,
    "audio": 0.2,
    "code": 0.1,
}


class CrossModalError(Exception):
    """跨模态检索异常"""
    def __init__(self, code: str, message: str, http_status: int = 503):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"{code}: {message}")


@dataclass
class FusionResult:
    """融合检索结果"""
    item_id: str
    modality_hits: List[str] = field(default_factory=list)
    fusion_score: float = 0.0
    rank: int = 0
    content_preview: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    individual_scores: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "item_id": self.item_id,
            "modality_hits": self.modality_hits,
            "fusion_score": round(self.fusion_score, 4),
            "rank": self.rank,
            "content_preview": self.content_preview,
            "metadata": self.metadata,
            "individual_scores": {k: round(v, 4) for k, v in self.individual_scores.items()},
        }


class CrossModalFusion:
    """
    跨模态检索融合器。

    协调多个检索后端：
    - 文本检索（sqlite-vec + FTS5）
    - 图像检索（CLIP）
    - 音频检索（Whisper 转录 + 文本向量）
    - 代码检索（AST 结构 + 文本）

    并行检索后进行加权融合排序。
    """

    def __init__(self, db=None, clip_retriever=None, whisper_transcriber=None,
                 ast_parser=None, max_workers: int = 4):
        """
        初始化跨模态融合器。

        Args:
            db: MemoryForgeDB 实例（文本检索）
            clip_retriever: CLIPRetriever 实例（图像检索）
            whisper_transcriber: WhisperTranscriber 实例（音频检索）
            ast_parser: CodeASTParser 实例（代码检索）
            max_workers: 并行工作线程数
        """
        self.db = db
        self.clip_retriever = clip_retriever
        self.whisper_transcriber = whisper_transcriber
        self.ast_parser = ast_parser
        self.max_workers = max_workers

        self._search_count = 0
        self._state = "INITIALIZING"

        # 检测可用后端
        self._backends = {}
        if db is not None:
            self._backends["text"] = True
        else:
            self._backends["text"] = False

        if clip_retriever is not None:
            try:
                self._backends["image"] = clip_retriever.state == "READY"
            except Exception:
                self._backends["image"] = False
        else:
            self._backends["image"] = False

        if whisper_transcriber is not None:
            try:
                self._backends["audio"] = whisper_transcriber.state == "READY"
            except Exception:
                self._backends["audio"] = False
        else:
            self._backends["audio"] = False

        if ast_parser is not None:
            self._backends["code"] = True
        else:
            self._backends["code"] = False

        available = [k for k, v in self._backends.items() if v]
        if available:
            self._state = "READY"
            logger.info(f"CrossModalFusion initialized, backends: {available}")
        else:
            self._state = "UNAVAILABLE"
            logger.warning("No retrieval backends available")

    def _search_text(self, query: str, top_k: int, entity_id: str = None) -> List[Dict[str, Any]]:
        """文本检索后端"""
        if not self._backends.get("text") or self.db is None:
            return []

        try:
            results = self.db.search_memory(query, entity_id=entity_id, top_k=top_k)
            return [
                {
                    "item_id": r["id"],
                    "score": r["score"],
                    "modality": "text",
                    "content_preview": r["content"][:100],
                    "type": r.get("type", "semantic"),
                }
                for r in results
            ]
        except Exception as e:
            logger.warning(f"Text search backend failed: {e}")
            return []

    def _search_image(self, query: str, top_k: int) -> List[Dict[str, Any]]:
        """图像检索后端（文本搜图）"""
        if not self._backends.get("image") or self.clip_retriever is None:
            return []

        try:
            results = self.clip_retriever.search_by_text(query, top_k=top_k)
            return [
                {
                    "item_id": r["image_id"],
                    "score": r["score"],
                    "modality": "image",
                    "content_preview": r.get("metadata", {}).get("description", ""),
                    "metadata": r.get("metadata", {}),
                }
                for r in results
            ]
        except Exception as e:
            logger.warning(f"Image search backend failed: {e}")
            return []

    def _search_audio(self, query: str, top_k: int, entity_id: str = None) -> List[Dict[str, Any]]:
        """音频检索后端（基于转录文本）"""
        if not self._backends.get("text") or self.db is None:
            return []

        try:
            # 音频记忆的转录文本存储在 content 中
            # 通过 type='audio' 过滤
            results = self.db.search_memory(query, entity_id=entity_id, top_k=top_k)
            audio_results = [r for r in results if r.get("type") == "audio"]
            return [
                {
                    "item_id": r["id"],
                    "score": r["score"],
                    "modality": "audio",
                    "content_preview": r["content"][:100],
                    "type": r.get("type", "audio"),
                }
                for r in audio_results
            ]
        except Exception as e:
            logger.warning(f"Audio search backend failed: {e}")
            return []

    def _search_code(self, query: str, top_k: int, entity_id: str = None) -> List[Dict[str, Any]]:
        """代码检索后端"""
        if not self._backends.get("text") or self.db is None:
            return []

        try:
            results = self.db.search_memory(query, entity_id=entity_id, top_k=top_k)
            code_results = [r for r in results if r.get("type") == "code"]
            return [
                {
                    "item_id": r["id"],
                    "score": r["score"],
                    "modality": "code",
                    "content_preview": r["content"][:100],
                    "type": r.get("type", "code"),
                }
                for r in code_results
            ]
        except Exception as e:
            logger.warning(f"Code search backend failed: {e}")
            return []

    def _normalize_scores(self, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """归一化分数到 [0, 1] 区间"""
        if not results:
            return results

        scores = [r["score"] for r in results]
        min_score = min(scores)
        max_score = max(scores)

        if max_score == min_score:
            for r in results:
                r["normalized_score"] = 0.5
            return results

        for r in results:
            r["normalized_score"] = (r["score"] - min_score) / (max_score - min_score)

        return results

    def _detect_query_modality_bias(self, query: str) -> Dict[str, float]:
        """
        检测查询的模态偏向，动态调整权重。

        例如：
        - 包含"图片"、"照片"、"截图" → 提升图像权重
        - 包含"声音"、"录音"、"音频" → 提升音频权重
        - 包含"代码"、"函数"、"函数" → 提升代码权重
        """
        weights = dict(DEFAULT_WEIGHTS)

        query_lower = query.lower()

        # 图像关键词
        image_keywords = ["图片", "照片", "图像", "截图", "image", "picture", "photo", "图", "画"]
        image_hits = sum(1 for kw in image_keywords if kw in query_lower)
        if image_hits > 0:
            weights["image"] += 0.2 * image_hits
            weights["text"] -= 0.1 * image_hits

        # 音频关键词
        audio_keywords = ["声音", "录音", "音频", "audio", "sound", "voice", "听", "说"]
        audio_hits = sum(1 for kw in audio_keywords if kw in query_lower)
        if audio_hits > 0:
            weights["audio"] += 0.2 * audio_hits
            weights["text"] -= 0.1 * audio_hits

        # 代码关键词
        code_keywords = ["代码", "函数", "类", "方法", "code", "function", "class", "编程", "程序"]
        code_hits = sum(1 for kw in code_keywords if kw in query_lower)
        if code_hits > 0:
            weights["code"] += 0.2 * code_hits
            weights["text"] -= 0.1 * code_hits

        # 重新归一化权重
        total = sum(weights.values())
        if total > 0:
            weights = {k: v / total for k, v in weights.items()}

        return weights

    def search(self, query: str, modalities: str = "all", top_k: int = 10,
               weights: Dict[str, float] = None, entity_id: str = None) -> List[FusionResult]:
        """
        跨模态检索。

        Args:
            query: 搜索查询
            modalities: 检索模态 ('text'/'image'/'audio'/'code'/'all')
            top_k: 返回数量
            weights: 自定义权重字典
            entity_id: 实体过滤

        Returns:
            融合结果列表，按融合分数降序

        Raises:
            CrossModalError: 所有后端都不可用
        """
        if not query or not query.strip():
            return []

        if self._state == "UNAVAILABLE":
            raise CrossModalError(ERR_MOD_007, "All retrieval backends unavailable")

        # 解析模态
        if modalities == "all":
            active_modalities = [m for m in ("text", "image", "audio", "code")
                                 if self._backends.get(m, False)]
        else:
            mod_list = [m.strip() for m in modalities.split(",")]
            active_modalities = [m for m in mod_list if self._backends.get(m, False)]

        if not active_modalities:
            raise CrossModalError(
                ERR_MOD_007,
                f"No available backends for modalities: {modalities}"
            )

        # 确定权重
        if weights is None:
            weights = self._detect_query_modality_bias(query)
        else:
            # 归一化用户提供的权重
            total = sum(weights.values())
            if total > 0:
                weights = {k: v / total for k, v in weights.items()}

        # 并行检索
        per_backend_k = top_k * 2  # 每个后端多取一些，方便融合
        results_by_modality = {}

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {}

            if "text" in active_modalities:
                futures[executor.submit(self._search_text, query, per_backend_k, entity_id)] = "text"

            if "image" in active_modalities:
                futures[executor.submit(self._search_image, query, per_backend_k)] = "image"

            if "audio" in active_modalities:
                futures[executor.submit(self._search_audio, query, per_backend_k, entity_id)] = "audio"

            if "code" in active_modalities:
                futures[executor.submit(self._search_code, query, per_backend_k, entity_id)] = "code"

            for future in as_completed(futures):
                modality = futures[future]
                try:
                    results = future.result()
                    results_by_modality[modality] = results
                except Exception as e:
                    logger.warning(f"{modality} search failed: {e}")
                    results_by_modality[modality] = []

        # 归一化各模态的分数
        for mod, results in results_by_modality.items():
            self._normalize_scores(results)

        # 融合
        fused = {}  # {item_id: FusionResult}

        for mod, results in results_by_modality.items():
            weight = weights.get(mod, 0.0)
            for r in results:
                item_id = r["item_id"]
                norm_score = r.get("normalized_score", r["score"])
                weighted_score = norm_score * weight

                if item_id not in fused:
                    fused[item_id] = FusionResult(
                        item_id=item_id,
                        content_preview=r.get("content_preview", ""),
                        metadata=r.get("metadata", {}),
                    )

                fused[item_id].modality_hits.append(mod)
                fused[item_id].individual_scores[mod] = r["score"]
                fused[item_id].fusion_score += weighted_score

                # 更新 content_preview（取第一个非空的）
                if not fused[item_id].content_preview and r.get("content_preview"):
                    fused[item_id].content_preview = r["content_preview"]

        # 多模态命中加成（跨模态命中的结果加权）
        for item_id, result in fused.items():
            hit_count = len(result.modality_hits)
            if hit_count > 1:
                # 多模态命中加成：每多一个模态 +10%
                boost = 1.0 + (hit_count - 1) * 0.1
                result.fusion_score *= boost

        # 排序
        sorted_results = sorted(fused.values(), key=lambda x: x.fusion_score, reverse=True)

        # 分配排名
        for i, result in enumerate(sorted_results):
            result.rank = i + 1

        self._search_count += 1
        logger.info(f"Cross-modal search: query_len={len(query)}, "
                    f"modalities={active_modalities}, results={len(sorted_results)}, "
                    f"top_k={top_k}")

        return sorted_results[:top_k]

    def search_by_image(self, image_input, top_k: int = 10,
                        entity_id: str = None) -> List[FusionResult]:
        """
        以图搜图 + 跨模态扩展。

        Args:
            image_input: 图像路径或 PIL Image
            top_k: 返回数量
            entity_id: 实体过滤

        Returns:
            融合结果列表
        """
        if not self._backends.get("image") or self.clip_retriever is None:
            raise CrossModalError(ERR_MOD_007, "Image backend not available")

        # 图像搜图像
        image_results = self.clip_retriever.search_by_image(image_input, top_k=top_k)

        # 如果有文本后端，也可以用图像描述文本搜文本
        # （简化实现：直接返回图像结果）

        results = []
        for i, r in enumerate(image_results):
            result = FusionResult(
                item_id=r["image_id"],
                modality_hits=["image"],
                fusion_score=r["score"],
                rank=i + 1,
                content_preview=r.get("metadata", {}).get("description", ""),
                metadata=r.get("metadata", {}),
                individual_scores={"image": r["score"]},
            )
            results.append(result)

        return results

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "state": self._state,
            "backends": dict(self._backends),
            "available_backends": [k for k, v in self._backends.items() if v],
            "total_searches": self._search_count,
            "default_weights": DEFAULT_WEIGHTS,
            "max_workers": self.max_workers,
        }

    @property
    def state(self):
        return self._state
