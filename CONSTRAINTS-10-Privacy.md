# CONSTRAINTS-10: 数据隐私
> evleven | MemoryForge MCP × 多模态记忆引擎

## 数据本地化
所有数据存储在本地 SQLite 文件中——不上传任何第三方服务器。LLM API 调用例外——记忆内容作为 prompt 的一部分发送给 DeepSeek 或 DashScope。如果这是隐私关注点，可以禁用 LLM 功能（设置 scan_trigger_count=999999 停用 L3-L5），系统退化为纯本地记忆存储。

## 数据最小化
只存储用户通过 MCP 工具显式传入的数据。不自动采集系统信息、不自动采集用户行为日志（除了审计日志中记录的操作类型和目标 ID）。Web Panel 的访问日志默认关闭——需要显式开启。

## 数据删除
软删除——forget(permanent=False) 将 state 设为 EXPIRED，内容保留用于审计。硬删除——forget(permanent=True) 物理删除记录和关联数据，不可恢复。批量删除——export 后 import 时使用冲突策略 skip（过滤掉不需要的记忆），间接实现选择性批量删除。

## GDPR 兼容性
evleven 不是数据处理方——它是用户自己运行的本地软件。但提供 GDPR-adjacent 功能——数据导出（JSON Lines 格式）、数据删除（硬删除）、数据处理记录（审计日志）。数据可移植性——SQLite 单文件可直接复制。
