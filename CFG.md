# evleven — 配置参考 (CFG.md)
> 版本: v1.0 | 日期: 2026-07-31

## 环境变量完整列表

| 变量名 | 类型 | 默认值 | 必填 | 说明 |
|--------|------|--------|:---:|------|
| DEEPSEEK_API_KEY | str | — | 是 | DeepSeek API 密钥，以 sk- 开头 |
| DASHSCOPE_API_KEY | str | — | 是 | 阿里云 DashScope API 密钥 |
| MEMORY_FORGE_DB_PATH | str | ./memory_forge.db | 否 | 数据库文件路径 |
| EMBEDDING_DIM | int | 384 | 否 | 文本向量维度(384 或 768) |
| MEMORY_FORGE_WEB_ENABLED | bool | false | 否 | 是否启用 Web 管理面板 |
| MEMORY_FORGE_WEB_PORT | int | 8765 | 否 | Web 面板端口(1024-65535) |
| MEMORY_FORGE_WEB_HOST | str | 127.0.0.1 | 否 | Web 面板绑定地址 |
| EVLEVEN_API_TOKEN | str | auto-gen | 否 | Web 面板 API 认证 Token |
| L3_THRESHOLD | int | 5 | 否 | L3 整合触发的最小相似记忆数(3-20) |
| L4_THRESHOLD | int | 20 | 否 | L4 概念抽取的聚类最小大小(10-100) |
| L5_THRESHOLD | int | 50 | 否 | L5 蒸馏的最小情景记忆数(10-200) |
| SCAN_TRIGGER_COUNT | int | 100 | 否 | 触发 L3-L5 扫描的写入次数(50-500) |
| CLIP_MODEL_NAME | str | openai/clip-vit-base-patch32 | 否 | CLIP 模型名称(HuggingFace) |
| WHISPER_MODEL_SIZE | str | tiny | 否 | Whisper 模型大小(tiny/base/small/medium/large) |
| LOG_LEVEL | str | INFO | 否 | 日志级别(DEBUG/INFO/WARNING/ERROR) |
| LOG_FILE | str | — | 否 | 日志文件路径(不设则输出到 STDOUT) |
| HTTP_PROXY | str | — | 否 | HTTP 代理(用于 API 调用) |
| HTTPS_PROXY | str | — | 否 | HTTPS 代理 |

## config.json 示例

config.json 是可选文件，路径由 MEMORY_FORGE_CONFIG_PATH 环境变量指定。所有配置项都可以通过环境变量覆盖——环境变量优先级高于 config.json。

config.json 的结构:
- database: {path, embedding_dim}
- models: {clip_model, whisper_size}
- learning: {l3_threshold, l4_threshold, l5_threshold, scan_trigger_count}
- web: {enabled, port, host, api_token}
- logging: {level, file}

环境变量覆盖规则: 环境变量名 = 配置路径转大写加前缀。例如 database.path → MEMORY_FORGE_DB_PATH。

## 配置验证

启动时按以下顺序验证:
1. 读取 config.json（如果存在）
2. 读取环境变量（覆盖 config.json 中的值）
3. 检查必填项——DEEPSEEK_API_KEY 和 DASHSCOPE_API_KEY 必须非空
4. 类型转换——int 字段调用 int()，bool 字段判断是否为 'true'/'1'/'yes'
5. 范围校验——端口、阈值在有效范围内
6. 若验证失败，打印错误列表并退出（exit code 1）
