# DIS-02: CLIPRetriever 实现规格 (clip_retriever.py)
> evleven | 深度实现规格系列 | 2/10 | 版本: v2.0

## 模块职责
CLIPRetriever负责图像和文本的联合嵌入。基于CLIP ViT-B/32模型(约150MB)，将图像编码为512维向量，将文本编码为同空间的512维向量。实现文本搜图、以图搜图、图像批量索引功能。LRU缓存图像嵌入以避免重复编码。

## 状态机
UNLOADED→LOADING→READY⇄ENCODING→ERROR

## 完整方法规格

### load_model(model_name='openai/clip-vit-base-patch32')
第1步: state='LOADING'。第2步: from transformers import CLIPModel, CLIPProcessor。若ImportError→ERR-MOD-001提示pip install transformers torch pillow。第3步: CLIPModel.from_pretrained(model_name)下载并加载模型(首次约150MB)。第4步: device='cuda' if torch.cuda.is_available() else 'cpu'。第5步: model.to(device)。第6步: state='READY'。

### encode_image(image_path_or_pil)
第1步: 检查state=='READY'否则ERR-MOD-001。第2步: 若为路径则PIL.Image.open打开。第3步: 检查大小≤10MB否则ERR-MOD-003。第4步: 查LRU缓存——计算SHA256，命中直接返回。第5步: processor(images=image, return_tensors='pt')→缩放224×224+归一化。第6步: torch.no_grad()下model.get_image_features→512维向量。第7步: L2归一化→向量长度为1。第8步: 转numpy(512,)。第9步: 写入缓存。第10步: state='READY'。

### encode_text(text)
同encode_image但使用processor(text=text, truncation=True, max_length=77)。文本编码器最多77个token。返回512维向量(与图像在同一向量空间)。

### search_by_text(query_text, top_k=5)
第1步: 编码query_text→512d。第2步: 对索引中每张图像计算余弦相似度=dot(query_emb, image_emb)。第3步: 排序取top_k。第4步: 返回[(image_path, similarity, metadata)]。

### search_by_image(image_path, top_k=5)
以图搜图——编码查询图像→与索引中图像计算相似度→排序返回。

### index_image(image_path, metadata=None)
编码图像并添加到self._indexed_images列表。metadata可选——可存储描述文本、标签等，在搜索结果中返回。

## 关键数据结构
ImageEmbedding: image_path(str), image_hash(str,SHA256), embedding(ndarray 512), metadata(dict), indexed_at(float)。CLIPConfig: model_name, device, batch_size(1), cache_size(1000), max_image_mb(10)。

## 性能基准
单张图像编码P50=50ms(CPU)/5ms(GPU)。批量编码(10张) P50=300ms(CPU)/30ms(GPU)。缓存命中时返回<1ms。文本编码P50=10ms(CPU)。

## 已知限制
CLIP ViT-B/32对中文图像文本的理解弱；224×224分辨率丢失细节；不支持SVG/TIFF格式；GPU内存不足时自动回退CPU(慢10-20倍)。

## 关联文档: DIS-01(db存储), TST.md §B
