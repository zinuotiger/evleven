# clip_retriever.py — 编码规格
> evleven | 模块: CLIPRetriever | 行数估算: ~350

## 模块职责
基于 CLIP ViT-B/32 模型的图像和文本联合嵌入。提供图像编码（512维向量）、文本编码、文本搜图、以图搜图功能。LRU 缓存图像嵌入以避免重复编码。

## 依赖
import torch, numpy as np, hashlib, logging
from PIL import Image
from transformers import CLIPModel, CLIPProcessor
from typing import Optional, List, Tuple
from collections import OrderedDict

## 函数清单

### __init__(model_name='openai/clip-vit-base-patch32', device=None, cache_size=1000)
### load_model() -> None
功能: 下载并加载 CLIP 模型（约 150MB）。异常: 网络不可达→ERR-MOD-001，磁盘不足→ERR-MOD-001

### encode_image(image_input: Union[str, Image.Image]) -> np.ndarray
功能: 编码图像为 512 维归一化向量。
伪代码: ① 检查 state==READY ② 加载 PIL Image ③ 检查大小 ≤10MB ④ 查 LRU 缓存 ⑤ processor 预处理(224×224, 归一化) ⑥ model.get_image_features ⑦ L2 normalize ⑧ 写入缓存 ⑨ 返回 (512,) ndarray

### encode_text(text: str) -> np.ndarray
功能: 编码文本为 512 维 CLIP 向量（与图像在同一空间）。

### search_by_text(query: str, top_k: int) -> list
功能: 文本搜图。余弦相似度排序。

### index_image(image_path, metadata) -> None
功能: 将图像添加到检索索引。

## 关联文档: DIS.md §3, TST.md §模块B
