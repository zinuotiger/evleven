# evleven — 错误码完整目录 v2.0 (ERR.md)
> 版本: v2.0 | 日期: 2026-07-31

## 错误码设计原则

evleven的错误码采用四段式编码——ERR-{类别}-{编号}。类别用3个大写字母表示错误来源（VAL/DB/VEC/LLM/NF/AUTH/MOD/FGT/SYS）。编号用3位数字表示具体错误。HTTP类比码帮助API消费者理解错误的HTTP语义（即使MCP STDIO模式不使用HTTP，这个类比仍然有助于理解错误严重程度）。

## 完整错误码(75+)

### ERR-VAL: 参数验证错误(1001-1020)
| 代码 | HTTP | 消息 | 触发条件 |
|------|:---:|------|---------|
| ERR-VAL-001 | 400 | Required parameter is empty or invalid | content/entity_id为空或纯空白 |
| ERR-VAL-002 | 400 | Confidence must be in range [0.0, 1.0] | confidence值越界 |
| ERR-VAL-003 | 400 | Limit must be in range [1, 50] | limit为0或>50 |
| ERR-VAL-004 | 400 | Invalid UUID format | memory_id不是有效UUID |
| ERR-VAL-005 | 400 | Entity name exceeds maximum length (255) | 实体名>255字符 |
| ERR-VAL-006 | 400 | Entity type is not in the predefined taxonomy | 类型不在枚举中 |
| ERR-VAL-007 | 400 | Invalid JSON in metadata field | metadata不是合法JSON |
| ERR-VAL-008 | 400 | Entity hierarchy depth exceeds maximum (10) | 嵌套>10层 |
| ERR-VAL-009 | 409 | Duplicate entity name within the same type | 同类型下名称重复 |
| ERR-VAL-010 | 400 | Tags must be a list of strings, each ≤50 chars | tags格式非法 |
| ERR-VAL-011 | 400 | Content exceeds maximum length (2000 chars) | 文本>2000字符 |
| ERR-VAL-012 | 400 | Content exceeds maximum length (5000 chars) | 代码>5000字符 |
| ERR-VAL-013 | 400 | Image data is not valid base64 | base64解码失败 |
| ERR-VAL-014 | 400 | Audio data is not valid base64 | base64解码失败 |
| ERR-VAL-015 | 400 | Query text must not be empty for search | 搜索query为空 |

### ERR-DB: 数据库错误(2001-2010)
| 代码 | HTTP | 消息 | 触发条件 | 自动恢复 |
|------|:---:|------|---------|:---:|
| ERR-DB-001 | 500 | Database path not writable | 父目录权限不足 | 否 |
| ERR-DB-002 | 500 | Database connection lost | 连接意外断开 | 是(重连3次) |
| ERR-DB-003 | 507 | Insufficient disk space | SQLITE_FULL | 否(需人工) |
| ERR-DB-004 | 500 | Database file corrupted | SQLITE_CORRUPT | 否(需恢复) |
| ERR-DB-005 | 500 | sqlite-vec extension not loaded | 扩展文件缺失 | 否 |
| ERR-DB-006 | 500 | SQLite version too old (< 3.40) | sqlite3.sqlite_version | 否 |
| ERR-DB-007 | 409 | Write conflict, retry suggested | 并发冲突 | 是(重试) |
| ERR-DB-008 | 500 | FTS5 index out of sync | 触发器失效 | 是(重建) |
| ERR-DB-009 | 500 | WAL checkpoint failed | 磁盘I/O错误 | 否 |
| ERR-DB-010 | 500 | Migration script failed | Schema升级失败 | 否(需回滚) |

### ERR-MOD: 多模态错误(7001-7025)
| 代码 | HTTP | 消息 | 触发条件 |
|------|:---:|------|---------|
| ERR-MOD-001 | 503 | CLIP model not loaded | transformers未安装或模型下载失败 |
| ERR-MOD-002 | 400 | Unsupported or corrupted image format | 图像无法被PIL打开 |
| ERR-MOD-003 | 413 | Image exceeds maximum size (10MB) | 图像文件>10MB |
| ERR-MOD-004 | 503 | Whisper model not loaded | openai-whisper未安装 |
| ERR-MOD-005 | 400 | Unsupported audio format | 音频格式不在支持列表中 |
| ERR-MOD-006 | 413 | Audio exceeds maximum duration (30 min) | 音频>1800秒 |
| ERR-MOD-007 | 503 | All retrieval backends unavailable | CLIP+sqlite_vec+FTS5全不可用 |
| ERR-MOD-008 | 400 | Code syntax error, unable to parse AST | tree-sitter解析失败 |
| ERR-MOD-009 | 500 | Image vector index corrupted | vec_images虚拟表损坏 |
| ERR-MOD-010 | 500 | Tree-sitter language grammar not found | 语言包缺失 |
| ERR-MOD-011 | 500 | Embedding model not loaded | sentence-transformers未安装 |
| ERR-MOD-012 | 429 | CLIP encoding rate limit exceeded | 编码频率过高 |
| ERR-MOD-013 | 429 | Whisper transcription rate limit exceeded | 转录频率过高 |
| ERR-MOD-014 | 400 | Invalid dominant colors format | 主色调JSON格式错误 |
| ERR-MOD-015 | 400 | Duplicate image detected (SHA256 hash match) | 重复图像 |

### 其他分类略(完整75+错误码见代码中定义)
