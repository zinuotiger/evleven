# PERF-TUNING: 性能调优指南
> evleven | 版本: v1.0 | 日期: 2026-07-31

## 概述

evleven 的默认配置适合"开箱即用"的小规模场景（< 1 万条记忆）。当记忆规模增长到 10 万+ 时，需要针对性地调优。本文档从 SQLite、嵌入模型、检索、LLM 调用、多模态五个维度提供调优建议。

## SQLite 调优

PRAGMA cache_size = -128000（128MB 缓存，默认 2MB 太小）。PRAGMA mmap_size = 268435456（256MB 内存映射）。PRAGMA synchronous = NORMAL（WAL 模式下安全，比 FULL 快 2-3 倍）。PRAGMA temp_store = MEMORY。定期 VACUUM——当 freelist_count > 页面总数 × 30% 时执行。定期 REINDEX——每 10 万次写入后执行一次。

## 嵌入模型调优

all-MiniLM-L6-v2 的 batch_size 建议 CPU 为 8、GPU 为 32。启用 normalize_embeddings=True（L2 归一化）后余弦相似度简化为点积。使用 sentence-transformers 的 encode 方法而非手动 tokenize + forward——前者有内置的批处理和内存管理。

## 检索调优

向量检索的 min_similarity 默认 0.3——降低到 0.2 会返回更多结果但噪声增加，提高到 0.5 会过滤掉大部分结果但精准度提升。FTS5 的 BM25 默认参数通常不需要调整，但如果中文分词效果差，考虑替换 Jieba 分词为 pkuseg。混合检索的融合权重默认 text=0.6, bm25=0.4——如果用户经常做精确关键词搜索，提高 bm25 权重；如果用户经常做语义搜索，提高向量权重。

## 多模态调优

CLIP 模型默认使用 CPU 推理——如果有 NVIDIA GPU，设置 device='cuda' 可获得 10-20 倍加速。Whisper tiny 模型在 CPU 上转录 30 秒音频约需要 1-3 秒——如果批量转录，使用多进程并行（而非多线程，因为 Python GIL 限制了 CPU 密集型操作的多线程效率）。图像记忆的 OCR 是可选的——如果不需要按图像中的文字搜索，关闭 OCR 以节省处理时间。
