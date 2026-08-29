# evleven — 日志规格 (LOG.md)
> 版本: v1.0 | 日期: 2026-07-31

## 日志层级

| 级别 | 用途 | 示例 |
|:---:|------|------|
| DEBUG | 开发调试，包含每次 MCP 调用的参数和耗时 | [DEBUG] server: memory_create called, entity=agent_01, content_len=42 |
| INFO | 生产运行，服务启停、扫描完成、关键操作 | [INFO] scheduler: L3 scan completed, merged=3, concepts=2, duration=2.3s |
| WARNING | 性能告警，降级行为 | [WARNING] clip: model not loaded, skipping image search |
| ERROR | 功能故障，需要关注但不阻断服务 | [ERROR] llm: deepseek timeout 60s, falling back to dashscope |
| CRITICAL | 服务不可用，需要立即处理 | [CRITICAL] db: SQLITE_CORRUPT, service unavailable |

## 日志格式

统一格式: 时间戳 [级别] 模块: 消息 | 附加字段

示例: 2026-07-31T17:30:00.123Z [INFO] scheduler: L3 scan completed | entity=agent_01 merged=3 concepts=2 duration=2300ms

时间戳使用 ISO8601 含毫秒和时区。模块名使用短标识——db, clip, whisper, ast, xmodal, server, scheduler, llm, web, config。

## 敏感信息脱敏

API Key 脱敏为 sk-***（保留前 3 字符）。memory content 超过 200 字符截断。entity_id 不脱敏（用于追踪）。client_ip 不脱敏（安全审计需要）。

## 日志输出

STDOUT: 适合 systemd/journald 管理，所有级别。文件: 路径由 LOG_FILE 环境变量指定，超过 100MB 自动轮转（保留 10 个历史文件）。WebSocket: 实时推送到 Web Panel 的日志流（仅 WARNING 及以上级别）。

## 关键事件日志

服务启动: [INFO] server: starting evleven v1.0, python=3.11.9, db=./memory_forge.db, embeddings=all-MiniLM-L6-v2
模型加载: [INFO] clip: model loaded, name=openai/clip-vit-base-patch32, device=cpu, size=150MB, duration=3.2s
记忆创建: [INFO] db: memory created, id=<uuid>, type=semantic, entity=agent_01, confidence=0.85
L3 扫描: [INFO] scheduler: L3 scan triggered, write_count=100, entities=5
L3 完成: [INFO] scheduler: L3 completed, merged=8, LLM=deepseek, tokens=4567, cost=0.0046
L4 完成: [INFO] scheduler: L4 completed, concepts=3, clusters=3
L5 完成: [INFO] scheduler: L5 completed, procedures=1, patterns=1
LLM 降级: [WARNING] llm: deepseek unavailable, switched to dashscope
LLM 全 down: [ERROR] llm: all providers unavailable, running in rule-only mode
跨模态: [INFO] xmodal: search completed, query_len=15, modalities=all, results=10, duration=48ms
服务关闭: [INFO] server: shutting down, uptime=86400s, mems_created=12345
