# CONSTRAINTS-07: 生产故障模式
> evleven | MemoryForge MCP × 多模态记忆引擎

## 故障模式 1: SQLite 数据库文件在写入时断电
故障现象: 下次启动时 SQLITE_CORRUPT 错误。根因: 断电时 WAL 文件未完成 checkpoint。恢复: 删除 WAL 和 SHM 文件，SQLite 自动回滚到上一个 checkpoint。检查: 最近 1-2 秒内的写入可能丢失，但数据库整体完整。预防: 使用 UPS 不间断电源，或配置 synchronous=FULL（牺牲性能换取安全）。

## 故障模式 2: 磁盘空间在事务中途耗尽
故障现象: SQLITE_FULL，当前事务回滚。根因: 磁盘空间不足以完成 COMMIT。恢复: 清理磁盘空间后重试操作。事务已自动回滚——不会出现半写入状态。预防: 监控磁盘使用率，设置告警阈值 80%。

## 故障模式 3: CLIP 模型文件被意外删除
故障现象: 下次 image 操作时 ERROR: CLIP model files not found。根因: 磁盘清理工具或手动删除了 ~/.cache/huggingface/ 目录。恢复: 重启服务，CLIP 自动重新下载模型。下载期间（约 2-5 分钟）图像记忆功能不可用但不影响核心功能。预防: 将模型缓存目录配置到持久化存储路径。

## 故障模式 4: Whisper 转录结果完全错误（中文识别为英文）
故障现象: 中文音频的转录结果为乱码英文。根因: Whisper tiny 模型对中文的识别能力弱于英文（tiny 模型主要训练数据为英文）。恢复: 使用更大的模型（base 或 small，中文识别率显著提升）。或显式设置 language='zh' 参数。预防: 生产环境建议使用 Whisper base 模型（74MB，中英文都较好）。

## 故障模式 5: 审查队列堆积
故障现象: review_queue 表增长到数千条。根因: 大量低置信度记忆（confidence < 0.3）被自动入队但无人审批。恢复: 批量处理——调用 memory_queue_process(batch_size=50, action='skip') 跳过不重要的。或提高 confidence 阈值减少入队量。预防: 设置自动清理——超过 30 天未处理的队列项自动标记为 expired。

## 故障模式 6: 跨模态检索内存溢出
故障现象: cross_modal_search 报 OOM。根因: CLIP 模型和 Whisper 模型同时加载在内存中（合计约 400MB）加上大批量检索结果。恢复: 降低 top_k 参数或分批检索。或限制同时加载的模型数量——不使用时卸载模型。预防: 监控内存使用，设置 max_workers=2 而非 4。

## 故障模式 7: tree-sitter 解析器对 TypeScript 4.0+ 语法报错
故障现象: 新语法特性的 TypeScript 代码解析失败。根因: tree-sitter 的语言语法版本滞后于语言本身的演进。恢复: 降级为纯文本嵌入（text_only_mode=true）。预防: 定期更新 tree-sitter 语言包——pip install --upgrade tree-sitter-languages。

## 故障模式 8: 多 Agent 并发写入同一记忆导致冲突
故障现象: 两个 Agent 同时 update 同一条记忆。根因: SQLite 在 WAL 模式下的乐观并发——第二个 COMMIT 检测到冲突。恢复: 应用层实现重试——捕获 SQLITE_BUSY，等待 100ms 后重试（最多 3 次）。预防: 设计上避免多 Agent 同时修改同一条记忆——通过 entity 隔离减少冲突。

## 故障模式 9: API Key 在日志中泄露
故障现象: 日志文件包含明文 API Key。根因: 日志脱敏逻辑有遗漏——某些错误消息包含了完整的 Authorization header。恢复: 立即轮转泄露的 API Key，清理日志文件。预防: 在日志框架层面做脱敏——拦截所有包含 'sk-' 或 'Bearer' 的字符串并替换为 '***'。

## 故障模式 10: 向量检索随着数据量增大性能退化
故障现象: 10 万条以上记忆的检索延迟超过 1 秒。根因: sqlite-vec 的线性扫描在大数据量下退化（sqlite-vec 目前不支持近似索引）。恢复: VACUUM + REINDEX。如果仍慢，考虑切换到支持近似搜索的向量索引（如 FAISS，但违反零依赖原则）。预防: 单实例记忆数控制在 10 万以内，超出时分库。
