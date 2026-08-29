"""
evleven - CLIP 图像检索模块
基于 CLIP ViT-B/32 模型的图像和文本联合嵌入。
提供图像编码、文本编码、文本搜图、以图搜图功能。
LRU 缓存图像嵌入以避免重复编码。
"""

import os
import hashlib
import logging
from typing import Optional, List, Tuple, Union, Dict, Any
from collections import OrderedDict

import numpy as np

logger = logging.getLogger("evleven.clip")

# 错误码
ERR_MOD_001 = "ERR-MOD-001"  # CLIP model not loaded
ERR_MOD_002 = "ERR-MOD-002"  # Unsupported or corrupted image format
ERR_MOD_003 = "ERR-MOD-003"  # Image exceeds maximum size
ERR_MOD_009 = "ERR-MOD-009"  # Image vector index corrupted
ERR_MOD_012 = "ERR-MOD-012"  # CLIP encoding rate limit exceeded


class CLIPError(Exception):
    """CLIP 模块异常"""
    def __init__(self, code: str, message: str, http_status: int = 400):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"{code}: {message}")


class LRUCache:
    """LRU 缓存实现"""

    def __init__(self, capacity: int = 1000):
        self.capacity = capacity
        self.cache = OrderedDict()

    def get(self, key: str) -> Optional[np.ndarray]:
        if key not in self.cache:
            return None
        self.cache.move_to_end(key)
        return self.cache[key]

    def put(self, key: str, value: np.ndarray):
        if key in self.cache:
            self.cache.move_to_end(key)
        self.cache[key] = value
        if len(self.cache) > self.capacity:
            self.cache.popitem(last=False)

    def __len__(self):
        return len(self.cache)

    def clear(self):
        self.cache.clear()


class CLIPRetriever:
    """
    CLIP 图像-文本联合嵌入检索器。

    基于 CLIP ViT-B/32 模型，提供：
    - 图像编码（512 维向量）
    - 文本编码（512 维向量，与图像同一空间）
    - 文本搜图
    - 以图搜图
    - LRU 缓存避免重复编码
    """

    def __init__(self, model_name: str = "openai/clip-vit-base-patch32",
                 device: str = None, cache_size: int = 1000):
        """
        初始化 CLIP 检索器。

        Args:
            model_name: HuggingFace 模型名称
            device: 设备（cpu/cuda），None 自动选择
            cache_size: LRU 缓存大小
        """
        self.model_name = model_name
        self.device = device
        self.cache_size = cache_size

        self._model = None
        self._processor = None
        self._state = "UNINITIALIZED"
        self._cache = LRUCache(cache_size)
        self._index = {}  # {image_id: {embedding, metadata}}
        self._encode_count = 0
        self._last_encode_time = 0

        # 自动检测设备
        if self.device is None:
            try:
                import torch
                self.device = "cuda" if torch.cuda.is_available() else "cpu"
            except ImportError:
                self.device = "cpu"

        logger.info(f"CLIPRetriever initialized, device={self.device}, model={model_name}")

    def load_model(self) -> None:
        """
        下载并加载 CLIP 模型（约 150MB）。

        Raises:
            CLIPError: 模型加载失败
        """
        if self._state == "READY":
            return

        self._state = "LOADING"
        logger.info(f"Loading CLIP model: {self.model_name}")

        try:
            from transformers import CLIPModel, CLIPProcessor
            import torch

            self._model = CLIPModel.from_pretrained(self.model_name)
            self._processor = CLIPProcessor.from_pretrained(self.model_name)
            self._model.to(self.device)
            self._model.eval()

            self._state = "READY"
            logger.info(f"CLIP model loaded successfully, device={self.device}")

        except ImportError as e:
            self._state = "FAILED"
            raise CLIPError(
                ERR_MOD_001,
                f"CLIP dependencies not installed: {e}. "
                f"Please install with: pip install transformers torch pillow"
            )
        except Exception as e:
            self._state = "FAILED"
            raise CLIPError(
                ERR_MOD_001,
                f"Failed to load CLIP model: {e}"
            )

    def _ensure_model(self):
        """确保模型已加载"""
        if self._state != "READY":
            self.load_model()

    def _image_hash(self, image_input: Union[str, "Image.Image"]) -> str:
        """生成图像的哈希值用于缓存"""
        try:
            from PIL import Image

            if isinstance(image_input, str):
                # 文件路径：用文件内容哈希
                with open(image_input, "rb") as f:
                    return hashlib.sha256(f.read()).hexdigest()
            else:
                # PIL Image：用像素数据哈希
                import io
                buf = io.BytesIO()
                image_input.save(buf, format="PNG")
                return hashlib.sha256(buf.getvalue()).hexdigest()
        except Exception:
            return str(id(image_input))

    def encode_image(self, image_input: Union[str, "Image.Image"]) -> np.ndarray:
        """
        编码图像为 512 维归一化向量。

        Args:
            image_input: 图像文件路径或 PIL Image 对象

        Returns:
            (512,) ndarray，L2 归一化

        Raises:
            CLIPError: 编码失败
        """
        self._ensure_model()

        # 检查缓存
        img_hash = self._image_hash(image_input)
        cached = self._cache.get(img_hash)
        if cached is not None:
            return cached

        try:
            from PIL import Image

            # 加载图像
            if isinstance(image_input, str):
                if not os.path.exists(image_input):
                    raise CLIPError(ERR_MOD_002, f"Image file not found: {image_input}")

                # 检查文件大小
                file_size = os.path.getsize(image_input)
                if file_size > 10 * 1024 * 1024:  # 10MB
                    raise CLIPError(
                        ERR_MOD_003,
                        f"Image exceeds maximum size (10MB): {file_size} bytes"
                    )

                img = Image.open(image_input)
            else:
                img = image_input

            # 转换为 RGB
            if img.mode != "RGB":
                img = img.convert("RGB")

            # 预处理
            import torch
            with torch.no_grad():
                inputs = self._processor(images=img, return_tensors="pt")
                inputs = {k: v.to(self.device) for k, v in inputs.items()}
                image_features = self._model.get_image_features(**inputs)
                # L2 归一化
                image_features = image_features / image_features.norm(dim=-1, keepdim=True)
                embedding = image_features.cpu().numpy().flatten()

            # 写入缓存
            self._cache.put(img_hash, embedding)
            self._encode_count += 1

            return embedding.astype(np.float32)

        except CLIPError:
            raise
        except Exception as e:
            raise CLIPError(ERR_MOD_002, f"Failed to encode image: {e}")

    def encode_text(self, text: str) -> np.ndarray:
        """
        编码文本为 512 维 CLIP 向量（与图像在同一空间）。

        Args:
            text: 文本内容

        Returns:
            (512,) ndarray，L2 归一化
        """
        self._ensure_model()

        if not text or not text.strip():
            raise CLIPError(ERR_MOD_002, "Text is empty")

        try:
            import torch
            with torch.no_grad():
                inputs = self._processor(text=text, return_tensors="pt", padding=True)
                inputs = {k: v.to(self.device) for k, v in inputs.items()}
                text_features = self._model.get_text_features(**inputs)
                # L2 归一化
                text_features = text_features / text_features.norm(dim=-1, keepdim=True)
                embedding = text_features.cpu().numpy().flatten()

            return embedding.astype(np.float32)

        except Exception as e:
            raise CLIPError(ERR_MOD_002, f"Failed to encode text: {e}")

    def index_image(self, image_id: str, image_input: Union[str, "Image.Image"],
                    metadata: Dict[str, Any] = None) -> None:
        """
        将图像添加到检索索引。

        Args:
            image_id: 图像 ID
            image_input: 图像路径或 PIL Image
            metadata: 元数据
        """
        embedding = self.encode_image(image_input)
        self._index[image_id] = {
            "embedding": embedding,
            "metadata": metadata or {},
        }
        logger.debug(f"Image indexed: {image_id}")

    def remove_from_index(self, image_id: str) -> bool:
        """从索引中移除图像"""
        if image_id in self._index:
            del self._index[image_id]
            return True
        return False

    def search_by_text(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        """
        文本搜图。余弦相似度排序。

        Args:
            query: 文本查询
            top_k: 返回数量

        Returns:
            [{image_id, score, metadata}, ...] 按相似度降序
        """
        if not self._index:
            return []

        query_vec = self.encode_text(query)

        results = []
        for image_id, item in self._index.items():
            # 余弦相似度（已归一化，直接点积）
            score = float(np.dot(query_vec, item["embedding"]))
            results.append({
                "image_id": image_id,
                "score": round(score, 4),
                "metadata": item["metadata"],
            })

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:top_k]

    def search_by_image(self, image_input: Union[str, "Image.Image"],
                        top_k: int = 10) -> List[Dict[str, Any]]:
        """
        以图搜图。

        Args:
            image_input: 查询图像
            top_k: 返回数量

        Returns:
            [{image_id, score, metadata}, ...]
        """
        if not self._index:
            return []

        query_vec = self.encode_image(image_input)

        results = []
        for image_id, item in self._index.items():
            score = float(np.dot(query_vec, item["embedding"]))
            results.append({
                "image_id": image_id,
                "score": round(score, 4),
                "metadata": item["metadata"],
            })

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:top_k]

    def compute_similarity(self, text: str, image_input: Union[str, "Image.Image"]) -> float:
        """
        计算文本和图像的相似度。

        Args:
            text: 文本
            image_input: 图像

        Returns:
            余弦相似度 [0, 1]
        """
        text_vec = self.encode_text(text)
        image_vec = self.encode_image(image_input)
        return float(np.dot(text_vec, image_vec))

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "state": self._state,
            "model_name": self.model_name,
            "device": self.device,
            "index_size": len(self._index),
            "cache_size": len(self._cache),
            "cache_capacity": self.cache_size,
            "total_encoded": self._encode_count,
            "embedding_dim": 512,
        }

    def clear_cache(self):
        """清空缓存"""
        self._cache.clear()
        logger.info("CLIP cache cleared")

    def clear_index(self):
        """清空索引"""
        self._index.clear()
        logger.info("CLIP index cleared")

    @property
    def state(self):
        return self._state

    @property
    def model(self):
        return self._model

    @property
    def processor(self):
        return self._processor
