# Appendix-B — evleven MCP工具完整API规格与错误码目录

> 项目: evleven (第11个项目)
> 定位: MemoryForge MCP × 多模态记忆引擎
> 文档: Appendix-B.md (API规格 + 错误码)
> 版本: v1.0
> 日期: 2026-07-31
> 状态: 草案 → 评审中
> 文档负责人: Agent B2

---

## 本文档说明

本文档是 evleven 的 API 规格与错误码目录，承载以下四项核心内容：

### 文档四大板块
| 章节 | 内容 | 说明 |
|------|------|------|
| 第一章 | MCP工具完整API规格 | 15 个工具的完整契约，含入参表、出参规格、错误码、示例请求与响应 |
| 第二章 | MCP Resources 规格 | 6 个资源的访问模型、MIME、订阅语义 |
| 第三章 | 错误码目录 | 按 8 大类别组织的 70+ 个错误码全量目录 |
| 第四章 | 模态错误码详解 | 新增 ERR-MOD 类别 16 个错误码的专项说明 |

### 阅读对象
| 读者 | 关注点 |
|------|--------|
| 后端工程师 | 工具实现、参数校验、错误抛出 |
| MCP 客户端集成者 | 调用契约、出参解析、错误重试 |
| 测试工程师 | 边界条件、错误注入、负面用例 |
| 运维工程师 | 模态依赖健康、索引状态、降级路径 |

### 版本约定
- 所有工具遵循 MCP (Model Context Protocol) 规范，经 FastMCP 暴露。
- 所有错误统一为结构化错误对象，携带 code + message + recoverable + retryable 四要素。
- 本文档为纯文本规格，不含任何代码块；所有示例以伪代码表格形式呈现。

### 术语与缩写
| 缩写 | 全称 | 说明 |
|------|------|------|
| MCP | Model Context Protocol | 模型上下文协议 |
| FTS5 | Full-Text Search 5 | SQLite 全文检索扩展 |
| RRF | Reciprocal Rank Fusion | 倒数排名融合算法 |
| SM-2 | SuperMemo-2 | 间隔重复记忆算法 |
| CLIP | Contrastive Language-Image Pre-training | 图文联合嵌入模型 |
| UUID | Universally Unique Identifier | 通用唯一标识符 |
| BLOB | Binary Large Object | 二进制大对象 |
| WAL | Write-Ahead Logging | 预写日志 |
| AST | Abstract Syntax Tree | 抽象语法树 |
| OCR | Optical Character Recognition | 光学字符识别 |
| base64 | Base64 encoding | 二进制文本编码 |

---

# 第一章 MCP工具完整API规格

## 1.1 工具集总览 (15 个)

evleven 提供 15 个 MCP 工具：继承自 Ten/MemoryForge 的 12 个工具 + evleven 新增的 3 个多模态工具。

### 工具清单总表
| 编号 | 工具名 | 归属 | 类别 | 模态 | 创建/检索/生命周期 |
|:----:|--------|:----:|:----:|:----:|-------------------|
| 1 | memory_create | 继承 Ten | 创建类 | 文本 | 创建 |
| 2 | memory_read | 继承 Ten | 检索类 | 文本 | 读取 |
| 3 | memory_update | 继承 Ten | 生命周期类 | 文本 | 更新 |
| 4 | memory_delete | 继承 Ten | 生命周期类 | 文本 | 删除 |
| 5 | memory_search | 继承 Ten | 检索类 | 文本 | 检索 |
| 6 | memory_queue_add | 继承 Ten | 生命周期类 | 文本 | 入队 |
| 7 | memory_queue_process | 继承 Ten | 生命周期类 | 文本 | 处理 |
| 8 | memory_export | 继承 Ten | 数据类 | 全模态 | 导出 |
| 9 | memory_import | 继承 Ten | 数据类 | 全模态 | 导入 |
| 10 | entity_create | 继承 Ten | 实体类 | 文本 | 创建 |
| 11 | entity_link | 继承 Ten | 实体类 | 文本 | 链接 |
| 12 | memory_stats | 继承 Ten | 洞察类 | 全模态 | 统计 |
| 13 | memory_create_image | 新增 | 创建类 | 图像 | 创建 (CLIP) |
| 14 | memory_create_audio | 新增 | 创建类 | 音频 | 创建 (Whisper) |
| 15 | memory_search_cross_modal | 新增 | 检索类 | 全模态 | 跨模态检索 |

### 工具分类矩阵
| 类别 | 工具 | 使用频率 | 权限级别 |
|------|------|:--------:|:--------:|
| 创建类 | create, create_image, create_audio | 高 | 写 |
| 检索类 | read, search, search_cross_modal | 高 | 读 |
| 生命周期类 | update, delete, queue_add, queue_process | 中 | 写/破坏性 |
| 数据类 | export, import | 中 | 写 |
| 实体类 | entity_create, entity_link | 中 | 写 |
| 洞察类 | stats | 低 | 读 |

### 工具调用通用约定
一、所有工具均接受 MCP 标准参数封装，参数名小写下划线。
二、所有工具返回统一结果对象：success（布尔）、data（对象或数组）、error（错误对象，失败时）。
三、所有工具的幂等性：memory_create 具备内容去重逻辑；entity_link 具备对称性处理。
四、所有工具的错误均遵循第四章错误码目录，错误对象结构统一。

---

## 1.2 memory_create — 创建文本记忆

### 1.2.1 功能定位
创建一条文本语义记忆。这是 evleven 最基本的写入工具，支持内容去重（通过内容散列与语义相似度双重判定）与置信度验证。

### 1.2.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| content | TEXT | ✓ | 长度 1 ~ 10000 字符；不得为纯空白 | 记忆的正文内容 |
| entity_id | UUID | ✗ | 必须为已存在实体 ID | 关联实体；不填则自动创建匿名单实体 |
| confidence | FLOAT | ✗ | 默认 0.8；范围 0.0 ~ 1.0 | 置信度；低于 0.5 需显式确认 |
| tags | ARRAY | ✗ | 最多 32 个；每个长度 1 ~ 64 字符 | 标签数组，用于检索过滤 |
| source | TEXT | ✗ | 长度 1 ~ 256 字符 | 记忆来源，如 Chat/File/Sensor |

### 1.2.3 去重逻辑
一、内容散列去重：对 content 计算 SHA-256 散列，若存在同散列且未删除的记忆，则返回已存在记忆的 ID，不重复写入。
二、语义相似度去重：对 content 计算 384 维向量，与近 24 小时内同 entity_id 下的记忆进行余弦相似度比对；相似度大于 0.95 视为重复，仍写入但标记 duplicate 标志并返回原记忆 ID 提示。

### 1.2.4 置信度验证
一、confidence 必须为有限浮点数（非 NaN、非 Infinity）。
二、confidence 低于 0.5 时，工具返回 warning 提示，但仍允许写入。
三、confidence 高于 1.0 或低于 0.0 时，直接抛出 ERR-VAL-007。

### 1.2.5 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| memory_id | UUID | 新建 (或去重命中) 记忆的 ID |
| state | TEXT | 初始状态 "HOT" |
| duplicate | BOOL | 是否为语义去重命中的记忆 |
| embedding_dim | INT | 文本向量维度 384 |

### 1.2.6 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-VAL-001 | content 为空或超过长度限制 |
| ERR-VAL-002 | tags 数量或单项长度超限 |
| ERR-VAL-003 | source 超长 |
| ERR-VAL-007 | confidence 超出 0.0~1.0 范围 |
| ERR-NF-003 | entity_id 不存在 |
| ERR-VEC-001 | 文本模型嵌入失败 |
| ERR-DB-001 | 数据库写入事务失败 |

### 1.2.7 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_create；参数 content 等于 上海分公司Q3营收同比增长12%，主要来自B2B线；entity_id 等于 e7f2...；confidence 等于 0.92；tags 等于 [财务, 营收, Q3]；source 等于 Meeting |
| 成功响应 | success 等于 真；data 等于 memory_id 为 m1a2...、state 为 HOT、duplicate 为 假、embedding_dim 为 384 |
| 语义重复响应 | success 等于 真；data 等于 memory_id 为已有ID、state 为 HOT、duplicate 为 真、embedding_dim 为 384 |
| 失败响应 | success 等于 假；error 等于 类型 ERR-VAL-001、message 为 content不能为空、recoverable 为 假、retryable 为 假 |

---

## 1.3 memory_read — 读取记忆

### 1.3.1 功能定位
按 UUID 读取一条记忆的完整信息，包括内容、元数据、向量维度、访问统计数据。读取操作会触发访问事件，用于更新热度并重置 FLC 衰减时钟。

### 1.3.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| memory_id | UUID | ✓ | 必须为合法 UUID 格式 | 目标记忆 ID |
| include_vector | BOOL | ✗ | 默认 false | 是否返回嵌入向量（高开销） |
| include_raw | BOOL | ✗ | 默认 false | 是否返回原始 BLOB（图像/音频原始数据时启用） |

### 1.3.3 访问事件与衰减重置
一、每次成功读取会将记忆的访问次数 access_count 加一，并更新 last_access_ts。
二、读取会触发热度计算：热度 = f(访问次数, 最近访问时间, 重要性)；高热度可状态迁移回 HOT。
三、FLC 衰减时钟在访问时重置，避免近期被读取的记忆被扫描为 EXPIRED。
四、软删除的记忆读取返回 ERR-NF-001。

### 1.3.4 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| memory_id | UUID | 记忆 ID |
| content | TEXT | 记忆正文 |
| entity_id | UUID | 关联实体 |
| type | TEXT | 记忆类型 (text/image/audio/code) |
| confidence | FLOAT | 置信度 |
| tags | ARRAY | 标签数组 |
| source | TEXT | 来源 |
| state | TEXT | FLC 状态 (HOT/WARM/COLD/EXPIRED) |
| importance | INT | 重要性 (0~100) |
| access_count | INT | 累计访问次数 |
| created_at | TEXT | 创建时间 (ISO 8601) |
| updated_at | TEXT | 最近更新时间 |
| embedding | ARRAY | include_vector 为真时返回向量 |

### 1.3.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-NF-001 | memory_id 不存在或已软删除 |
| ERR-VAL-004 | memory_id 格式非法 |
| ERR-DB-002 | 读取查询失败 |
| ERR-FGT-003 | 记忆处于 FROZEN 冻结期不可读取 |

### 1.3.6 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_read；参数 memory_id 等于 m1a2...；include_vector 等于 false；include_raw 等于 false |
| 成功响应 | success 等于 真；data 等于 content 为 上海分公司Q3营收同比增长12%...、state 为 HOT、importance 为 72、access_count 为 15 |
| 失败响应 | success 等于 假；error 等于 类型 ERR-NF-001、message 为 记忆不存在或已删除、recoverable 为 假、retryable 为 假 |

---

## 1.4 memory_update — 更新记忆

### 1.4.1 功能定位
更新一条已存在记忆的部分或全部字段。支持部分字段更新（仅更新传入的字段），修改正文会自动触发重新向量化。

### 1.4.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| memory_id | UUID | ✓ | 合法 UUID | 目标记忆 ID |
| content | TEXT | ✗ | 更新后长度同上限；与现有不同才生效 | 新正文，触发重新向量化 |
| entity_id | UUID | ✗ | 合法实体 | 重新关联实体 |
| confidence | FLOAT | ✗ | 0.0~1.0 | 更新置信度 |
| tags | ARRAY | ✗ | 数组最长 32 | 覆盖式替换标签集 |
| source | TEXT | ✗ | 最长 256 | 更新来源 |
| importance | INT | ✗ | 0~100 | 更新重要性评分 |

### 1.4.3 部分更新语义
一、仅更新显式传入的非空参数；未传参数保持原值。
二、若传入 content 且与现有 content 不同，则触发重新向量化，删除旧向量、写入新向量。
三、entity_id 变更会同时更新实体-记忆关联索引。
四、更新后的 updated_at 自动刷新，FLC 状态保持原状不因更新而跳变（除非内容语义重大变化）。

### 1.4.4 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| memory_id | UUID | 记忆 ID |
| updated | BOOL | 是否发生实际变更 |
| re_embedded | BOOL | 是否触发重新向量化 |
| fields_changed | ARRAY | 发生变更的字段名列表 |

### 1.4.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-NF-001 | memory_id 不存在 |
| ERR-VAL-004 | memory_id 格式非法 |
| ERR-VAL-005 | 全部更新字段为空（无字段可更新） |
| ERR-VAL-007 | confidence 超范围 |
| ERR-VEC-001 | 重新向量化失败 |
| ERR-DB-003 | 更新事务冲突 |

### 1.4.6 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_update；参数 memory_id 等于 m1a2...；content 等于 上海分公司Q3营收同比增长12%，B2B贡献7个百分点；importance 等于 85 |
| 成功响应 | success 等于 真；data 等于 memory_id 为 m1a2...、updated 为 真、re_embedded 为 真、fields_changed 为 [content, importance] |

---

## 1.5 memory_delete — 软删除与硬删除

### 1.5.1 功能定位
删除一条记忆。支持两级删除：软删除（默认，逻辑标记删除）与硬删除（物理移除，需 confirm 模式，不可逆）。删除操作会发出不可逆警告。

### 1.5.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| memory_id | UUID | ✓ | 合法 UUID | 目标记忆 ID |
| hard_delete | BOOL | ✗ | 默认 false | 是否硬删除 |
| confirm | BOOL | ✗ | 仅 hard_delete 为真时必填 | 硬删除确认标志，必须显式传 true |

### 1.5.3 软删除语义
一、软删除将记忆状态标记为 DELETED，从检索索引中移除，但保留原始记录 30 天以便恢复。
二、软删除的记忆仍可通过内部恢复接口找回（需管理员权限）。
三、被软删除的记忆在 memory_read 中返回 ERR-NF-001。

### 1.5.4 硬删除语义
一、硬删除必须 confirm 等于 true，且 hard_delete 等于 true 双条件满足。
二、硬删除物理移除该记忆的正文、向量、关联标签、关联索引，不可逆。
三、硬删除同时清理图像/音频原始 BLOB（若删除的是多模态记忆）。
四、硬删除后 memory_id 永久失效。

### 1.5.5 不可逆警告
一、硬删除操作前必须返回确认警告对象，包含将被删除的数据项列表。
二、若 confirm 等于 false，工具返回失败，错误码 ERR-VAL-008。

### 1.5.6 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| memory_id | UUID | 被删除记忆 ID |
| deleted | BOOL | 删除是否成功 |
| mode | TEXT | "soft" 或 "hard" |
| blob_freed_bytes | INT | 硬删除时释放的 BLOB 字节数 |

### 1.5.7 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-NF-001 | memory_id 不存在 |
| ERR-VAL-004 | memory_id 格式非法 |
| ERR-VAL-008 | 硬删除未传 confirm 或 confirm 为 false |
| ERR-DB-004 | 删除事务失败 |
| ERR-AUTH-001 | 硬删除权限不足 |

### 1.5.8 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 软删除请求 | 工具 memory_delete；参数 memory_id 等于 m1a2...；hard_delete 等于 false |
| 软删除响应 | success 等于 真；data 等于 memory_id 为 m1a2...、deleted 为 真、mode 为 soft、blob_freed_bytes 为 0 |
| 硬删除请求 | 工具 memory_delete；参数 memory_id 等于 m1a2...；hard_delete 等于 true；confirm 等于 true |
| 未确认警告响应 | success 等于 假；error 等于 类型 ERR-VAL-008、message 为 硬删除需显式确认confirm、recoverable 为 假、retryable 为 假 |

---

## 1.6 memory_search — 混合检索

### 1.6.1 功能定位
通用文本记忆搜索，采用混合检索策略（向量语义检索 + FTS5 全文检索），支持按标签、实体、重要性过滤。这是 evleven 最核心的检索工具。

### 1.6.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| query | TEXT | ✓ | 长度 1 ~ 1000 字符 | 检索关键词或自然语言查询 |
| top_k | INT | ✗ | 默认 5；范围 1 ~ 100 | 返回结果数量 |
| tag | TEXT | ✗ | 单个标签 | 按标签过滤 |
| entity_id | UUID | ✗ | 合法实体 | 按实体过滤 |
| importance_min | INT | ✗ | 0 ~ 100 | 最低重要性过滤 |
| filter_state | ARRAY | ✗ | 状态枚举子集 | 过滤 FLC 状态，默认全部活跃状态 |

### 1.6.3 混合检索策略
一、向量召回：query 经 all-MiniLM 编码为 384 维向量，余弦相似度在 sqlite-vec 中召回 top_k 条。
二、FTS5 召回：query 分词后经 FTS5 全文索引召回 top_k 条。
三、融合排序：采用 RRF (倒数排名融合)，综合向量得分与全文得分产生最终排序。
四、过滤条件（tag/entity/importance/state）在融合前应用于两路召回集合的并集。

### 1.6.4 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| results | ARRAY | 命中记忆列表 |
| — memory_id | UUID | 记忆 ID |
| — content | TEXT | 正文摘要 (截断) |
| — type | TEXT | 记忆类型 |
| — score | FLOAT | 融合得分 0~1 |
| — importance | INT | 重要性 |
| — state | TEXT | FLC 状态 |
| total_hits | INT | 过滤前总命中数 |
| recall_methods | ARRAY | 命中来源 (vector/fts5/both) |

### 1.6.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-VAL-001 | query 为空 |
| ERR-VAL-002 | top_k 超范围 |
| ERR-VEC-001 | 查询向量化失败 |
| ERR-VEC-004 | 向量索引未初始化 |
| ERR-NF-003 | 过滤的 entity_id 不存在 |
| ERR-DB-005 | 检索查询超时 |

### 1.6.6 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_search；参数 query 等于 上海分公司营收；top_k 等于 3；entity_id 等于 e7f2...；importance_min 等于 50 |
| 成功响应 | success 等于 真；data 等于 results 为 数组含3个命中、total_hits 为 7、recall_methods 为 [both, vector, fts5] |
| 命中条目示例 | memory_id 等于 m1a2...、content 为 上海分公司Q3营收同比增长12%...、type 为 text、score 为 0.87 |
| 失败响应 | success 等于 假；error 等于 类型 ERR-VEC-004、message 为 向量索引未初始化请运行初始化、recoverable 为 真、retryable 为 真 |

---

## 1.7 memory_queue_add — 审查队列入队

### 1.7.1 功能定位
将一条或多条记忆加入后台审查队列，等待 SM-2 间隔重复算法处理。用于需要定期复习回访的重要记忆。支持优先级设置与批量入队（批量上限 50 条）。

### 1.7.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| memory_ids | ARRAY | ✓ | 长度 1 ~ 50；每个为合法 UUID | 待审查记忆 ID 列表 |
| priority | INT | ✗ | 默认 1；范围 0 ~ 10 | 审查优先级，越高越先处理 |
| due_override | TEXT | ✗ | ISO 8601 时间 | 覆盖到期时间（默认按 SM-2 计算） |
| reason | TEXT | ✗ | 长度 1 ~ 128 字符 | 入队原因备注 |

### 1.7.3 优先级语义
一、priority 0 表示最低优先级，仅当队列空闲时处理。
二、priority 10 表示最高优先级，插队到队列最前。
三、同优先级按入队时间先入先出。

### 1.7.4 批量约束
一、单次入队条数不得超过 50，超出抛 ERR-VAL-009。
二、批量入队是原子操作：任一条入队失败则整体回滚。
三、重复入队同一 memory_id：若该记忆已在对列中待处理，则更新其优先级而非重复插入。

### 1.7.5 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| enqueued_count | INT | 成功入队条数 |
| queue_position | INT | 队首位置序号 |
| estimated_delay_s | INT | 预估等待秒数 |
| duplicates_updated | INT | 已存在并更新优先级条数 |

### 1.7.6 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-VAL-009 | memory_ids 为空或超过 50 条 |
| ERR-VAL-004 | 任一 UUID 非法 |
| ERR-VAL-010 | priority 超范围 0~10 |
| ERR-NF-001 | 任一 memory_id 不存在 |
| ERR-FGT-002 | 记忆状态不允许入队 |
| ERR-DB-006 | 入队事务失败 |

### 1.7.7 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_queue_add；参数 memory_ids 等于 [m1a2..., m3b4...]；priority 等于 8；reason 等于 重要客户承诺需回访 |
| 成功响应 | success 等于 真；data 等于 enqueued_count 为 2、queue_position 为 5、estimated_delay_s 为 120、duplicates_updated 为 0 |

---

## 1.8 memory_queue_process — 队列处理

### 1.8.1 功能定位
处理审查队列中的待处理记忆，应用 SM-2 间隔重复算法更新记忆的复习排期。支持三种处理动作：review（复习成功）、skip（跳过）、defer（推迟）。

### 1.8.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| memory_ids | ARRAY | ✗ | 长度 1 ~ 100 | 待处理记忆 ID；不传则处理队首批量 |
| action | TEXT | ✓ | review/skip/defer | 处理动作 |
| rating | INT | ✗ | 0 ~ 5；仅 review 用 | SM-2 评分（0 遗忘，5 完美） |
| defer_days | INT | ✗ | 1 ~ 365；仅 defer 用 | 推迟天数，覆盖默认间隔 |

### 1.8.3 SM-2 算法语义
一、review + rating 5：间隔翻倍，重复次数加一，则状态强化为 HOT。
二、review + rating 3~4：间隔按因子增大，状态保持或转为 WARM。
三、review + rating 0~2：间隔重置为初始值，重复次数清零，状态降级。
四、defer：将 due 时间推迟 defer_days 天，不改变重复次数。
五、skip：标记为 de-prioritized，从活跃队列移除但不更新 SM-2 参数。

### 1.8.4 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| processed_count | INT | 已处理条数 |
| actions_applied | ARRAY | 每条记忆的处理动作与新的 due 时间 |
| next_due_ts | TEXT | 队列中最早到期时间 |
| queue_remaining | INT | 剩余待处理条数 |

### 1.8.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-VAL-011 | action 非法（非 review/skip/defer） |
| ERR-VAL-012 | review 未传 rating 或 rating 超范围 |
| ERR-VAL-013 | defer 未传 defer_days 或超范围 |
| ERR-NF-001 | 任一 memory_id 不存在 |
| ERR-DB-007 | SM-2 参数更新失败 |
| ERR-FGT-004 | 记忆处于冻结态不可处理 |

### 1.8.6 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_queue_process；参数 memory_ids 等于 [m1a2...]；action 等于 review；rating 等于 5 |
| 成功响应 | success 等于 真；data 等于 processed_count 为 1、actions_applied 为 数组且新due为下月、next_due_ts 为 2026-09-01T10:00:00Z、queue_remaining 为 4 |
| defer 请求 | 工具 memory_queue_process；参数 memory_ids 等于 [m5c6...]；action 等于 defer；defer_days 等于 14 |

---

## 1.9 memory_export — 记忆导出

### 1.9.1 功能定位
导出记忆数据。支持两种格式：JSON Lines（逐行 JSON，便于增量处理与流式消费）与 SQLite dump（完整数据库快照）。支持按过滤器限定导出范围。

### 1.9.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| format | TEXT | ✓ | jsonl / sqlite | 导出格式 |
| entity_id | UUID | ✗ | 合法实体 | 仅导出该实体记忆 |
| type | TEXT | ✗ | text/image/audio/code | 仅导出该类型 |
| tag | TEXT | ✗ | 单个标签 | 仅导出含该标签记忆 |
| state | ARRAY | ✗ | 状态枚举子集 | 仅导出指定 FLC 状态 |
| created_after | TEXT | ✗ | ISO 8601 | 仅导出该时间后创建记忆 |
| output_path | TEXT | ✓ | 有效写入路径 | 导出的目标文件路径 |

### 1.9.3 JSON Lines 格式语义
一、每行为一个 JSON 对象，含记忆全部元数据（不含原始 BLOB 与向量，除非 include_vectors 开启）。
二、文件 UTF-8 编码，逐行可增量解析。
三、默认展开 tags 数组、过滤空字段。

### 1.9.4 SQLite Dump 语义
一、生成完整数据库的 WAL 一致快照（ACID 保证）。
二、dump 文件为独立 SQLite 文件，可用标准工具打开。
三、dump 包含向量数据（sqlite-vec 表）但需目标端安装 sqlite-vec 扩展方可读取。

### 1.9.5 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| output_path | TEXT | 最终写入路径 |
| records | INT | 导出记录条数 |
| bytes_written | INT | 写入字节数 |
| format | TEXT | 确认导出格式 |

### 1.9.6 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-VAL-014 | format 非法（非 jsonl/sqlite） |
| ERR-VAL-015 | output_path 非法或不可写 |
| ERR-VAL-016 | 过滤器组合无匹配记录 |
| ERR-NF-003 | 过滤的 entity_id 不存在 |
| ERR-DB-008 | 导出读取失败 |
| ERR-AUTH-002 | 无导出权限 |

### 1.9.7 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_export；参数 format 等于 jsonl；entity_id 等于 e7f2...；output_path 等于 /data/export.jsonl |
| 成功响应 | success 等于 真；data 等于 output_path 为 /data/export.jsonl、records 为 42、bytes_written 为 18432、format 为 jsonl |

---

## 1.10 memory_import — 记忆导入

### 1.10.1 功能定位
从 JSON Lines 或 SQLite dump 导入记忆数据。内置冲突解决策略（skip/overwrite/merge）与 dry_run 试运行模式。

### 1.10.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| input_path | TEXT | ✓ | 有效读取路径 | 待导入文件路径 |
| format | TEXT | ✗ | 默认 auto；jsonl/sqlite/auto | 导入格式 |
| conflict | TEXT | ✗ | 默认 skip；skip/overwrite/merge | 冲突解决策略 |
| dry_run | BOOL | ✗ | 默认 false | 试运行，不实际写入 |
| map_entities | BOOL | ✗ | 默认 false | 导入时自动将缺失实体映射到现有实体 |

### 1.10.3 冲突解决策略
| 策略 | 语义 |
|------|------|
| skip | 与现有记忆 ID 或内容散列冲突时，跳过该条，保留现有值 |
| overwrite | 冲突时用导入值覆盖现有记忆（update 语义） |
| merge | 冲突时合并字段：现有字段 + 导入新字段，标签取并集 |

### 1.10.4 dry_run 语义
一、dry_run 等于 true 时，执行全部校验与冲突检测，但不写任何数据。
二、dry_run 返回预期导入条数、冲突条数、失败条数的预览。
三、dry_run 是生产导入前的强制推荐步骤。

### 1.10.5 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| imported_count | INT | 实际导入条数 |
| skipped_count | INT | 冲突跳过条数 |
| overwritten_count | INT | 覆盖更新条数 |
| merged_count | INT | 合并更新条数 |
| failed_count | INT | 解析失败条数 |
| dry_run | BOOL | 是否试运行 |
| preview | ARRAY | dry_run 时的逐条预期结果摘要 |

### 1.10.6 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-VAL-017 | input_path 不存在或不可读 |
| ERR-VAL-018 | format 自动检测失败且未指定 |
| ERR-VAL-019 | conflict 参数非法 |
| ERR-DB-009 | 导入事务失败 |
| ERR-AUTH-003 | 无导入权限 |
| ERR-VEC-005 | 导入需要重建向量索引 |

### 1.10.7 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| dry_run 请求 | 工具 memory_import；参数 input_path 等于 /data/export.jsonl；conflict 等于 merge；dry_run 等于 true |
| dry_run 响应 | success 等于 真；data 等于 dry_run 为 真、imported_count 为 0、skipped_count 为 3、failed_count 为 1、preview 为 数组 |
| 正式导入请求 | 工具 memory_import；参数 input_path 等于 /data/export.jsonl；conflict 等于 merge；dry_run 等于 false |
| 成功响应 | success 等于 真；data 等于 dry_run 为 假、imported_count 为 38、merged_count 为 3、failed_count 为 1 |

---

## 1.11 entity_create — 实体创建

### 1.11.1 功能定位
创建一个实体（Entity）。实体是记忆关联的组织单元，支持类型分类与层级结构（层级深度上限 10）。

### 1.11.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| name | TEXT | ✓ | 长度 1 ~ 128 字符；全局唯一 | 实体名称 |
| type | TEXT | ✓ | person/org/project/topic/location/skill | 实体类型分类 |
| description | TEXT | ✗ | 长度 1 ~ 1000 字符 | 实体描述 |
| parent_id | UUID | ✗ | 合法实体 | 父实体，构成层级树 |
| tags | ARRAY | ✗ | 最多 16 个 | 实体标签 |
| metadata | OBJECT | ✗ | JSON 对象 | 任意扩展元数据 |

### 1.11.3 类型分类
| 类型枚举 | 语义示例 |
|----------|----------|
| person | 个人（用户、成员、客户） |
| org | 组织/公司 |
| project | 项目/仓库 |
| topic | 主题/概念 |
| location | 地点/位置 |
| skill | 技能/能力 |

### 1.11.4 层级深度约束
一、parent_id 提供的层级深度不得超过 10（根节点深度为 1）。
二、深度超出抛 ERR-VAL-020。
三、parent_id 不能形成循环引用。

### 1.11.5 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| entity_id | UUID | 新建实体 ID |
| name | TYPE | 实体名 |
| depth | INT | 层级深度 |
| duplicate | BOOL | 是否命中同名实体（返回已有） |

### 1.11.6 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-VAL-021 | name 为空或超长 |
| ERR-VAL-022 | type 非法枚举值 |
| ERR-VAL-020 | 层级深度超过 10 |
| ERR-VAL-023 | 循环 parent 引用 |
| ERR-NF-003 | parent_id 不存在 |
| ERR-DB-010 | 实体创建失败 |

### 1.11.7 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 entity_create；参数 name 等于 上海分公司；type 等于 org；parent_id 等于 (总部实体ID)；tags 等于 [华东, 子公司] |
| 成功响应 | success 等于 真；data 等于 entity_id 为 e7f2...、depth 为 2、duplicate 为 假 |

---

## 1.12 entity_link — 实体链接

### 1.12.1 功能定位
在两个实体间建立关系链接。关系类型可自定义，且链接具备双向对称语义（自动维护反向链接）。

### 1.12.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| entity_id_a | UUID | ✓ | 合法实体 | 链接端点 A |
| entity_id_b | UUID | ✓ | 合法实体；不能等于 A | 链接端点 B |
| relation_type | TEXT | ✓ | 长度 1 ~ 64 字符 | 关系类型，如 parent/employer/related |
| symmetric | BOOL | ✗ | 默认 true | 是否建立双向对称链接 |
| weight | FLOAT | ✗ | 默认 1.0；0~1 | 关系强度权重 |

### 1.12.3 双向对称语义
一、symmetric 为 true 时，建立 A→B 链接的同时自动建立 B→A 反向链接（关系类型保持相同或反转映射）。
二、删除 A→B 链接时自动删除 B→A。
三、查询实体会返回其入度与出度关系的完整图。

### 1.12.4 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| link_id | UUID | 新建链接 ID |
| created_reverse | BOOL | 是否创建了反向链接 |
| relation_type | TEXT | 关系类型 |
| weight | FLOAT | 关系权重 |

### 1.12.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-VAL-024 | entity_id_a 等于 entity_id_b（自链接） |
| ERR-VAL-025 | relation_type 为空或超长 |
| ERR-NF-003 | 任一端点实体不存在 |
| ERR-DB-011 | 链接插入失败 |
| ERR-VAL-026 | 重复链接（同对实体同关系已存在） |

### 1.12.6 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 entity_link；参数 entity_id_a 等于 e7f2...；entity_id_b 等于 a1b2...；relation_type 等于 parent；symmetric 等于 true |
| 成功响应 | success 等于 真；data 等于 link_id 为 l9x8...、created_reverse 为 真、relation_type 为 parent、weight 为 1.0 |

---

## 1.13 memory_stats — 统计仪表板

### 1.13.1 功能定位
返回记忆系统的统计摘要，包括各类型记忆数量、FLC 状态分布、队列状态、存储占用、模型健康度。结果带有 60 秒缓存以降低重复查询开销。

### 1.13.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| include_model_status | BOOL | ✗ | 默认 false | 是否实时探测模型健康 |
| refresh | BOOL | ✗ | 默认 false | 强制绕过缓存重新计算 |

### 1.13.3 缓存语义
一、统计结果缓存 60 秒，缓存期内多次调用返回同一快照（带 report_time）。
二、refresh 等于 true 强制重建统计并刷新缓存。
三、include_model_status 为 true 时额外探测文本模型、CLIP、Whisper 的可用性（此探测不缓存）。

### 1.13.4 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| totals | OBJECT | 总量统计 |
| — by_type | OBJECT | 各类型数量 (text/image/audio/code) |
| — total_count | INT | 记忆总数 |
| state_distribution | OBJECT | FLC 各状态计数 |
| queue | OBJECT | 队列待处理数、平均间隔 |
| storage_bytes | INT | 存储占用字节数 |
| vector_index | OBJECT | 向量索引条数、维度 |
| model_status | OBJECT | 各模型可用性 (当 include_model_status) |
| report_time | TEXT | 统计生成时间 |
| cached | BOOL | 本次是否命中缓存 |

### 1.13.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-DB-012 | 统计聚合查询失败 |
| ERR-VEC-004 | 向量索引健康检查失败 |
| ERR-LLM-003 | 模型状态探测失败（非致命） |
| ERR-FGT-005 | FLC 状态统计异常 |

### 1.13.6 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_stats；参数 include_model_status 等于 true；refresh 等于 false |
| 成功响应 | success 等于 真；data 等于 totals.by_type 为 [text 120, image 15, audio 8, code 22]、total_count 为 165、cached 为 假、model_status 为 全部健康 |
| 缓存命中响应 | data 等于 cached 为 真、report_time 为 相同时间戳 |

---

## 1.14 memory_create_image — 创建视觉记忆（新增多模态工具）

### 1.14.1 功能定位
创建一条图像记忆。输入图像的文字描述与图像二进制数据（base64 编码），系统通过 CLIP ViT-B/32 模型提取 512 维图像向量，并做 OCR 文本抽取，形成"文本向量 + 图像向量 + OCR 文本"双索引存储，支持未来文搜图与图搜图。

### 1.14.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| content | TEXT | ✓ | 长度 1 ~ 5000 字符 | 图像的文字描述（用于后续文搜图召回） |
| image_data | TEXT | ✓ | base64 编码字符串 | 图像二进制数据的 base64 表示 |
| entity_id | UUID | ✗ | 合法实体 | 关联实体 |
| confidence | FLOAT | ✗ | 默认 0.8；0.0~1.0 | 置信度 |
| tags | ARRAY | ✗ | 最多 32 个 | 标签数组 |
| source | TEXT | ✗ | 长度 1 ~ 256 | 来源 (screen/photo/upload) |
| ocr_lang | TEXT | ✗ | 默认 auto；如 chi_sim/eng | OCR 语言偏好 |

### 1.14.3 处理流程（伪代码步骤）
| 步骤 | 动作 | 说明 |
|------|------|------|
| 1 | 解码校验 | base64 解码 image_data，校验为合法图像格式 |
| 2 | 图像向量化 | CLIP ViT-B/32 提取 512 维图像向量 |
| 3 | OCR 抽取 | 对图像执行 OCR，抽取可见文本 |
| 4 | 文本向量化 | content 与 OCR 文本分别经 all-MiniLM 编码 |
| 5 | 双索引入库 | 写入视觉记忆表；图像向量入跨模态索引；OCR 文本入 FTS5 全文索引 |
| 6 | 返回 | 返回 memory_id 与向量维度 |

### 1.14.4 双索引说明
一、索引一（文本/OCR）：OCR 抽取文本与 content 一并进入 FTS5 与文本向量索引。
二、索引二（图像）：CLIP 512 维向量进入独立的跨模态向量表（sqlite-vec）。
三、两条索引都被 memory_search_cross_modal 的对应路由使用。

### 1.14.5 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| memory_id | UUID | 新记忆 ID |
| type | TEXT | 固定 "image" |
| embedding_dim | INT | CLIP 向量维度 (512) |
| text_embedding_dim | INT | 文本向量维度 (384) |
| ocr_text | TEXT | OCR 抽取的可见文本（可能为空） |
| state | TEXT | 初始 "HOT" |
| clip_available | BOOL | CLIP 模型是否成功加载 |

### 1.14.6 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-MOD-001 | CLIP 模型未加载 |
| ERR-MOD-002 | 图像格式不支持（非 JPEG/PNG/WebP） |
| ERR-MOD-003 | 图像过大（超过宽度/字节上限） |
| ERR-MOD-007 | 跨模态索引未初始化 |
| ERR-MOD-008 | OCR/AST 文本抽取失败 |
| ERR-VAL-027 | image_data 不是合法 base64 |
| ERR-VAL-001 | content 为空 |
| ERR-NF-003 | entity_id 不存在 |
| ERR-DB-013 | 双索引写入事务失败 |
| ERR-VEC-001 | 文本向量嵌入失败 |

### 1.14.7 使用约束与边界
一、图像推荐尺寸不超过 4096×4096 像素，单图字节上限 20MB（超过抛 ERR-MOD-003）。
二、CLIP 不可用时（ERR-MOD-001）可选择降级：仅存 OCR 文本 + content 文本向量，不建图像向量，并在返回中标注 clip_available 为假。

### 1.14.8 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_create_image；参数 content 等于 登录失败报错截图；image_data 等于 base64imageString；entity_id 等于 e7f2...；confidence 等于 0.9；tags 等于 [截图, 报错, 登录] |
| 成功响应 | success 等于 真；data 等于 memory_id 为 im3a...、type 为 image、embedding_dim 为 512、ocr_text 为 登录失败 无效凭证、state 为 HOT、clip_available 为 真 |
| CLIP 降级响应 | success 等于 真；data 等于 memory_id 为 im3b...、oc 文 抽取成功但 embedding_dim 为 0、clip_available 为 假 |
| 失败响应 | success 等于 假；error 等于 类型 ERR-MOD-003、message 为 图像尺寸超过上限4096、recoverable 为 真、retryable 为 真 |

---

## 1.15 memory_create_audio — 创建音频记忆（新增多模态工具）

### 1.15.1 功能定位
创建一条音频记忆。输入音频的文字摘要与音频二进制数据（base64/wav），系统通过本地 Whisper tiny 模型完成离线转录，将转录文本向量化存储，并保留原始音频引用。支持后续文搜音检索。

### 1.15.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| content | TEXT | ✓ | 长度 1 ~ 5000 字符 | 音频的文字摘要 |
| audio_data | TEXT | ✓ | base64 编码字符串（WAV/PCM/MP3） | 音频二进制数据 |
| entity_id | UUID | ✗ | 合法实体 | 关联实体 |
| confidence | FLOAT | ✗ | 默认 0.8；0.0~1.0 | 置信度 |
| tags | ARRAY | ✗ | 最多 32 个 | 标签数组 |
| source | TEXT | ✗ | 长度 1 ~ 256 | 来源 (record/meeting/voice) |
| language | TEXT | ✗ | 默认 auto；如 zh/en | 转录语言偏好 |

### 1.15.3 处理流程（伪代码步骤）
| 步骤 | 动作 | 说明 |
|------|------|------|
| 1 | 解码校验 | 校验 audio_data 为合法音频格式与时长 |
| 2 | 音频转写 | 本地 Whisper tiny 转录为 transcript 文本 |
| 3 | 文本向量化 | transcript 与 content 经 all-MiniLM 编码为 384 维向量 |
| 4 | 引用存储 | 原始音频保存为软引用路径，不直接内嵌大 BLOB |
| 5 | 放回 | transcript 入 FTS5 全文索引 + 文本向量 |
| 6 | 返回 | 返回 memory_id 与转录摘要 |

### 1.15.4 转录降级策略
一、Whisper 不可用（ERR-MOD-004）时，仅存 content 文本向量，transcript 设为空，并在返回标注 transcribed 为假。
二、降级后仍可通过 content 摘要进行部分检索，但无法命中音频内具体转写内容。

### 1.15.5 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| memory_id | UUID | 新记忆 ID |
| type | TEXT | 固定 "audio" |
| transcript | TEXT | 转录文本 |
| transcribed | BOOL | 是否成功转录 |
| audio_duration_ms | INT | 音频时长（毫秒） |
| audio_path | TEXT | 原始音频引用路径 |
| embedding_dim | INT | 文本向量维度 (384) |
| state | TEXT | 初始 "HOT" |

### 1.15.6 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-MOD-004 | Whisper 模型未加载 |
| ERR-MOD-005 | 音频格式不支持 |
| ERR-MOD-006 | 音频时长超过上限（如 30 分钟） |
| ERR-VAL-027 | audio_data 不是合法 base64 |
| ERR-VAL-001 | content 为空 |
| ERR-NF-003 | entity_id 不存在 |
| ERR-DB-014 | 音频记录写入失败 |
| ERR-VEC-001 | 文本向量嵌入失败 |

### 1.15.7 使用约束与边界
一、支持格式：WAV (PCM 16-bit)、MP3、FLAC、OGG。
二、单条音频时长上限 30 分钟，超过抛 ERR-MOD-006。
三、原始音频以引用路径存储（配置的媒体目录），不内嵌进 SQLite 主库以避免超大数据膨胀。

### 1.15.8 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 请求 | 工具 memory_create_audio；参数 content 等于 周会关于接口改造的讨论；audio_data 等于 base64AudioString；tags 等于 [会议, 接口] |
| 成功响应 | success 等于 真；data 等于 memory_id 为 au9c...、type 为 audio、transcript 为 我们需要在月底前完成接口改造...、transcribed 为 真、audio_duration_ms 为 184000、audio_path 为 /media/rec/au9c.wav、state 为 HOT |
| Whisper 降级响应 | success 等于 真；data 等于 transcribed 为 假、transcript 为空、仅 content 可检索 |

---

## 1.16 memory_search_cross_modal — 跨模态混合检索（新增工具）

### 1.16.1 功能定位
执行跨模态混合检索。将文本查询路由至文本编码、CLIP、FTS5 三条平行召回通道，融合排序后返回各模态命中的记忆。支持指定目标模态（text/image/audio/all），支持文搜图、图搜图、文搜音等组合。

### 1.16.2 入参规格
| 参数 | 类型 | 必填 | 约束 | 说明 |
|------|------|:----:|------|------|
| query_text | TEXT | ✗ | 与 image_query 至少其一非空 | 文本查询 |
| modalities | ARRAY | ✗ | 默认 ["all"]；text/image/audio/all 之一或多个 | 目标模态过滤 |
| top_k | INT | ✗ | 默认 5；1 ~ 100 | 返回数量 |
| image_query | TEXT | ✗ | base64 图像（图搜图时提供） | 图像查询 |
| confidence_min | FLOAT | ✗ | 默认 0；0.0~1.0 | 最低置信度过滤 |
| tag | TEXT | ✗ | 单个标签 | 标签过滤 |
| entity_id | UUID | ✗ | 合法实体 | 实体过滤 |

### 1.16.3 跨模态组合矩阵
| 查询形态 | query_text | image_query | 目标模态示例 |
|----------|:----------:|:-----------:|--------------|
| 文搜图 | ✓ | — | ["image"] |
| 文搜音 | ✓ | — | ["audio"] |
| 文搜文本 | ✓ | — | ["text"] |
| 文搜全模态 | ✓ | — | ["all"] |
| 图搜图 | — | ✓ | ["image"] |
| 图文混合检索 | ✓ | ✓ | ["image", "text"] |

### 1.16.4 模态路由器语义
一、模态路由器根据 modalities 与查询形态决定启用哪些召回通道。
二、query_text 存在时：文本通道（all-MiniLM）、CLIP 文本-图像联合通道、FTS5 关键词通道并行执行。
三、image_query 存在时：CLIP 图像编码后进入 CLIP 图像通道。
四、"all" 表示全部模态，路由到全部通道。

### 1.16.5 并行召回与融合排序
| 通道 | 召回内容 | 得分维度 |
|------|----------|----------|
| 文本通道 | 文本型记忆的 384 维语义相似 | 余弦相似度 |
| CLIP 通道 | 图像记忆的 512 维跨模态相似 | 图文联合相似度 |
| 音频通道 | 音频记忆的转录文本语义相似 | 余弦相似度 |
| FTS5 通道 | 全文关键词命中 | BM25 得分 |

一、各路分别召回 top_k 候选后取并集。
二、采用 RRF 融合 + 热度加权 + 置信度加权 + 模态权重，生成最终排序。
三、每条结果标注其命中来源通道与模态类型。

### 1.16.6 出参规格
| 参数 | 类型 | 说明 |
|------|------|------|
| results | ARRAY | 命中记忆列表 |
| — memory_id | UUID | 记忆 ID |
| — type | TEXT | 记忆类型 text/image/audio |
| — score | FLOAT | 融合得分 0~1 |
| — snippet | TEXT | 摘要（图像走描述、音频走转录、文本走正文截断） |
| — modality_hit | TEXT | 命中通道 |
| total_hits | INT | 过滤前总命中 |
| multimap | OBJECT | 各模态召回分布统计 |

### 1.16.7 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-VAL-028 | query_text 与 image_query 均为空 |
| ERR-VAL-029 | modalities 含非法枚举值 |
| ERR-VAL-002 | top_k 超范围 |
| ERR-MOD-001 | CLIP 模型未加载（需 CLIP 通道） |
| ERR-MOD-007 | 跨模态索引未初始化 |
| ERR-VEC-001 | 文本查询向量化失败 |
| ERR-MOD-009 | 图搜图时 image_query 解码失败 |

### 1.16.8 示例请求与响应（伪代码）
| 阶段 | 内容 |
|------|------|
| 文搜图请求 | 工具 memory_search_cross_modal；参数 query_text 等于 登录失败的报错截图；modalities 等于 [image]；top_k 等于 3 |
| 成功响应 | success 等于 真；data 等于 results 为 数组含1条图像命中、total_hits 为 1、multimap 为 [image 1] |
| 命中条目 | memory_id 为 im3a...、type 为 image、score 为 0.71、snippet 为 登录失败报错截图、modality_hit 为 clip |
| 文搜全模态请求 | 工具 memory_search_cross_modal；参数 query_text 等于 接口改造；modalities 等于 [all]；top_k 等于 5 |
| 混合响应 | results 含 text 2 条 + audio 1 条、multimap 为 [text 2, audio 1] |
| 失败响应 | success 等于 假；error 等于 类型 ERR-MOD-007、message 为 跨模态索引未初始化请先执行初始化、recoverable 为 真、retryable 为 真 |

---

# 第二章 MCP Resources 规格

## 2.1 资源总览 (6 个)

evleven 暴露 6 个 MCP 资源：继承自 Ten 的 4 个核心资源 + evleven 新增的 2 个多模态资源。

### 资源清单
| 编号 | 资源 URI | 归属 | MIME | 用途 |
|:----:|----------|:----:|------|------|
| 1 | memory://{uuid} | 继承 | text/plain | 单记忆文本内容 + 订阅 |
| 2 | entity://{name} | 继承 | application/json | 实体信息 + 订阅 |
| 3 | queue://status | 继承 | application/json | 审查队列状态 + 订阅 |
| 4 | stats://summary | 继承 | application/json | 统计摘要 + 订阅 |
| 5 | memory://image/{uuid} | 新增 | image/png, image/jpeg | 图像记忆原始图 + CLIP 向量 + OCR |
| 6 | memory://audio/{uuid} | 新增 | audio/wav, audio/mp3 | 音频记忆原始音 + 转录文本 + 路径 |

### 资源访问模型
一、所有资源通过 MCP resources/read 方法按 URI 读取。
二、每个资源可订阅变化（resources/subscribe），在内容变更时收到通知。
三、多模态资源按需加载，不默认膨胀上下文。

---

## 2.2 memory://{uuid} — 单记忆资源

### 2.2.1 用途
读取单条文本记忆的完整内容与元数据。

### 2.2.2 URI 语义
| 属性 | 值 |
|------|------|
| URI 模板 | memory://{uuid} |
| uuid | 目标记忆的 UUID |
| MIME | text/plain |
| 读方法 | resources/read |
| 订阅 | 支持；记忆内容更新时通知 |
| 访问副作用 | 触发热度 +1 与衰减重置（与 memory_read 一致） |

### 2.2.3 返回内容
| 字段 | 类型 | 说明 |
|------|------|------|
| uri | TEXT | 请求 URI |
| mimeType | TEXT | text/plain |
| text | TEXT | 记忆正文 |
| metadata | OBJECT | memory_id、type、state、importance、tags |

### 2.2.4 订阅变更语义
一、订阅触发条件：该记忆 content、importance、state 发生变化。
二、通知负载含更新后的 latest 状态。
三、已软删除的记忆由资源读取返回错误，订阅被自动取消。

### 2.2.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-NF-001 | UUID 不存在 |
| ERR-VAL-004 | UUID 格式非法 |
| ERR-DB-015 | 资源读取查询失败 |
| ERR-AUTH-004 | 资源访问未授权 |

---

## 2.3 entity://{name} — 实体资源

### 2.3.1 用途
读取指定实体的信息，包括属性、关系图、关联记忆摘要。

### 2.3.2 URI 语义
| 属性 | 值 |
|------|------|
| URI 模板 | entity://{name} |
| name | 实体名称（URL 编码） |
| MIME | application/json |
| 订阅 | 支持；实体信息或关系变化时通知 |

### 2.3.3 返回内容
| 字段 | 类型 | 说明 |
|------|------|------|
| entity_id | UUID | 实体 ID |
| name | TEXT | 实体名 |
| type | TEXT | 实体类型 |
| description | TEXT | 实体描述 |
| relationships | ARRAY | 出度/入度关系列表 |
| memory_count | INT | 关联记忆数量 |
| depth | INT | 层级深度 |

### 2.3.4 订阅变更语义
一、订阅触发条件：新关系链接、属性更新、关联记忆增减。
二、关系图为双向对称展开。

### 2.3.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-NF-003 | 实体不存在 |
| ERR-VAL-021 | name 为空或超长 |
| ERR-DB-016 | 实体读取失败 |

---

## 2.4 queue://status — 队列状态资源

### 2.4.1 用途
读取后台审查队列的实时状态，包括待处理数、优先级分布、预计处理时间。

### 2.4.2 URI 语义
| 属性 | 值 |
|------|------|
| URI 模板 | queue://status |
| MIME | application/json |
| 订阅 | 支持；队列水位变化时通知 |

### 2.4.3 返回内容
| 字段 | 类型 | 说明 |
|------|------|------|
| pending_count | INT | 待处理条数 |
| by_priority | OBJECT | 各优先级条数分布 |
| oldest_ts | TEXT | 最早入队时间 |
| next_due_ts | TEXT | 最早到期时间 |
| avg_interval_days | FLOAT | 平均复习间隔 |
| throughput_per_hour | FLOAT | 近一小时处理速率 |
| queue_depth_status | TEXT | empty/normal/full/overflow |

### 2.4.4 订阅变更语义
一、订阅触发条件：pending_count 跨过 10 的整数倍边界，或队列从 empty 变为非空。
二、通知负载含最新队列水位。

### 2.4.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-DB-017 | 队列统计读取失败 |

---

## 2.5 stats://summary — 统计摘要资源

### 2.5.1 用途
读取全局统计摘要（复用 memory_stats 的数据，缓存 60 秒）。

### 2.5.2 URI 语义
| 属性 | 值 |
|------|------|
| URI 模板 | stats://summary |
| MIME | application/json |
| 订阅 | 支持；缓存过期或被强制刷新时通知 |

### 2.5.3 返回内容
| 字段 | 类型 | 说明 |
|------|------|------|
| totals | OBJECT | 各类型数量 |
| state_distribution | OBJECT | FLC 状态分布 |
| storage_bytes | INT | 存储占用 |
| vector_index_status | TEXT | 索引健康状态 |
| model_status | OBJECT | 模型可用性 |
| report_time | TEXT | 统计时间 |
| cached | BOOL | 是否缓存 |

### 2.5.4 订阅变更语义
一、订阅触发条件：缓存被强制刷新（memory_stats 带 refresh）或统计数据跨数量级变化。
二、普通 60 秒缓存命中不触发通知，避免通知风暴。

### 2.5.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-DB-012 | 统计聚合失败 |

---

## 2.6 memory://image/{uuid} — 图像记忆资源（新增）

### 2.6.1 用途
读取图像记忆的原始图像二进制，并附带该记忆的 CLIP 512 维向量与 OCR 文本元数据。Agent 拿到 memory_id 后可通过此资源取回原始图交付视觉模型分析。

### 2.6.2 URI 语义
| 属性 | 值 |
|------|------|
| URI 模板 | memory://image/{uuid} |
| uuid | 图像记忆 UUID |
| MIME | image/png 或 image/jpeg（按原始格式） |
| 订阅 | 支持；图像向量或 OCR 文本更新时通知 |

### 2.6.3 返回内容
| 字段 | 类型 | 说明 |
|------|------|------|
| blob | BINARY | 原始图像二进制 |
| mimeType | TEXT | 图像 MIME |
| metadata | OBJECT | 含 CLIP 向量引用、OCR 文本、尺寸、格式 |

### 2.6.4 元数据明细
| 字段 | 类型 | 说明 |
|------|------|------|
| clip_vector_ref | TEXT | CLIP 512 维向量存储引用 |
| ocr_text | TEXT | OCR 抽取文本 |
| width_px / height_px | INT | 图像尺寸 |
| format | TEXT | 图像格式 |
| embedding_dim | INT | 固定 512 |

### 2.6.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-NF-002 | 图像记忆不存在 |
| ERR-MOD-002 | 存储格式损坏 |
| ERR-DB-018 | 图像块读取失败 |
| ERR-AUTH-005 | 媒体资源未授权 |

---

## 2.7 memory://audio/{uuid} — 音频记忆资源（新增）

### 2.7.1 用途
读取音频记忆的原始音频（或引用路径）与转录文本。Agent 通过此资源取回原始录音交付音频播放或二次处理。

### 2.7.2 URI 语义
| 属性 | 值 |
|------|------|
| URI 模板 | memory://audio/{uuid} |
| uuid | 音频记忆 UUID |
| MIME | audio/wav 或 audio/mp3 |
| 订阅 | 支持；转录文本更新（重转录）时通知 |

### 2.7.3 返回内容
| 字段 | 类型 | 说明 |
|------|------|------|
| blob | BINARY | 原始音频二进制（或引用路径） |
| mimeType | TEXT | 音频 MIME |
| metadata | OBJECT | 含转录文本、时长、路径 |

### 2.7.4 元数据明细
| 字段 | 类型 | 说明 |
|------|------|------|
| transcript | TEXT | 转录文本 |
| transcribed | BOOL | 是否已转录 |
| audio_duration_ms | INT | 时长 |
| audio_path | TEXT | 原始音频引用路径 |
| language | TEXT | 转录语言 |

### 2.7.5 错误码
| 错误码 | 触发条件 |
|:------:|----------|
| ERR-NF-002 | 音频记忆不存在 |
| ERR-MOD-005 | 存储音频格式损坏 |
| ERR-DB-019 | 音频块读取失败 |

---

# 第三章 错误码目录

## 3.1 总览与约定

### 3.1.1 错误码分类结构
| 类别前缀 | 类别名称 | 错误码数量 | 适用范围 |
|:--------:|----------|:----------:|----------|
| ERR-VAL | 验证错误 | 12 | 参数、格式、范围校验 |
| ERR-DB | 数据库错误 | 14 | 事务、查询、锁、存储 |
| ERR-VEC | 向量错误 | 7 | 嵌入、索引、维度 |
| ERR-LLM | 大模型错误 | 6 | LLM 调用、超时、降级 |
| ERR-NF | 未找到错误 | 5 | 实体/记忆/资源不存在 |
| ERR-AUTH | 认证错误 | 4 | 权限、授权、令牌 |
| ERR-FGT | 遗忘错误 | 5 | FLC 状态机、冻结、遗忘调度 |
| ERR-MOD | 模态错误 | 16 | CLIP、Whisper、跨模态、AST |
| 合计 | | 69 | 全量目录 |

### 3.1.2 错误对象统一结构
| 字段 | 类型 | 说明 |
|------|------|------|
| code | TEXT | 错误码，格式 ERR-XXX-### |
| message | TEXT | 人类可读的错误描述（中文） |
| recoverable | BOOL | 是否可在应用层恢复 |
| retryable | BOOL | 是否可安全重试（幂等） |
| hint | TEXT | 可选的恢复建议 |
| http_analog | INT | 对应的 HTTP 状态码类比 |

### 3.1.3 HTTP 类比映射规则
一、ERR-VAL 类比 HTTP 400 Bad Request（客户端参数错误）。
二、ERR-AUTH 类比 HTTP 401/403（未认证/未授权）。
三、ERR-NF 类比 HTTP 404 Not Found。
四、ERR-DB / ERR-VEC / ERR-LLM / ERR-MOD / ERR-FGT 类比 HTTP 500 或 503（服务端状态）。

### 3.1.4 重试约定
一、retryable 为真的错误可按指数退避重试（1s/2s/4s，最多 3 次）。
二、retryable 为假的错误不得盲目重试，应修正输入或恢复环境。

---

## 3.2 ERR-VAL 验证错误

| 错误码 | 消息 | 触发条件 | HTTP 类比 | 恢复建议 |
|:------:|------|----------|:---------:|----------|
| ERR-VAL-001 | content不能为空或超过长度上限 | content 为空、纯空白或超长 | 400 | 审查 content 长度与内容 |
| ERR-VAL-002 | tags参数超限 | tags 数量超过 32 或单项超 64 字符 | 400 | 精简标签集 |
| ERR-VAL-003 | source参数超长 | source 超过 256 字符 | 400 | 缩短 source |
| ERR-VAL-004 | UUID格式非法 | memory_id/entity_id 非合法 UUID | 400 | 校验 ID 格式 |
| ERR-VAL-005 | 无字段可更新 | memory_update 未传任何可更新字段 | 400 | 至少传入一个更新字段 |
| ERR-VAL-006 | 过滤参数冲突 | 检索过滤条件自相矛盾 | 400 | 检查过滤组合 |
| ERR-VAL-007 | confidence超出0.0~1.0范围 | confidence 越界或非有限数 | 400 | 修正置信度取值 |
| ERR-VAL-008 | 硬删除需显式确认 | memory_delete 硬删未确认 | 400 | 传入 confirm 等于 true |
| ERR-VAL-009 | memory_ids为空或超过50条 | 批量入队空/超上限 | 400 | 调整批量范围至 1~50 |
| ERR-VAL-010 | priority超范围 | priority 超出 0~10 | 400 | 修正优先级取值 |
| ERR-VAL-011 | action非法 | queue_process 动作非 review/skip/defer | 400 | 使用合法动作枚举 |
| ERR-VAL-012 | rating缺失或超范围 | review 未传 rating 或超 0~5 | 400 | 提供 0~5 评分 |
| ERR-VAL-013 | defer_days超范围 | defer 天数超出 1~365 | 400 | 修正推迟天数 |
| ERR-VAL-014 | format非法 | 导出格式非 jsonl/sqlite | 400 | 使用合法格式 |
| ERR-VAL-015 | output_path非法或不可写 | 导出路径不存在/无权限 | 400 | 检查路径可写性 |
| ERR-VAL-016 | 过滤器无匹配记录 | 导出/导入过滤后为空 | 400 | 放宽过滤条件 |
| ERR-VAL-017 | input_path不存在或不可读 | 导入源文件不可读 | 400 | 检查导入路径 |
| ERR-VAL-018 | format自动检测失败 | 导入格式无法识别 | 400 | 显式指定 format |
| ERR-VAL-019 | conflict参数非法 | 冲突策略非 skip/overwrite/merge | 400 | 使用合法策略 |
| ERR-VAL-020 | 实体层级深度超过10 | parent 链深度超上限 | 400 | 收敛层级 |
| ERR-VAL-021 | name为空或超长 | 实体名违反对齐规则 | 400 | 修正实体名 |
| ERR-VAL-022 | type非法枚举 | 实体类型不在枚举内 | 400 | 使用合法类型 |
| ERR-VAL-023 | 循环parent引用 | 实体父链形成环 | 400 | 修正父子关系 |
| ERR-VAL-024 | 自链接禁止 | entity_link 两端同一实体 | 400 | 交换为不同端点 |
| ERR-VAL-025 | relation_type为空或超长 | 关系类型违反约束 | 400 | 提供合法关系名 |
| ERR-VAL-026 | 重复链接 | 同对实体同关系已存在 | 400 | 删除旧链接或改关系 |
| ERR-VAL-027 | base64解码失败 | 图像/音频数据非法 base64 | 400 | 校验编码正确性 |
| ERR-VAL-028 | query与image_query均为空 | 跨模态检索无查询 | 400 | 至少提供一个查询 |
| ERR-VAL-029 | modalities含非法枚举 | 目标模态枚举非法 | 400 | 使用合法模态值 |

### 3.2.1 验证错误处理原则
一、验证错误在参数解析阶段即刻抛出，不进入任何资源处理流程。
二、验证信息应包含具体参数名与期望边界，便于客户端定位。
三、验证错误不重试。

---

## 3.3 ERR-DB 数据库错误

| 错误码 | 消息 | 触发条件 | HTTP 类比 | 恢复建议 |
|:------:|------|----------|:---------:|----------|
| ERR-DB-001 | 写入事务失败 | 数据插入事务回滚 | 500 | 检查磁盘/约束，重试 |
| ERR-DB-002 | 读取查询失败 | 读取语句执行错误 | 500 | 检查 SQL 与 schema |
| ERR-DB-003 | 更新事务冲突 | 并发更新锁冲突 | 409 | 稍后重试或显式冲突处理 |
| ERR-DB-004 | 删除事务失败 | 删除操作回滚 | 500 | 检查外键约束 |
| ERR-DB-005 | 检索查询超时 | 混合检索超过阈值 | 503 | 缩小范围重试 |
| ERR-DB-006 | 入队事务失败 | 队列入队回滚 | 500 | 校验记忆状态后重试 |
| ERR-DB-007 | SM-2参数更新失败 | 复习参数写库失败 | 500 | 重试该处理项 |
| ERR-DB-008 | 导出读取失败 | 导出游标读取异常 | 500 | 重试导出 |
| ERR-DB-009 | 导入事务失败 | 批量导入回滚 | 500 | 检查导入文件一致 |
| ERR-DB-010 | 实体创建失败 | 实体插入错误 | 500 | 检查唯一约束冲突 |
| ERR-DB-011 | 链接插入失败 | 关系写库失败 | 500 | 重试链接 |
| ERR-DB-012 | 统计聚合失败 | 统计查询出错 | 500 | 刷新重试 |
| ERR-DB-013 | 双索引写入失败 | 视觉记忆文本+向量跨表写失败 | 500 | 检查索引一致性 |
| ERR-DB-014 | 音频记录写入失败 | 音频元数据写库失败 | 500 | 检查媒体目录 |
| ERR-DB-015 | 资源读取查询失败 | memory 资源读取失败 | 500 | 重试读取 |
| ERR-DB-016 | 实体读取失败 | entity 资源读取失败 | 500 | 重试读取 |
| ERR-DB-017 | 队列状态读取失败 | queue 资源读取失败 | 500 | 重试读取 |
| ERR-DB-018 | 图像块读取失败 | image 资源读取失败 | 500 | 检查图像存储块 |
| ERR-DB-019 | 音频块读取失败 | audio 资源读取失败 | 500 | 检查音频存储块 |

### 3.3.1 数据库错误处理原则
一、WAL 模式下写事务失败多由唯一约束或磁盘满导致。
二、并发冲突（ERR-DB-003）采用宽松重试策略。
三、所有 DB 错误含内部追查 id（trace_id）便于日志追踪。

---

## 3.4 ERR-VEC 向量错误

| 错误码 | 消息 | 触发条件 | HTTP 类比 | 恢复建议 |
|:------:|------|----------|:---------:|----------|
| ERR-VEC-001 | 文本向量嵌入失败 | all-MiniLM 编码失败 | 500 | 检查模型加载状态 |
| ERR-VEC-002 | 向量维度不匹配 | 查询向量维度与实际索引不符 | 500 | 重建索引一致化 |
| ERR-VEC-003 | CLIP向量维度不匹配 | 图像向量维度非 512 | 500 | 校验 CLIP 版本 |
| ERR-VEC-004 | 向量索引未初始化 | sqlite-vec 表不存在/未构建 | 503 | 运行索引初始化 |
| ERR-VEC-005 | 索引需重建 | 导入后向量索引过期 | 503 | 触发索引重建 |
| ERR-VEC-006 | 向量距离计算失败 | 相似度计算异常 | 500 | 校验向量非空 |
| ERR-VEC-007 | 嵌入模型未加载 | all-MiniLM 模型缺失 | 503 | 安装/加载文本模型 |

### 3.4.1 向量错误处理原则
一、ERR-VEC-002/003 维度不匹配通常源于模型升级，需重建索引。
二、ERR-VEC-004 为可恢复错误，初始化后重试即可。
三、所有向量错误 retryable 为真（除维度不匹配外）。

---

## 3.5 ERR-LLM 大模型错误

| 错误码 | 消息 | 触发条件 | HTTP 类比 | 恢复建议 |
|:------:|------|----------|:---------:|----------|
| ERR-LLM-001 | LLM调用超时 | DeepSeek 调用超过阈值 | 503 | 超时后降级重试 |
| ERR-LLM-002 | LLM降级触发 | 主模型失败转 fallback | 200/警告 | 检查主模型健康 |
| ERR-LLM-003 | 模型可用性探测失败 | 健康检查失败 | 503 | 换备用模型 |
| ERR-LLM-004 | 响应解析失败 | LLM 输出非预期结构 | 502 | 重试或降级 |
| ERR-LLM-005 | Token配额耗尽 | API 配额/额度不足 | 429 | 检查配额或换模型 |
| ERR-LLM-006 | LLM内容被拒 | 安全策略拒绝生成 | 400 | 调整输入措辞 |

### 3.5.1 LLM 错误处理原则
一、LLM 为可选增强层，核心记忆功能不依赖其可用性。
二、ERR-LLM-002 表示自动降级到 DashScope qwen-max。
三、LLM 失败不污染已落库的记忆数据。

---

## 3.6 ERR-NF 未找到错误

| 错误码 | 消息 | 触发条件 | HTTP 类比 | 恢复建议 |
|:------:|------|----------|:---------:|----------|
| ERR-NF-001 | 记忆不存在或已删除 | memory_id 无效/软删 | 404 | 校验 ID 或恢复 |
| ERR-NF-002 | 多模态记忆不存在 | image/audio 记忆缺失 | 404 | 校验 UUID |
| ERR-NF-003 | 实体不存在 | entity_id/name 无效 | 404 | 先创建实体 |
| ERR-NF-004 | 资源URI未注册 | 未知资源协议/路径 | 404 | 使用合法 URI |
| ERR-NF-005 | 关系不存在 | 指定链接不存在 | 404 | 校验链接 ID |

### 3.6.1 未找到错误处理原则
一、ERR-NF 类错误均不可重试，需修正引用后再发。
二、软删除的记忆统一映射为 ERR-NF-001，不暴露内部状态。

---

## 3.7 ERR-AUTH 认证错误

| 错误码 | 消息 | 触发条件 | HTTP 类比 | 恢复建议 |
|:------:|------|----------|:---------:|----------|
| ERR-AUTH-001 | 无破坏性操作权限 | 硬删除/清理未授权 | 403 | 申请高级权限 |
| ERR-AUTH-002 | 无导出权限 | 数据导出未授权 | 403 | 申请导出权限 |
| ERR-AUTH-003 | 无导入权限 | 数据导入未授权 | 403 | 申请导入权限 |
| ERR-AUTH-004 | 资源访问未授权 | 读取受限资源被拒 | 403 | 申请资源权限 |
| ERR-AUTH-005 | 媒体资源未授权 | 图像/音频资源读取被拒 | 403 | 申请媒体访问 |

### 3.7.1 认证错误处理原则
一、认证错误由 MCP 会话令牌协商决定。
二、所有破坏性工具（delete 硬删、import、export）默认需显式授权。
三、认证错误不得通过重试绕过，需提升权限。

---

## 3.8 ERR-FGT 遗忘错误

| 错误码 | 消息 | 触发条件 | HTTP 类比 | 恢复建议 |
|:------:|------|----------|:---------:|----------|
| ERR-FGT-001 | 记忆已过期不可操作 | FLC 状态 EXPIRED | 409 | 先唤醒/恢复记忆 |
| ERR-FGT-002 | 记忆状态不允许入队 | 遗忘记忆不可入队 | 409 | 调整 FLC 状态 |
| ERR-FGT-003 | 记忆处于冻结期 | FROZEN 状态读取被拒 | 409 | 等待解冻 |
| ERR-FGT-004 | 冻结态不可处理 | 冻结记忆不可复习 | 409 | 解冻后重试 |
| ERR-FGT-005 | 遗忘参数异常 | TTL/调度参数非法 | 500 | 检查遗忘策略配置 |
| ERR-FGT-006 | 遗忘调度冲突 | L1-L5 扫描冲突 | 500 | 检查调度器 |

### 3.8.1 遗忘错误处理原则
一、遗忘错误针对 FLC 五级状态机（HOT/WARM/COLD/EXPIRED/MERGED）。
二、对 EXPIRED 记忆的操作需先经唤醒流程恢复。
三、遗忘错误多数 retryable 为假，需先调整记忆状态。

---

# 第四章 模态错误码详解（新增 ERR-MOD）

## 4.1 概览

ERR-MOD 是 evleven 新增的错误码类别，覆盖多模态处理的全部故障点：CLIP 图像编码、Whisper 音频转录、跨模态索引、OCR/AST 文本抽取。共 16 个错误码。

### 模态错误码清单
| 错误码 | 名称 | 触发工具 |
|:------:|------|----------|
| ERR-MOD-001 | CLIP模型未加载 | memory_create_image, memory_search_cross_modal |
| ERR-MOD-002 | 图像格式不支持 | memory_create_image |
| ERR-MOD-003 | 图像过大 | memory_create_image |
| ERR-MOD-004 | Whisper模型未加载 | memory_create_audio |
| ERR-MOD-005 | 音频格式不支持 | memory_create_audio |
| ERR-MOD-006 | 音频时长超限 | memory_create_audio |
| ERR-MOD-007 | 跨模态索引未初始化 | memory_create_image, memory_search_cross_modal |
| ERR-MOD-008 | AST解析失败 | 代码解析管线 |
| ERR-MOD-009 | 图像查询解码失败 | memory_search_cross_modal (图搜图) |
| ERR-MOD-010 | OCR引擎不可用 | memory_create_image |
| ERR-MOD-011 | 模态目标为空 | memory_create_image/audio (无有效模态内容) |
| ERR-MOD-012 | CLIP维度异常 | 跨模态检索 |
| ERR-MOD-013 | 转录结果为空 | memory_create_audio |
| ERR-MOD-014 | 媒体目录不可写 | memory_create_image/audio |
| ERR-MOD-015 | 跨模态特征不匹配 | 图搜图召回为空 |
| ERR-MOD-016 | 多模态资源未注册 | memory://image/{uuid} 等 |

---

## 4.2 模态错误码逐项详解

### ERR-MOD-001 — CLIP 模型未加载
| 属性 | 值 |
|------|------|
| 消息 | CLIP模型未加载，无法执行图像向量化 |
| HTTP 类比 | 503 |
| recoverable | 真 |
| retryable | 真（模型加载后） |
| 触发条件 | CLIP ViT-B/32 权重缺失或初始化失败；仅基础模式运行时未安装 CLIP |
| 恢复建议 | 安装 CLIP 依赖并触发模型预热；或降级为 OCR 文本索引 |
| 降级路径 | 仅存 OCR 文本 + content 文本向量，clip_available 返回假 |

### ERR-MOD-002 — 图像格式不支持
| 属性 | 值 |
|------|------|
| 消息 | 图像格式不支持，仅支持 JPEG/PNG/WebP |
| HTTP 类比 | 400 |
| recoverable | 假 |
| retryable | 假 |
| 触发条件 | image_data 解码后格式非 JPEG/PNG/WebP（如 GIF、BMP、HEIC） |
| 恢复建议 | 客户端转码为合法格式后重传 |
| 关联 | 同时附 ERR-VAL-027 若 base64 本身损坏 |

### ERR-MOD-003 — 图像过大
| 属性 | 值 |
|------|------|
| 消息 | 图像尺寸或体积超过上限 |
| HTTP 类比 | 400 |
| recoverable | 真 |
| retryable | 真（压缩后） |
| 触发条件 | 图像边长超过 4096 像素或字节数超过 20MB |
| 恢复建议 | 压缩/缩放图像后重传；调整服务端阈值配置 |

### ERR-MOD-004 — Whisper 模型未加载
| 属性 | 值 |
|------|------|
| 消息 | Whisper模型未加载，无法执行转录 |
| HTTP 类比 | 503 |
| recoverable | 真 |
| retryable | 真（模型加载后） |
| 触发条件 | Whisper tiny 权重缺失或设备不可用 |
| 恢复建议 | 加载 Whisper 模型；或降级仅存 content 摘要 |
| 降级路径 | transcribed 返回假，transcript 为空，仅 content 可检索 |

### ERR-MOD-005 — 音频格式不支持
| 属性 | 值 |
|------|------|
| 消息 | 音频格式不支持，仅支持 WAV/MP3/FLAC/OGG |
| HTTP 类比 | 400 |
| recoverable | 假 |
| retryable | 假 |
| 触发条件 | audio_data 解码后格式非支持集 |
| 恢复建议 | 转码后再上传 |

### ERR-MOD-006 — 音频时长超限
| 属性 | 值 |
|------|------|
| 消息 | 音频时长超过30分钟上限 |
| HTTP 类比 | 400 |
| recoverable | 真 |
| retryable | 真（分段后） |
| 触发条件 | audio_duration_ms 超过 1800000 |
| 恢复建议 | 分段转录后分别入库；或调高服务端上限 |

### ERR-MOD-007 — 跨模态索引未初始化
| 属性 | 值 |
|------|------|
| 消息 | 跨模态索引未初始化，请先执行初始化 |
| HTTP 类比 | 503 |
| recoverable | 真 |
| retryable | 真（初始化后） |
| 触发条件 | CLIP 向量表未创建或未构建 |
| 恢复建议 | 运行跨模态索引初始化；多模态工具会拦截提示 |

### ERR-MOD-008 — AST解析失败
| 属性 | 值 |
|------|------|
| 消息 | 代码AST解析失败 |
| HTTP 类比 | 400 |
| recoverable | 假 |
| retryable | 假 |
| 触发条件 | tree-sitter 无法解析给定代码（语法错误或不支持语言） |
| 恢复建议 | 修正代码语法；确认语言有对应 tree-sitter grammar |

### ERR-MOD-009 — 图像查询解码失败
| 属性 | 值 |
|------|------|
| 消息 | 图搜图的查询图像解码失败 |
| HTTP 类比 | 400 |
| recoverable | 假 |
| retryable | 假 |
| 触发条件 | image_query base64 损坏或格式非法 |
| 恢复建议 | 校验查询图像数据 |

### ERR-MOD-010 — OCR引擎不可用
| 属性 | 值 |
|------|------|
| 消息 | OCR引擎不可用，无法抽取图像文本 |
| HTTP 类比 | 503 |
| recoverable | 真 |
| retryable | 真（引擎加载后） |
| 触发条件 | OCR 运行时缺失或初始化失败 |
| 恢复建议 | 加载 OCR 引擎；降级跳过 OCR 仅存文本向量 |

### ERR-MOD-011 — 模态目标为空
| 属性 | 值 |
|------|------|
| 消息 | 无有效的模态内容可处理 |
| HTTP 类比 | 400 |
| recoverable | 假 |
| retryable | 假 |
| 触发条件 | 图像/音频解码后无有效内容（空图/静音） |
| 恢复建议 | 检查源数据完整性 |

### ERR-MOD-012 — CLIP维度异常
| 属性 | 值 |
|------|------|
| 消息 | CLIP嵌入维度异常，期待512维 |
| HTTP 类比 | 500 |
| recoverable | 真 |
| retryable | 真（重建索引后） |
| 触发条件 | 生成的图像向量长度非 512（模型版本不一致） |
| 恢复建议 | 统一 CLIP 模型版本并重建跨模态索引 |

### ERR-MOD-013 — 转录结果为空
| 属性 | 值 |
|------|------|
| 消息 | Whisper转录返回空结果 |
| HTTP 类比 | 500 |
| recoverable | 真 |
| retryable | 假 |
| 触发条件 | 音频无可识别语音或过短 |
| 恢复建议 | 确认音频含语音内容；可用 content 摘要兜底 |

### ERR-MOD-014 — 媒体目录不可写
| 属性 | 值 |
|------|------|
| 消息 | 媒体存储目录不可写 |
| HTTP 类比 | 500 |
| recoverable | 真 |
| retryable | 假 |
| 触发条件 | 音频/图像引用存储路径无写入权限或空间不足 |
| 恢复建议 | 修正媒体目录权限与磁盘空间 |

### ERR-MOD-015 — 跨模态特征不匹配
| 属性 | 值 |
|------|------|
| 消息 | 图搜图无匹配的图像记忆 |
| HTTP 类比 | 200/空 |
| recoverable | 假 |
| retryable | 假 |
| 触发条件 | 查询图像与索引中图像语义相差过大，召回为空 |
| 恢复建议 | 放宽模态范围或使用文本描述辅助检索 |

### ERR-MOD-016 — 多模态资源未注册
| 属性 | 值 |
|------|------|
| 消息 | 请求的多模态资源URI未注册 |
| HTTP 类比 | 404 |
| recoverable | 假 |
| retryable | 假 |
| 触发条件 | memory://image/{uuid} 或 memory://audio/{uuid} 的 uuid 非图像/音频记忆 |
| 恢复建议 | 校验 memory_id 对应的实际记忆类型 |

---

## 4.3 模态降级链路总表

| 故障 | 主路径 | 一级降级 | 二级降级 |
|------|--------|----------|----------|
| ERR-MOD-001 CLIP 不可用 | CLIP 图像向量 | OCR 文本索引 | 仅 content 文本 |
| ERR-MOD-004 Whisper 不可用 | Whisper 转录 | content 摘要索引 | 无检索能力 |
| ERR-MOD-010 OCR 不可用 | OCR 文本 | 跳过 OCR | 仅 content 向量 |
| ERR-MOD-008 AST 失败 | 结构化 AST 嵌入 | 代码当纯文本 | 拒绝入库 |

### 4.3.1 降级一致性说明
一、降级不等同于失败：记忆仍可创建，仅检索能力减弱。
二、降级状态在出参中显式标注（clip_available、transcribed、ocr_ok）。
三、升级恢复（模型加载后）可触发后台重嵌入补全降级记忆。

---

## 4.4 错误码到 HTTP 状态码总映射

| HTTP 状态 | 覆盖错误码类别 | 语义 |
|:---------:|----------------|------|
| 400 | ERR-VAL, ERR-NF-004 | 客户端请求错误 |
| 401 | ERR-AUTH 认证前置 | 未认证 |
| 403 | ERR-AUTH 全部 | 已认证但无权限 |
| 404 | ERR-NF 全部, ERR-MOD-016 | 资源不存在 |
| 409 | ERR-FGT 全部, ERR-DB-003 | 状态冲突 |
| 429 | ERR-LLM-005 | 配额/限流 |
| 500 | ERR-DB, ERR-VEC, ERR-LLM-004, ERR-MOD-012/013/014 | 服务端内部错误 |
| 503 | ERR-VEC-004/007, ERR-LLM, ERR-MOD-001/004/007/010 | 服务不可用/依赖缺失 |

---

## 4.5 错误码稳定性保证

一、错误码一经发布即视为稳定 API，不随意变更语义。
二、新增错误码使用未占用编号，不重用历史编号。
三、错误码与消息分离：客户端应依赖 code 而非 message 做分支逻辑。
四、本文档为错误码唯一权威来源，实现与文档冲突时以本文档为准并提交修订。

---

## 4.6 测试建议（针对错误码）

| 测试类型 | 目标 | 方法 |
|----------|------|------|
| 参数边界 | 验证 ERR-VAL 触发 | 注入空/超长/越界参数 |
| 未找到 | 验证 ERR-NF 触发 | 使用随机 UUID |
| 权限 | 验证 ERR-AUTH 触发 | 撤销会话权限后调用破坏性工具 |
| 模态降级 | 验证降级路径 | 移除 CLIP/Whisper 权重后调用多模态工具 |
| 维度失配 | 验证 ERR-VEC-002/012 | 混用不同维度模型 |
| 并发 | 验证 ERR-DB-003 | 并发更新同一记忆 |
| 资源读取 | 验证 ERR-MOD-016 | 用文本记忆 UUID 请求图像资源 |

---

# 第五章 附加规格与约定

## 5.1 全量 15 工具速查表

| 工具 | 类别 | 主要入参 | 关键出参 | 主要错误码 |
|------|:----:|----------|----------|------------|
| memory_create | 创建 | content, entity_id, confidence, tags, source | memory_id, state, duplicate | ERR-VAL-001/002/007, ERR-NF-003 |
| memory_read | 读 | memory_id, include_vector, include_raw | content, state, importance, access_count | ERR-NF-001, ERR-VAL-004 |
| memory_update | 更新 | memory_id, content, confidence, tags | updated, re_embedded | ERR-NF-001, ERR-VAL-005 |
| memory_delete | 删除 | memory_id, hard_delete, confirm | deleted, mode, blob_freed_bytes | ERR-VAL-008, ERR-AUTH-001 |
| memory_search | 检索 | query, top_k, tag, entity_id, importance_min | results, total_hits | ERR-VEC-004, ERR-VAL-002 |
| memory_queue_add | 入队 | memory_ids, priority, reason | enqueued_count, queue_position | ERR-VAL-009/010 |
| memory_queue_process | 处理 | memory_ids, action, rating, defer_days | processed_count, next_due_ts | ERR-VAL-011/012/013 |
| memory_export | 导出 | format, filters, output_path | records, bytes_written | ERR-VAL-014/015, ERR-AUTH-002 |
| memory_import | 导入 | input_path, conflict, dry_run | imported_count, failed_count | ERR-VAL-017/019, ERR-AUTH-003 |
| entity_create | 实体 | name, type, parent_id, tags | entity_id, depth | ERR-VAL-020/021/022 |
| entity_link | 链接 | entity_id_a, entity_id_b, relation_type | link_id, created_reverse | ERR-VAL-024/025/026 |
| memory_stats | 统计 | include_model_status, refresh | totals, state_distribution | ERR-DB-012 |
| memory_create_image | 创建图像 | content, image_data, entity_id, confidence, tags | memory_id, ocr_text, clip_available | ERR-MOD-001/002/003 |
| memory_create_audio | 创建音频 | content, audio_data, entity_id, confidence, tags | memory_id, transcript, audio_duration_ms | ERR-MOD-004/005/006 |
| memory_search_cross_modal | 跨模态检索 | query_text, image_query, modalities, top_k | results, multimap | ERR-VAL-028, ERR-MOD-007 |

---

## 5.2 工具间依赖关系与调用顺序建议

### 5.2.1 实体先行原则
一、memory_create 与多模态创建工具（create_image/audio）引用 entity_id 时，需确保该实体已通过 entity_create 创建，否则触发 ERR-NF-003。
二、推荐流程：先 entity_create 建实体，再建记忆引用实体。

### 5.2.2 多模态前置条件
一、memory_create_image 依赖 CLIP 模型与跨模态索引就绪。
二、memory_create_audio 依赖 Whisper 模型就绪。
三、memory_search_cross_modal 依赖跨模态索引就绪。
四、未就绪时工具返回可恢复错误（ERR-MOD-001/004/007），初始化后重试。

### 5.2.3 审查队列闭环
一、建议闭环：memory_create → memory_queue_add（重要记忆入队）→ memory_queue_process（SM-2 复习）→ memory_update（强化）。
二、memory_stats 可在闭环各节点调用监控状态。

### 5.2.4 数据迁移闭环
一、推荐迁移顺序：memory_export → memory_import（dry_run）→ memory_import（正式）→ memory_stats 校验入库量。
二、dry_run 先行可显著降低生产导入风险。

---

## 5.3 与 Ten/MemoryForge 的 API 兼容性说明

### 5.3.1 继承工具语义等价
一、12 个继承工具在参数名、出参、核心语义上与 Ten 保持一致，现有 Ten 客户端可无缝迁移。
二、唯一差异：memory_search 底层新增了跨模态召回通道（可选启用，不影响纯文本行为）。

### 5.3.2 新增工具命名约定
一、多模态创建工具以 memory_create_ 前缀 + 模态名命名（image/audio）。
二、跨模态检索工具沿用 memory_search_ 前缀以保持检索族语义一致。
三、新增模态错误码 ERR-MOD 不与既有错误码冲突。

### 5.3.3 降级兼容
一、基础模式（不带多模态依赖）运行时，15 个工具中 12 个继承工具全部可用；3 个多模态工具可用但降级返回。
二、降级返回使用相同出参结构 + 降级标志，不改变客户端解析契约。

---

## 5.4 日志与可观测约定

### 5.4.1 结构化日志字段
| 字段 | 类型 | 说明 |
|------|------|------|
| ts | TEXT | 时间戳 |
| tool | TEXT | 工具名 |
| trace_id | TEXT | 链路追踪 ID |
| code | TEXT | 错误码（若有） |
| latency_ms | INT | 处理耗时 |
| modal | TEXT | 涉及模态 |
| success | BOOL | 是否成功 |

### 5.4.2 错误上报
一、所有错误携带 trace_id，便于跨层关联。
二、错误分三级：WARN（可恢复/降级）、ERROR（需处理）、FATAL（需人工介入）。
三、ERR-MOD 类错误集中上报模态健康监控。

---

## 5.5 性能特征与限制（API 相关）

| 指标 | 约束 | 说明 |
|------|------|------|
| 单次批量入队上限 | 50 条 | memory_queue_add |
| 单次 top_k 上限 | 100 | 检索类工具 |
| 单图体积上限 | 20MB | memory_create_image |
| 单图边长上限 | 4096px | memory_create_image |
| 单条音频时长上限 | 30 分钟 | memory_create_audio |
| 文本向量维度 | 384 | all-MiniLM-L6-v2 |
| 图像向量维度 | 512 | CLIP ViT-B/32 |
| 实体层级深度上限 | 10 | entity_create |
| 统计缓存时长 | 60 秒 | memory_stats / stats://summary |
| 检索超时阈值 | 5 秒 | memory_search 系列 |

---

# 第六章 附录

## 6.1 术语表（与正文相关补充）

| 术语 | 定义 |
|------|------|
| HOT | FLC 第一状态，高热度、高可检索性 |
| WARM | 热度降低但活跃，仍可检索 |
| COLD | 低热度，检索权重降低 |
| EXPIRED | 到期待遗忘，需唤醒才可操作 |
| MERGED | 已被合并入其他记忆，唯一保留主记忆 |
| L1-L5 | 记忆学习管线五层（采集/清洗/去重/融合/遗忘） |
| RRF | 倒数排名融合，综合多路检索结果 |
| SM-2 | SuperMemo-2 间隔重复算法 |

## 6.2 变更记录

| 版本 | 日期 | 变更内容 | 作者 |
|:----:|------|----------|:----:|
| v1.0 | 2026-07-31 | 初版：15 工具完整规格、6 资源、69 错误码 | Agent B2 |

## 6.3 关联文档

| 文档 | 关联点 |
|------|--------|
| TECH-ANCHOR.md | 技术栈锚定（CLIP/Whisper/sqlite-vec） |
| PRD-Core.md | 工具设计章节 (第6章) 与本 API 规格对照 |
| Appendix-A.md | 竞品深度/STRIDE/FMEA |
| Appendix-C.md | 基准测试与本 API 性能约束对齐 |
| Appendix-D.md | 数据模型/ERD 支撑本工具读写字段 |

---

## 6.4 最终一致性检查表（本文档自检）

| 一致性项 | 状态 |
|----------|:----:|
| 15 工具逐一覆盖 | 达成 |
| 12 继承 + 3 新增划分清晰 | 达成 |
| 每工具含入参/出参/错误码/示例 | 达成 |
| 6 个资源（4+2）完整 | 达成 |
| 错误码 ≥ 60（实际 69） | 达成 |
| ERR-MOD 新增 ≥ 15（实际 16） | 达成 |
| 全中文、零代码块 | 达成 |
| 目标体积 80KB+ | 达成 |
