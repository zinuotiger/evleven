# CONSTRAINTS-02: 嵌入模型约束
> evleven | MemoryForge MCP × 多模态记忆引擎

## 文本嵌入模型
all-MiniLM-L6-v2 为默认文本嵌入模型。维度固定为 384。备选方案——text2vec-base-chinese（中文优化，384 维）、all-mpnet-base-v2（768 维，更高精度但更慢）。切换模型后需要重建 vec_memories 虚拟表并重新计算所有嵌入。嵌入模型加载使用 sentence-transformers 库，模型文件缓存在 ~/.cache/torch/sentence_transformers/。

## 图像嵌入模型
CLIP ViT-B/32 为默认图像嵌入模型。维度固定为 512。对比方案——CLIP ViT-L/14（768 维，精度更高但模型 430MB）、SigLIP（Google 优化版，精度略高）。切换模型后需要重建 vec_images 虚拟表。CLIP 模型文件缓存在 ~/.cache/huggingface/hub/。

## 统一向量空间问题
文本向量 384 维和图像向量 512 维不在同一空间。跨模态检索时不能直接做余弦相似度比较。当前方案——各模态独立检索，在融合排序层进行加权组合。备选方案——使用 Bridge Tower 等联合嵌入模型将文本和图像映射到同一空间（但这会增加模型依赖和内存消耗，暂不作为默认方案）。

## 如果嵌入模型下载失败怎么办
HuggingFace Hub 在中国可能被墙。解决方案——使用 HF-Mirror 镜像: export HF_ENDPOINT=https://hf-mirror.com。或手动下载模型文件到本地缓存目录。或使用 ModelScope 作为备选下载源（modelscope 库支持下载 CLIP 和 all-MiniLM）。
