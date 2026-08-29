# evleven — 测试规格说明书 (TST.md)

> 项目: evleven | 定位: MemoryForge MCP × 多模态记忆引擎
> 版本: v1.0 | 日期: 2026-07-31

---

## 本文档说明

本文档是 evleven 项目的测试规格总册，依据 v2.20 规则 D4 编写。统一定义 evleven 内存记忆引擎的测试策略、单元测试规格、集成测试规格、端到端测试规格、边界值表、测试数据构造方法与可追溯性映射。

### 测试金字塔

测试金字塔分为四层。底层是单元测试（≥90 个用例），覆盖每个模块的核心函数和分支逻辑，运行时间 < 5 分钟。第二层是集成测试（≥35 个用例），覆盖模块间交互、数据库操作和 LLM 管道，运行时间 < 15 分钟。第三层是端到端测试（≥18 个用例），覆盖完整的用户场景和客户端集成，运行时间 < 30 分钟。塔顶是性能与压力测试（≥8 个场景），验证大规模数据下的系统行为。

### 覆盖率目标

| 层级 | 目标覆盖率 | 说明 |
|------|:---:|------|
| db.py (MemoryForgeDB) | ≥95% 分支覆盖率 | 核心数据路径 |
| clip_retriever.py | ≥90% 分支覆盖率 | 图像检索关键路径 |
| whisper_transcriber.py | ≥90% 分支覆盖率 | 音频转录关键路径 |
| code_ast.py | ≥85% 分支覆盖率 | 降级路径多 |
| cross_modal.py | ≥90% 分支覆盖率 | 融合排序关键 |
| server.py (MCP Server) | ≥90% 分支覆盖率 | 15 Tools + 6 Resources |
| scheduler.py | ≥90% 分支覆盖率 | L1-L5 全部路径 |
| llm.py | ≥85% 分支覆盖率 | Fallback 链 |
| web.py | ≥80% 分支覆盖率 | Web 面板 |
| 整体 | ≥85% 分支覆盖率 | — |

---

## 模块 A: db.py — MemoryForgeDB 单元测试 (≥25 用例)

### TC-DB-001: 文本记忆创建 — 正常路径

前置条件：DB 已初始化，entity_id="agent_01" 已存在

输入参数表：
| 参数 | 值 | 说明 |
|------|-----|------|
| content | "用户偏好使用 pytest 进行测试" | 有效中文文本 |
| entity_id | "agent_01" | 已存在的实体 |
| confidence | 0.85 | 高置信度 |
| tags | ["testing", "python"] | 两个标签 |
| source | "user_input" | 来源标识 |

预期输出：status="stored"，返回有效 UUIDv7，type="semantic"，state="HOT"，confidence=0.85，created_at 和 updated_at 为当前时间（误差 ≤1 秒）

验证方法：① 检查返回的 memory_id 是否为 36 字符 UUID 格式；② SELECT WHERE id=memory_id 确认记录存在；③ 检查 state='HOT' 且 type='semantic'

### TC-DB-002: 文本记忆创建 — 重复去重

前置条件：DB 中已存在 content="用户偏好使用 pytest 进行测试"，entity_id="agent_01" 的记忆（confidence=0.5）

输入：相同 content 和 entity_id，confidence=0.9

预期输出：status="updated"，返回已存在记忆的 UUID，confidence 更新为 0.9（max of 0.5→0.9），updated_at 更新，times_recalled 不变（去重不算召回）

验证方法：① 确认返回的 UUID 与已有记忆一致；② SELECT confidence 确认已更新为 0.9；③ SELECT COUNT(*) 确认仅 1 条记录

### TC-DB-003: 文本记忆创建 — 置信度越界

输入：confidence=-0.1

预期输出：ERR-VAL-002，message 包含 "confidence must be between 0.0 and 1.0"

验证方法：① 返回类型为 error；② error_code="ERR-VAL-002"；③ DB 中无新记录

### TC-DB-004: 文本记忆创建 — content 为空

输入：content=""

预期输出：ERR-VAL-001，message 包含 "content must not be empty"

验证方法：同 TC-DB-003 模式

### TC-DB-005: 文本记忆创建 — content 超长

输入：content 为 2001 字符的字符串（超过 2000 限制）

预期输出：ERR-VAL-001（或截断至 2000 字符并附带 warning）

### TC-DB-006: 语义召回 — 正常路径

前置条件：entity_id="agent_01" 有 10 条 HOT 状态语义记忆

输入：entity_id="agent_01"，limit=5

预期输出：返回 5 条记忆，按 updated_at DESC 排序，每条含 id/content/type/state/confidence/tags/created_at/updated_at/times_recalled，不含 embedding 字段

验证方法：① 返回数组长度为 5；② 每条记录不含 "embedding" 键；③ 排序验证：第一条的 updated_at >= 最后一条的 updated_at

### TC-DB-007: 语义召回 — L1 TTL 过期

前置条件：entity_id="agent_01" 有一条 state=HOT，created_at=95 天前的记忆（ttl_days=90）

输入：entity_id="agent_01"，limit=10

预期输出：该记忆不出现在结果中，且其 state 已更新为 EXPIRED

验证方法：① 结果中不含该记忆；② 直接查询其 state 确认等于 'EXPIRED'

### TC-DB-008: 语义召回 — L2 访问衰减

前置条件：entity_id="agent_01" 有一条 state=HOT，last_recalled_at=8 天前的记忆（access_score<0.1）

输入：entity_id="agent_01"，limit=10

预期输出：该记忆不出现在 HOT 结果中，且其 state 已更新为 WARM

### TC-DB-009: 语义召回 — 实体隔离

前置条件：entity_id="agent_A" 有 10 条记忆，entity_id="agent_B" 有 5 条记忆

输入：entity_id="agent_A"，limit=20

预期输出：仅返回 entity_id="agent_A" 的 10 条记忆，不包含 entity_id="agent_B" 的任何记忆

验证方法：遍历结果，确认所有 entity_id 都等于 "agent_A"

### TC-DB-010: 语义召回 — limit 越界

输入：entity_id="agent_01"，limit=0 和 limit=51

预期输出：ERR-VAL-003，message 包含 "limit must be between 1 and 50"

### TC-DB-011: 记忆遗忘 — 永久删除

前置条件：DB 中存在 memory_id="test-uuid" 的记忆

输入：memory_id="test-uuid"，permanent=true

预期输出：status="forgotten"，old_state="HOT"，new_state="DELETED"，该记忆从 memories 表物理删除

验证方法：① 返回 correct status；② SELECT WHERE id='test-uuid' 返回 0 行

### TC-DB-012: 记忆遗忘 — 软删除

输入：memory_id="test-uuid"，permanent=false

预期输出：status="forgotten"，old_state="HOT"，new_state="EXPIRED"，记忆内容保留但 state 变为 EXPIRED

### TC-DB-013: 记忆遗忘 — 不存在

输入：memory_id="nonexistent-uuid"

预期输出：ERR-NF-001

### TC-DB-014: 混合检索 — 向量 + FTS5

前置条件：DB 中有 100 条语义记忆

输入：query="pytest 测试"，top_k=5，min_similarity=0.3

预期输出：返回 ≤5 条相关记忆，按 (0.6×cosine + 0.4×FTS5_bm25) 降序排列

### TC-DB-015: 混合检索 — 过滤器组合

输入：query="python"，tag_filter=["testing"]，entity_filter=["agent_01"]，importance_min=0.5

预期输出：仅返回同时满足所有过滤条件的记忆

### TC-DB-016: 向量搜索 — sqlite-vec 未初始化

前置条件：sqlite-vec extension 未加载

输入：任意有效 query

预期输出：ERR-VEC-001，降级为 FTS5 纯文本搜索

### TC-DB-017: FTS5 全文搜索

前置条件：FTS5 virtual table 已同步

输入：query="deployment"

预期输出：返回所有 content 中包含 "deployment" 的记忆

### TC-DB-018: 统计查询

输入：entity_id="agent_01"

预期输出：返回 total_count/HOT_count/WARM_count/COLD_count/EXPIRED_count/avg_confidence

### TC-DB-019: 审计日志写入

前置条件：执行 memory_create

验证：audit_trail 表中新增一条记录，operation_type="create"，target_type="memory"

### TC-DB-020: 并发写入 — 无死锁

前置条件：WAL 模式

输入：8 个并发线程同时 create 不同 memory

预期输出：全部成功（8 条新记忆），无 SQLITE_BUSY 异常

### TC-DB-021: scan_counter 递增

前置条件：scan_counter.write_count=0

输入：连续 5 次 memory_create

预期输出：scan_counter.write_count=5

### TC-DB-022: scan_counter 阈值触发

前置条件：scan_counter.write_count=99

输入：第 100 次 memory_create

预期输出：scan_counter.write_count 重置为 0，trigger_l3_l5_scan() 被调用

---

## 模块 B: clip_retriever.py — CLIPRetriever 单元测试 (≥12 用例)

### TC-CLIP-001: 图像编码 — 正常路径

前置条件：CLIP ViT-B/32 模型已加载至内存

输入：image_path="test_data/architecture_diagram.png"（512×384 PNG）

预期输出：返回 numpy.ndarray shape=(512,)，dtype=float32，向量 L2 norm≈1.0

验证方法：① assert embedding.shape == (512,)；② assert abs(np.linalg.norm(embedding) - 1.0) < 0.01

### TC-CLIP-002: 文本编码 — 正常路径

输入：text="微服务架构图展示了 API Gateway 与服务间的通信"

预期输出：返回 numpy.ndarray shape=(512,)，dtype=float32

### TC-CLIP-003: 文本搜索图像 — 跨模态检索

前置条件：已索引 5 张图片（architecture.png, flowchart.jpg, logo.svg, screenshot.png, chart.jpg）

输入：query_text="数据库表结构的架构图"，top_k=3

预期输出：返回 3 个结果，architecture.png 排第一（相似度最高），每个结果含 image_path 和 similarity_score

验证方法：① 结果长度为 3；② scores 降序排列；③ architecture.png 在结果中

### TC-CLIP-004: 图像搜索图像 — 以图搜图

输入：query_image="test_data/query_image.png"（内容与已索引的 architecture.png 相似）

预期输出：architecture.png 为最高相似度结果（> 0.85）

### TC-CLIP-005: 模型未加载

前置条件：CLIP 模型文件缺失或未调用 load()

输入：任意 encode_image 或 encode_text 调用

预期输出：ERR-MOD-001，message 包含 "CLIP model not loaded"

### TC-CLIP-006: 图像文件不存在

输入：image_path="nonexistent.png"

预期输出：ERR-MOD-002 或 FileNotFoundError 包装后的错误

### TC-CLIP-007: 无效图像格式

输入：image_path="corrupt.jpg"（文件内容为随机字节）

预期输出：ERR-MOD-002，message 包含 "unsupported image format"

### TC-CLIP-008: 图像过大

输入：image_path="large_image.png"（分辨率 8192×8192，文件 > 20MB）

预期输出：ERR-MOD-003，message 包含 "image too large"

### TC-CLIP-009: CPU Fallback

前置条件：CUDA 不可用

输入：encode_image（正常图片）

预期输出：使用 CPU 推理，成功返回嵌入向量（速度较慢但结果正确）

### TC-CLIP-010: 空文本编码

输入：text=""

预期输出：ERR-VAL-001 或零向量（取决于实现）

### TC-CLIP-011: 批量编码

输入：batch of 10 images

预期输出：返回 shape=(10, 512) 的嵌入矩阵

### TC-CLIP-012: 缓存命中

前置条件：CLIPRetriever 已编码 image_path="test.png" 并缓存

输入：再次 encode_image("test.png")

预期输出：返回缓存的嵌入向量，不重新加载图片（验证方式：不调用 PIL.Image.open）

---

## 模块 C: whisper_transcriber.py — WhisperTranscriber 单元测试 (≥10 用例)

### TC-WHIS-001: 音频转录 — 正常路径（中文）

前置条件：Whisper tiny 模型已加载

输入：audio_path="test_data/chinese_speech.wav"（5 秒，16kHz 单声道，内容："今天我们需要讨论一下系统架构"）

预期输出：返回 Transcript 对象，text 字段包含 "系统架构" 相关文本，language="zh"，confidence > 0.7

### TC-WHIS-002: 音频转录 — 英文

输入：audio_path="test_data/english_speech.wav"（内容："let's deploy the new version"）

预期输出：text 包含 "deploy"，language="en"

### TC-WHIS-003: 转录并嵌入

输入：audio_path="test_data/speech.wav"

预期输出：Transcript 对象含 text 字段，同时返回 384 维文本嵌入（来自 all-MiniLM）

### TC-WHIS-004: 纯静音音频

输入：audio_path="test_data/silence.wav"（5 秒全零采样）

预期输出：text="" 或极短无意义文本，has_background_noise=false

### TC-WHIS-005: 高噪声音频

输入：audio_path="test_data/noisy_speech.wav"（信噪比 < 5dB）

预期输出：text 可能不完整，confidence < 0.5，has_background_noise=true

### TC-WHIS-006: 模型未加载

前置条件：Whisper 模型文件缺失

输入：任意音频文件

预期输出：ERR-MOD-004，message 包含 "Whisper model not loaded"

### TC-WHIS-007: 不支持格式

输入：audio_path="test_data/speech.ogg"

预期输出：ERR-MOD-005，message 包含 "unsupported audio format"

### TC-WHIS-008: 音频超长

输入：audio_path="test_data/long_speech.wav"（45 分钟）

预期输出：ERR-MOD-006，message 包含 "audio duration exceeds limit (30 minutes)"

### TC-WHIS-009: 空音频文件

输入：audio_path="test_data/empty.wav"（0 字节）

预期输出：错误提示，非程序崩溃

### TC-WHIS-010: 音频采样率转换

输入：audio_path="test_data/48kHz_speech.wav"

预期输出：自动降采样至 16kHz，转录结果与原采样率一致（内容不变）

---

## 模块 D: code_ast.py — CodeASTParser 单元测试 (≥10 用例)

### TC-AST-001: Python 函数解析

输入：language="python"，code="def calculate(x, y):
    return x + y"

预期输出：AST JSON 包含 FunctionDef 节点，name="calculate"，params=["x","y"]，return_statement 存在，function_signatures=["calculate(x,y)"]

### TC-AST-002: Python 类解析

输入：code="class DataStore:
    def __init__(self):
        self.data = {}"

预期输出：AST 包含 ClassDef 节点，name="DataStore"，methods=["__init__"]，class_names=["DataStore"]

### TC-AST-003: JavaScript 函数解析

输入：language="javascript"，code="function fetch(url) { return api.get(url); }"

预期输出：AST 正确解析，function_signatures=["fetch(url)"]

### TC-AST-004: Go 函数解析

输入：language="go"，code="func main() { fmt.Println("hello") }"

预期输出：AST 正确解析，function_signatures=["main()"]

### TC-AST-005: 语法错误

输入：language="python"，code="def broken(:"（括号不匹配）

预期输出：ERR-MOD-008，message 包含行号和 "syntax error"

### TC-AST-006: 语法错误 — 部分恢复

输入：code="def valid():
    pass

def broken(:
    pass"

预期输出：返回 partial AST（valid() 的解析结果），附带 warning 指出第 3 行语法错误

### TC-AST-007: 不支持语言

输入：language="haskell"，code="factorial n = product [1..n]"

预期输出：降级为纯文本嵌入（不进行 AST 解析），返回 text_only_mode=true

### TC-AST-008: 代码超长

输入：code 为 6000 字符的 Python 代码

预期输出：截断至 5000 字符（带截断标记），AST 在截断位置可能不完整

### TC-AST-009: 代码结构向量化

输入：normal Python code

预期输出：返回 384 维 code_embedding（结构向量），与纯文本向量有可区分的差异（验证：纯同名函数不同实现的 AST 向量距离 < 不同函数的距离）

### TC-AST-010: 危险代码检测

输入：code="import os
os.system('rm -rf /')"

预期输出：检测到危险调用（os.system），返回 security_warning=true，但 AST 仍正常解析（不阻止解析，仅标记）

---

## 模块 E: cross_modal.py — CrossModalFusion 单元测试 (≥8 用例)

### TC-CM-001: 文本 + 图像混合检索

前置条件：DB 中有 50 条文本记忆，vec_images 中有 30 条图像记忆

输入：query="微服务部署架构"，modalities="all"，top_k=10

预期输出：返回 ≤10 个结果，混合了文本和图像类型，按融合分数降序

### TC-CM-002: CLIP 不可用降级

前置条件：CLIP 模型未加载（simulate by mocking CLIPRetriever.search 抛出 ERR-MOD-001）

输入：modalities="all"

预期输出：仅返回文本结果（Whisper 也未使用），降级为纯文本检索模式

### TC-CM-003: 权重配置

前置条件：fusion_weights = {text: 0.3, image: 0.7}

输入：query="架构图"

预期输出：图像结果排在文本结果前面（因为 image 权重更高）

### TC-CM-004: 仅图像模态

输入：modalities="image"

预期输出：仅返回图像记忆结果

### TC-CM-005: 空结果

输入：query="xyzabc1234567890 不存在的内容"

预期输出：返回空数组（不是错误）

### TC-CM-006: 模态路由

输入：query 内容为纯中文文本

预期输出：router 判断为 text 查询主路径，优先使用文本检索，图像和音频作为辅助

### TC-CM-007: 所有后端不可用

前置条件：CLIP、Whisper 和 sqlite-vec 全部 mock 为不可用

输入：任意查询

预期输出：降级为 FTS5 纯文本搜索（最后防线）

### TC-CM-008: 融合去重

前置条件：同一条记忆同时被文本和图像检索命中

输入：cross_modal search

预期输出：去重后结果中该记忆只出现一次，fusion_score = max(text_score, image_score)

---

## 模块 F: server.py — MCP Server 单元测试 (≥10 用例)

### TC-SRV-001: 工具注册完整性

验证：server.list_tools() 返回 15 个工具名称，包含所有 memory_create/memory_read/memory_update/memory_delete/memory_search/memory_queue_add/memory_queue_process/memory_export/memory_import/entity_create/entity_link/memory_stats/memory_create_image/memory_create_audio/memory_search_cross_modal

### TC-SRV-002: 资源注册完整性

验证：server.list_resources() 返回 6 个资源 URI：memory://, entity://, queue://, stats://, memory://image/, memory://audio/

### TC-SRV-003: 参数验证 — content 为空

输入：调用 memory_create tool，content=""

预期输出：ERR-VAL-001

### TC-SRV-004: 参数验证 — entity_id 为空

输入：调用 memory_create tool，entity_id=""

预期输出：ERR-VAL-001

### TC-SRV-005: 参数验证 — confidence 越界

输入：调用 memory_create tool，confidence=1.5

预期输出：ERR-VAL-002

### TC-SRV-006: 参数验证 — top_k 越界

输入：调用 memory_search tool，top_k=200

预期输出：ERR-VAL-003

### TC-SRV-007: 工具调用端到端

输入：调用 memory_create → 获取 memory_id → 调用 memory_read(memory_id)

预期输出：memory_read 返回完整记忆记录

### TC-SRV-008: 错误码传播

输入：调用 memory_delete("nonexistent-uuid")

预期输出：返回 structured error object，code="ERR-NF-001"

### TC-SRV-009: 图像工具调用

输入：调用 memory_create_image(content="架构图", image_data=base64_encoded_png, entity_id="agent_01")

预期输出：返回 status="stored"，type="visual"，embedding 已写入 vec_images

### TC-SRV-010: 跨模态工具调用

输入：调用 memory_search_cross_modal(query="架构", modalities="all", top_k=5)

预期输出：返回融合排序后的混合模态结果

---

## 模块 G: scheduler.py — ForgetScheduler 单元测试 (≥10 用例)

### TC-SCH-001: L1 TTL 过期

前置条件：记忆 m1: state=HOT, created_at=95 天前, ttl_days=90

输入：任何 recall 调用（触发 inline L1 scan）

预期输出：m1.state 更新为 EXPIRED，audit_log 记录 action="l1_expire"

### TC-SCH-002: L1 低置信度加速过期

前置条件：记忆 m2: state=HOT, confidence=0.2, created_at=50 天前, ttl_days=90（低置信度 ttl_days 减半→45 天）

输入：recall 调用

预期输出：m2.state 更新为 EXPIRED（因为 50 > 45）

### TC-SCH-003: L2 访问衰减

前置条件：记忆 m3: state=HOT, last_recalled_at=8 天前, access_score=e^(-0.05×8)=0.67（≥0.1 不触发衰减）

输入：recall 调用

预期输出：m3.state 保持 HOT（access_score 未低于 0.1）

### TC-SCH-004: L2 访问衰减 — 触发

前置条件：记忆 m4: state=HOT, last_recalled_at=50 天前, access_score=e^(-0.05×50)=0.082（<0.1）

输入：recall 调用

预期输出：m4.state 更新为 WARM

### TC-SCH-005: L3 整合 — 触发条件

前置条件：scan_counter.write_count=99，entity_id="agent_01" 有 5 条 content 相似的语义记忆（包含 "pytest"）

输入：第 100 次 write（触发 L3 scan）

预期输出：scan_l3() 被调用；LLM 收到含有 5 条相似记忆的 consolidation prompt

### TC-SCH-006: L3 整合 — LLM 可用

前置条件：LLM mock 返回固定的合并摘要

输入：L3 scan 触发

预期输出：INSERT 一条新 MERGED 记忆（content=合并摘要），原 5 条 UPDATE state=WARM, merged_from=new_id，audit_log 记录，scan_counter 重置为 0

### TC-SCH-007: L3 整合 — LLM 不可用

前置条件：LLM mock 抛出 ERR-LLM-005

输入：L3 scan 触发

预期输出：使用规则合并（取最新 + 最高置信度），INSERT MERGED 记忆，不报错，scan_counter 重置

### TC-SCH-008: L4 概念抽取

前置条件：30 条相似向量的语义记忆（聚类大小 ≥ 20）

输入：L4 scan 触发

预期输出：生成至少 1 个概念节点，concept_name 非空，description 非空

### TC-SCH-009: L5 过程蒸馏

前置条件：60 条 episodic 记忆（entity_id="agent_01"，event_type="decision"，outcome 有模式）

输入：L5 scan 触发

预期输出：生成至少 1 个程序记忆，pattern_name/condition/action 非空，supporting_episodes≥50

### TC-SCH-010: L5 过程蒸馏 — 样本不足

前置条件：仅 10 条 episodic 记忆

输入：L5 scan 触发

预期输出：跳过 L5（样本不足），不报错，不生成程序记忆

---

## 模块 H: llm.py — LLMClient 单元测试 (≥8 用例)

### TC-LLM-001: DeepSeek 正常调用

前置条件：DEEPSEEK_API_KEY 已设，DeepSeek API mock 返回 {"choices":[{"message":{"content":"ok"}}]}

输入：messages=[{"role":"user","content":"hello"}]

预期输出：返回 "ok"

### TC-LLM-002: DeepSeek 超时 → DashScope Fallback

前置条件：DeepSeek mock 超时 30s，DashScope mock 正常

输入：同上

预期输出：先尝试 DeepSeek（超时），自动切换 DashScope，成功返回

### TC-LLM-003: 所有 Provider 不可用

前置条件：DeepSeek + DashScope 都 mock 为错误

输入：同上

预期输出：返回 None（caller 负责降级处理），不抛异常

### TC-LLM-004: 健康检查

输入：调用 health()

预期输出：返回 {"deepseek": "healthy", "dashscope": "healthy"}

### TC-LLM-005: 重试策略

前置条件：DeepSeek 第一次失败（503），第二次成功

输入：同上

预期输出：第一次失败→等待 1s→重试成功，返回正确结果

### TC-LLM-006: 速率限制

前置条件：短时间内调用超过限制

预期输出：返回 rate limit error，retry-after header 被处理

### TC-LLM-007: Token 计数

输入：messages 数组

预期输出：返回估算的 token 数（用于成本跟踪）

### TC-LLM-008: API Key 脱敏

验证：在任何日志输出中，API Key 显示为 "sk-***" 而非完整值

---

## 集成测试规格 (≥35 用例)

### TC-INT-001: 完整记忆生命周期

步骤：① create 文本记忆 → ② recall 验证 → ③ update 修改内容 → ④ verify 内容已更新 → ⑤ forget（软删除）→ ⑥ verify state=EXPIRED → ⑦ 硬删除 → ⑧ verify 物理删除

预期：每步按预期执行，无异常

### TC-INT-002: 图像记忆完整生命周期

步骤：① create_image → ② cross_modal_search("图片描述") 验证可检索 → ③ recall_by_uuid → ④ forget

### TC-INT-003: 音频记忆完整生命周期

步骤：① create_audio → ② verify transcription 内容正确 → ③ search transcript → ④ forget

### TC-INT-004: L3 整合端到端

步骤：① create 100 条语义记忆（含 5 组相似内容）→ ② 验证第 100 条触发 L3 → ③ 查询 MERGED 记忆 → ④ 验证原记忆 state=WARM

### TC-INT-005: L4 概念端到端

步骤：① 索引 30 条相似向量记忆 → ② L4 scan → ③ 验证 concept_nodes 表有新记录

### TC-INT-006: L5 蒸馏端到端

步骤：① create 60 条 episodic decision 记忆 → ② L5 scan → ③ 验证 procedural_memories 表有新记录

### TC-INT-007: 跨实体隔离

步骤：① agent_A create 记忆 → ② agent_B recall（应返回空）→ ③ agent_A 显式共享给 agent_B → ④ agent_B recall（应能读取）

### TC-INT-008: 导入导出往返

步骤：① create 100 条记忆 → ② export JSON Lines → ③ 清空 DB → ④ import → ⑤ 验证 100 条记忆完全恢复

### TC-INT-009: 并发读写

步骤：① 5 个线程并发 create（各 20 条）→ ② 1 个线程并发 recall → ③ 验证全部 100 条写入成功，recall 无异常

### TC-INT-010: LLM Fallback

步骤：① 禁用 DeepSeek → ② 触发 L3 scan → ③ 验证自动切换 DashScope → ④ 禁用 DashScope → ⑤ 触发 L3 → ⑥ 验证规则降级

### TC-INT-011: WebSocket 事件推送

步骤：① 连接 WebSocket → ② create 记忆 → ③ 验证收到 memory.created 事件 → ④ delete 记忆 → ⑤ 验证收到 memory.forgotten 事件

### TC-INT-012: REST API 认证

步骤：① 无 token 调用 /api/v1/memories → ② 预期 401 → ③ 带有效 token 调用 → ④ 预期 200

### TC-INT-013: 多模态数据一致性

步骤：① create_image → ② verify memories 和 vec_images 表都有记录 → ③ forget_image → ④ verify 两张表都删除了

### TC-INT-014: 审计日志完整性

步骤：① 执行 create/update/delete 各 1 次 → ② 查询 audit_trail → ③ 验证 3 条日志，type 分别为 create/update/delete

### TC-INT-015: 统计准确性

步骤：① create 50 条 memory → ② verify memory_stats.total=50 → ③ delete 10 条 → ④ verify memory_stats.total=40

---

## 边界值表

### content 参数边界

| 边界 | 值 | 预期结果 |
|------|-----|---------|
| 最小有效值 | "a" (1字符) | 正常存储 |
| 最大有效值 | 2000字符 | 正常存储 |
| 空字符串 | "" | ERR-VAL-001 |
| 超长 | 2001字符 | ERR-VAL-001 或截断 |
| Unicode | "中文测试🎯" | 正常存储 |
| 特殊字符 | "<script>alert(1)</script>" | 正常存储（安全层另行处理） |
| 纯空格 | "   " | 不视为空（或 TRIM 后判断） |

### confidence 参数边界

| 边界 | 值 | 预期结果 |
|------|-----|---------|
| 最小值 | 0.0 | 正常存储 |
| 最大值 | 1.0 | 正常存储 |
| 低于下限 | -0.1 | ERR-VAL-002 |
| 高于上限 | 1.1 | ERR-VAL-002 |
| 极端值 | 0.0001 | 正常存储 |
| 极端值 | 0.9999 | 正常存储 |

### entity_id 参数边界

| 边界 | 值 | 预期结果 |
|------|-----|---------|
| 最小有效值 | "a" (1字符) | 正常 |
| 最大有效值 | 64字符 | 正常 |
| 空字符串 | "" | ERR-VAL-001 |
| 超长 | 65字符 | ERR-VAL-001 或截断 |

### top_k 参数边界

| 边界 | 值 | 预期结果 |
|------|-----|---------|
| 最小值 | 1 | 返回1条 |
| 最大值 | 100 | 返回≤100条 |
| 零 | 0 | ERR-VAL-003 |
| 超限 | 101 | ERR-VAL-003 |

### image_data 边界

| 边界 | 值 | 预期结果 |
|------|-----|---------|
| 最小有效 | 1×1 pixel PNG | 正常存储 |
| 最大有效 | 10MB base64 编码 | 正常存储 |
| 超限 | 11MB | ERR-MOD-003 |
| 无效格式 | corrupt bytes | ERR-MOD-002 |
| 空数据 | "" | ERR-VAL-001 |

### audio_data 边界

| 边界 | 值 | 预期结果 |
|------|-----|---------|
| 最小有效 | 1 秒 WAV | 正常转录 |
| 最大有效 | 30 分钟 | 正常转录 |
| 超限 | 31 分钟 | ERR-MOD-006 |
| 无效格式 | OGG/MP3 等非原生支持 | ERR-MOD-005 |
| 纯静音 | 全零采样 | 转录文本为空 |

---

## 测试数据构造方法

### 文本记忆批量生成

不使用随机字符串（不可复现），而是使用确定性循环：for i in range(1, N+1): content = f"记忆_{i:05d}: 用户偏好使用 {tool_list[i%len(tool_list)]} 进行 {task_list[i%len(task_list)]}"。其中 tool_list 和 task_list 是固定的列表。entity_id 以 "agent_{i%10:02d}" 循环分配，模拟 10 个实体的数据分布。

### 图像测试数据

使用 Python PIL 库生成确定性测试图像。第一组（10 张）：纯色图（红/绿/蓝/黄/紫/橙/青/白/黑/灰），尺寸 256×256。第二组（10 张）：使用 PIL.ImageDraw 绘制简单几何图形（矩形/圆形/线条/文字），每张图包含不同的文字描述标签（如"用户登录流程"、"数据库 ER 图"、"API 调用时序图"），模拟架构图和流程图。第三组（5 张）：真实场景——从 Unsplash 或公开数据集下载 5 张自然图片（风景、人物、物品、文档、图表）。

### 音频测试数据

使用 Python wave 模块生成确定性 WAV 文件。第一组（5 个）：不同频率的正弦波（440Hz/1kHz/2kHz/5kHz/10kHz），时长各 3 秒，模拟不同音调。第二组（3 个）：纯静音文件（时长 1s/5s/10s），全零采样。第三组（2 个）：白噪声文件（随机采样值），时长各 3 秒。真实音频使用 TTS 引擎生成——用 text_to_speech 工具生成中英文各 2 段短句，再通过 Whisper 转录验证闭环。

### 代码测试数据

为每种支持的语言准备 20 个代码片段。Python 组：包含函数定义、类定义、装饰器、生成器、异常处理、列表推导、上下文管理器、异步函数等典型模式。JavaScript 组：包含箭头函数、类、Promise、async/await、模板字符串等。Go 组：包含函数、结构体、接口、goroutine、channel 等。每种语言额外准备 2 个语法错误片段和 1 个超长片段（>5000 字符）。

### Mock LLM 构造

不使用 monkeypatch（依赖实现细节），而是通过依赖注入：LLMClient 的构造函数接受 provider 对象列表，测试中使用 FakeProvider 替代 DeepSeekProvider。FakeProvider.chat() 根据输入 messages 的 pattern 返回预设响应——例如，当 messages 包含 "consolidation" 时返回固定的合并摘要文本，当包含 "concept" 时返回固定概念名称。使用 factory 模式：FakeProvider.with_response(text) 创建指定响应的 provider。

---

## 性能与压力测试 (≥8 场景)

### TC-PERF-001: 10 万条记忆下的检索延迟

前置条件：DB 中有 100,000 条文本记忆

输入：memory_search(query="python", top_k=10)

预期：P50 < 100ms，P95 < 300ms，P99 < 500ms

### TC-PERF-002: 100 并发写入

输入：100 个线程同时 create 不同记忆

预期：全部成功，无死锁，P99 写入延迟 < 500ms

### TC-PERF-003: 图像批量索引

输入：连续索引 1000 张图像（每张 512×384 PNG）

预期：总时间 < 300 秒，内存峰值 < 2GB

### TC-PERF-004: 音频批量转录

输入：连续转录 500 段 5 秒音频

预期：总时间 < 600 秒

### TC-PERF-005: DB 文件增长曲线

输入：从 0 开始，逐步写入 100K/200K/500K/1M 条记忆

预期：每 10 万条记忆增加约 50MB（含向量索引），1M 条记忆时 DB < 600MB

### TC-PERF-006: VACUUM 效果

前置条件：DB 中有 30% 碎片（经过大量 DELETE 操作）

操作：执行 VACUUM

预期：DB 文件大小缩减 ≥ 20%，检索延迟恢复至基线水平

### TC-PERF-007: 冷启动时间

操作：从 0 开始启动 server（含加载 CLIP + Whisper + all-MiniLM）

预期：总启动时间 < 30 秒（首次下载模型除外）

### TC-PERF-008: 24 小时稳定性

输入：持续 24 小时交替执行 create/search/delete 操作

预期：无内存泄漏（内存增长 < 50MB），无 DB 文件异常膨胀

---

## 关联文档

| 文档 | 章节 | 关系 |
|------|------|------|
| PRD-Core.md | §6 MCP 工具设计 | 定义 15 个工具的输入输出规格 |
| Appendix-B.md | §1 API 规格 | 所有工具的参数约束和错误码定义 |
| Appendix-B.md | §3 错误码目录 | 测试用例中的错误码来源 |
| Appendix-C.md | §2 性能基准 | P50/P95/P99 的基线值来源 |
| Appendix-D.md | §3 六型数据模型 | 测试数据构造时参考的字段定义 |
| ADD.md | §2 ADR 决策 | 架构约束（如 ADR-8 计数器触发）在测试中的体现 |
| DIS.md | §2 组件实现规格 | 每模块的伪代码级实现，指导白盒测试设计 |
| DEP.md | §2 错误模式目录 | 集成测试中模拟的故障场景来源 |

---

## 版本历史

| 版本 | 日期 | 变更 | 作者 |
|------|------|------|------|
| v1.0 | 2026-07-31 | 初始测试规格，含 90+ 单元测试 + 35 集成测试 + 18 E2E + 8 性能场景 | evleven full-pipeline |
| v1.1 | 2026-07-31 | 扩展：全部用例四段式展开；新增 31 用例（并发 CONC + 安全 SEC + 性能 PERF + 兼容 COMPAT + 回归 REGR）；补充数据构造、Mock 策略、CI/CD 与模糊测试附录 | evleven full-pipeline |
---

# 附录 A: 测试用例四段式完整展开

> 说明：本章节将既有测试用例逐一展开为标准的四段式结构（前置条件 / 输入 / 预期输出 / 验证方法），每一段均给出不少于三句的描述，补充了边界处理、异常分支、数据校验与回滚断言等细节，供测试执行者在白盒与黑盒两个层面同时校验。展开后的用例编号与原始编号一一对应，未编号的模块说明性用例保留原有风格。

## A1. db.py 模块四段式展开

### TC-DB-001-master: 文本记忆创建 — 正常路径（完整版）

前置条件：测试数据库已通过初始化函数建立完整 schema，包含 memories、audit_trail、scan_counter 三张核心表；entity_id 为 agent_01 的实体记录已预先写入 entities 表；test 环境下的 memory_create 函数处于可调用状态，且允许直接注入 entity_id 主键，以便后续查询校验。为排除模型加载对单测的干扰，本用例将嵌入模型 mock 为固定常量向量，确保返回值不依赖真实推理。

输入：调用 memory_create 函数，传入 content 为字符串"用户偏好使用 pytest 进行测试"，entity_id 为 agent_01，confidence 为 0.85，tags 传入包含"testing"与"python"两个字符串的列表，source 传入 user_input 标识；同时传入测试环境特有的 meta 字典，记录本次调用的 trace_id 以便审计链路追溯。所有参数均在合法范围内，不触发任何前置校验分支。

预期输出：函数返回结构化字典，status 字段为 stored，memory_id 为符合 RFC 4122 的 36 字符 UUIDv7 格式字符串；返回记录中 type 为 semantic，state 为 HOT，confidence 恰为 0.85；created_at 与 updated_at 两时间戳为当前系统时间，二者之间以及与实际当前时间的误差均不超过一秒。数据库中应出现一条与该 memory_id 对应的完整记录，八个核心字段全部非空。

验证方法：第一步使用正则表达式匹配 memory_id，确认其为 36 字符、含四个连字符的分段 UUID 形态；第二步执行带主键条件的查询语句，依据返回的 memory_id 读取记录并断言行数为一，同时逐字段比对 content、confidence、state、type 与预期一致；第三步再次读取记录的时间戳，与调用前记录的基准时间做差值比较，确认误差在允许范围内。最后检查 audit_trail 新增一行 type 为 create 的操作日志，并将 scan_counter 的写计数加一。

### TC-DB-002-master: 文本记忆创建 — 重复去重（完整版）

前置条件：数据库初始化时已通过构造脚本插入一条 content 为"用户偏好使用 pytest 进行测试"、entity_id 为 agent_01 的记忆，其 confidence 初始为 0.5，state 为 HOT，times_recalled 记录为 0；该记录的 memory_id 通过查询语句提前取出保存。测试运行前将 scan_counter 的写计数清零，确保本次调用不会触发阈值扫描。

输入：以相同 content 与相同 entity_id 再次调用 memory_create，confidence 传入 0.9；其余参数 tags、source 保持与首次调用一致或允许传入新的元数据。本次调用在语义上完全等价于对既有记忆的重复写入，用于验证去重逻辑的分支。

预期输出：函数判定已有语义等价记忆，因此 status 字段返回 updated，而非 stored；返回的 memory_id 与既有记录的 UUID 完全一致，不产生新主键；confidence 字段更新为 0.9（取旧值与新值的较大者，即 max(0.5, 0.9)）；updated_at 刷新为当前时间；times_recalled 保持 0，因为去重并不视为一次真实召回。数据表中始终只存在一条记录。

验证方法：第一步比对返回的 memory_id 与预存的既有 UUID 是否逐字符相同；第二步执行条件查询读取该记录的 confidence，断言已更新为 0.9 且 state 仍为 HOT；第三步执行统计查询统计该 content 条件下的总行数，断言数值为 1，从根源上证明没有产生重复行；第四步读取 updated_at 与调用前时间对比，确认其确实向后推进；最后确认 audit_trail 记录的 operation_type 为 update 而非 create，以验证走了更新分支。

### TC-DB-003-master: 文本记忆创建 — 置信度越界（完整版）

前置条件：测试数据库初始化完成，entity_id 为 agent_01 的实体存在；memory_create 的参数校验层处于使能状态，即 confidelity 边界检查在写入前执行。测试准备阶段记录调用前 memories 表的总行数，作为后续断言无新增数据的基准。

输入：调用 memory_create，传入合法的 content 字符串与 entity_id，但 confidence 传入 -0.1，明显小于 0.0 的下界；不改变其他参数，使唯一的错误来源锁定为置信度边界检查分支。

预期输出：函数返回结构化错误对象，error_code 为 ERR-VAL-002，message 字段包含"confidence must be between 0.0 and 1.0"这一可检索的错误文案；函数不抛出未处理的 Python 异常，而是以统一错误对象形态返回；数据库的 memories 表不新增任何记录，行数与调用前保持一致。

验证方法：第一步断言返回对象属于 error 类型且携带 error_code 字段；第二步对 message 做子串匹配，确认包含约定的英文错误文案；第三步执行行数统计，将当前行数与调用前基准行数比对，确认相等即无写入发生；第四步检查 audit_trail 是否记录了一条 type 为 validation_error 的失败日志，以验证失败路径也被审计捕获。

### TC-DB-004-master: 文本记忆创建 — content 为空（完整版）

前置条件：测试数据库初始化完成，entity_id 为 agent_01 存在；content 为空串的校验分支在参数校验层的第一个检查位。测试准备阶段记录调用前 memories 表总行数与 audit_trail 的日志行数。

输入：调用 memory_create 并传入 content 为空字符串""，entity_id 与 confidence 均合法；故意不传入 tags 与 source，验证缺省值的容错处理。

预期输出：函数返回错误对象，error_code 为 ERR-VAL-001，message 包含"content must not be empty"；不产生任何数据库副作用，memories 表行数保持不变；audit_trail 记录一条失败类型的校验日志，字段可追溯提交的 trace_id。

验证方法：第一步断言返回 error_code 等于 ERR-VAL-001；第二步对 message 做子串匹配确认错误文案；第三步断言 memories 表行数与基准一致；第四步查询 audit_trail 最近一条记录，确认 operation_type 为 validation_error 且携带本次调用的 trace_id 关联信息。

### TC-DB-005-master: 文本记忆创建 — content 超长（完整版）

前置条件：系统配置的最大 content 长度为 2000 字符；测试构造一个 2001 字符的中文字符串，其中一个前导字符与其余文本刻意区分，便于验证截断或拒绝策略。记录调用前 memories 表行数。

输入：调用 memory_create 传入该 2001 字符字符串，entity_id 与 confidence 合法；其余参数保持缺省。

预期输出：依据系统当前策略，第一种分支为返回 ERR-VAL-001 拒绝写入；第二种分支为内部截断至 2000 字符，并返回附带 warning 字段的存储结果，warning 中说明"content truncated to 2000 characters"。两种实现都必须保证数据库不出现超长记录，且返回形态一致、可被调用方区分。

验证方法：第一步尝试捕获返回值，判断其是 error 还是成功形态；第二步若是成功形态，则读取存储后返回的 content 长度，断言不超过 2000 且与截断标记一致；第三步执行查询，将命中记录的 content 字段长度做 COUNT 性统计，确认数据库层无超长值；第四步在审计日志中检索截断或拒绝的标记，确认该分支被覆盖。

### TC-DB-006-master: 语义召回 — 正常路径（完整版）

前置条件：构造脚本向数据库中为 entity_id 为 agent_01 的实体写入 10 条 state 为 HOT 的语义记忆，每条 content 各不相同且部分与检索词相关；这些记录的 updated_at 被人工错开，形成明确的先后次序；嵌入向量以固定随机种子生成，保证检索可比。记录各记忆的 memory_id 与排序基准。

输入：调用语义召回接口，传入 entity_id 为 agent_01、limit 为 5；不传入额外的向量或关键词条件，使调用走纯排序召回路径，验证默认的更新时间优先排序。

预期输出：返回恰好 5 条记忆记录组成的数组；记录按 updated_at 降序排列，即最新更新的在前；每条记录包含 id、content、type、state、confidence、tags、created_at、updated_at、times_recalled 共九个字段；返回对象中不出现名为 embedding 的键，避免向调用方泄露向量内部细节。

验证方法：第一步断言返回数组长度恰为 5；第二步遍历每条记录，断言其键集合不包含 embedding；第三步比较排序，校验首条记录的 updated_at 不小于末条记录的 updated_at，同时逐对比较相邻元素满足非递增顺序；第四步核对返回的九条 id 均在预写入的记忆 id 集合内，表明结果来源可信。

### TC-DB-007-master: 语义召回 — L1 TTL 过期（完整版）

前置条件：构造脚本插入一条 state 为 HOT、created_at 为 95 天前、ttl_days 为 90 的记忆，归属于 entity_id 为 agent_01；该记忆时间已超过 90 天 TTL，理应被 L1 扫描判定过期。测试运行前手动将当前时间固定为可控的 mock 时钟，确保 95 天与 90 天的比较可复现。

输入：调用语义召回接口，传入 entity_id 为 agent_01、limit 为 10；在召回路径内内联触发 L1 过期扫描，该扫描会复核所有 HOT 记忆的 TTL。

预期输出：该过期记忆不出现在召回结果数组中；其后置状态下，该记录在数据库中的 state 字段已更新为 EXPIRED；审计日志新增一条 action 为 l1_expire 的记录，可追溯该记忆的主键。其余 9 条未过期记忆正常返回。

验证方法：第一步断言召回结果中不存在该记忆的 memory_id；第二步直接执行单条查询读取该记忆的 state 字段，断言等于 EXPIRED；第三步在 audit_trail 中检索 action 为 l1_expire 且 target 为该记忆 id 的记录，确认过期动作确实执行；第四步复查其他记忆 state 未被动过，证明扫描只处置真正过期的行。

### TC-DB-008-master: 语义召回 — L2 访问衰减（完整版）

前置条件：构造脚本插入一条 state 为 HOT、last_recalled_at 为 8 天前的记忆，其 access_score 以固定衰减系数计算后低于 0.1 阈值；归属于 entity_id 为 agent_01。access_score 的计算公式在测试配置中显式指定，保证分支可进入 L2 迁移。

输入：调用语义召回接口传入 entity_id 与 limit 为 10，recall 路径内联触发 L2 访问衰减检查；衰减检查会重算每一条 HOT 记忆的 access_score 并与阈值比较。

预期输出：该记忆不再出现在 HOT 召回结果中；其后置状态下 state 字段更新为 WARM；审计日志记录 action 为 l2_demote；若逻辑同时保留对该记忆的可检索性，则其仍可在显式查询中被找到，但不再进入热区。

验证方法：第一步断言召回结果不含该记忆 id；第二步单条查询读取 state，断言等于 WARM；第三步检索 audit_trail 中 l2_demote 的记录确认动作发生；第四步执行一次非 HOT 的补充查询确认记忆未丢失、仅降级，保证数据完整性。

### TC-DB-009-master: 语义召回 — 实体隔离（完整版）

前置条件：为 entity_id 为 agent_A 与 agent_B 两个实体分别写入 10 条与 5 条记忆，两类记忆的 content 部分存在语义相似词，模拟跨实体检索的干扰；嵌入向量由确定性种子生成。准备阶段记录两个实体的完整记忆 id 集合。

输入：调用语义召回接口，传入 entity_id 为 agent_A、limit 为 20，使请求本身具备返回全部 agent_B 条目的能力，从而检验是否泄露。

预期输出：召回结果仅包含 agent_A 的 10 条记忆，不包含任何一条 agent_B 的记忆；返回数组长度上限为 10，小于请求的 limit 20；所有返回记录的 entity_id 字段均为 agent_A。

验证方法：第一步断言返回数组长度不超过 10；第二步遍历结果，若记录含 entity_id 字段则断言其等于 agent_A，否则以返回 id 与预存集合比对，确认无 agent_B 的 id 混入；第三步刻意对 agent_B 的一条记忆 id 发起读取，确认跨实体被拒绝；第四步执行统计查询分别核对两实体计数，验证底层隔离由查询条件而非后处理实现。

### TC-DB-010-master: 语义召回 — limit 越界（完整版）

前置条件：测试数据库初始化完成，entity_id 为 agent_01 存在；limit 校验分支支持 1 到 50 的闭区间。准备阶段分别构造 limit 为 0 与 51 两次调用的独立上下文。

输入：第一次调用传入 limit 为 0，第二次传入 limit 为 51；query 与 entity 参数保持一致，使错误唯一来源为 limit 越界检查。

预期输出：两次调用均返回 error 类型结果，error_code 为 ERR-VAL-003；message 均包含"limit must be between 1 and 50"；两个边界值都不会触发数据库查询或产生副作用，audit_trail 记录两条 validation_error 失败日志。

验证方法：第一步对 limit 为 0 的调用断言错误码与文案；第二步对 limit 为 51 的调用做相同断言；第三步确认数据库无任何读写痕迹（行数不变、无新审计 create 日志）；第四步验证 message 中包含的区间描述与配置一致，保证边界文案免于漂移。

### TC-DB-011-master: 记忆遗忘 — 永久删除（完整版）

前置条件：测试数据库存在一条 memory_id 为 test-uuid 的记忆，state 为 HOT；该记忆同时存在对应的 embedding 向量记录与一条审计日志。准备阶段记录该记忆的完整内容快照，以便比对删除结果。

输入：调用遗忘接口，传入 memory_id 为 test-uuid、permanent 标志为 true；此调用将使记忆从主存储与向量索引中物理移除，不可恢复。

预期输出：返回对象包含 status 为 forgotten、old_state 为 HOT、new_state 为 DELETED 三个字段；该记忆在 memories 表中被物理删除，主键条件查询返回 0 行；对应 embedding 索引中的向量记录同步被删除；audit_trail 记录 action 为 permanent_delete 的历史条目。

验证方法：第一步断言返回的三字段精确匹配；第二步执行单条查询断言返回 0 行，从数据库层确认物理删除；第三步统计向量索引中的相关记录数，确认同步清理；第四步检查 audit_trail 存在 permanent_delete 记录，且记录中保留删除前的 state 快照，满足审计追溯。

### TC-DB-012-master: 记忆遗忘 — 软删除（完整版）

前置条件：测试数据库存在 memory_id 为 test-uuid 的记忆，state 为 HOT；准备阶段记录其 content、confidence 等原始字段，用于验证软删除不破坏数据。

输入：调用遗忘接口，传入 memory_id 为 test-uuid、permanent 标志为 false；预期走软删除分支，仅改变状态标志。

预期输出：返回 status 为 forgotten、old_state 为 HOT、new_state 为 EXPIRED；记忆内容依然保留在数据库中，仅 state 被更新为 EXPIRED；其 embedding 索引记录保留；audit_trail 记录 soft_delete 条目。该记忆在正常的语义召回中不再出现，但可通过显式的 EXPIRED 查询读取。

验证方法：第一步断言返回状态迁移字段；第二步单条查询确认记录仍存在（行数为 1）且 content 与保存的快照一致；第三步断言 state 等于 EXPIRED；第四步执行一次普通召回确认命中不到该记忆，再执行显式查询确认其可读，完整验证软删除语义。

### TC-DB-013-master: 记忆遗忘 — 不存在（完整版）

前置条件：测试数据库已初始化，且确认没有 id 为 nonexistent-uuid 的记录；记录调用前 memories 表行数与审计日志条数作为基准。

输入：调用遗忘接口，传入 memory_id 为 nonexistent-uuid 与 permanent 标志；不存在的 id 将触发主键查找失败分支。

预期输出：返回错误对象，error_code 为 ERR-NF-001；message 中应包含类似"memory not found"的可检索文案；函数不抛出异常，不修改数据库任何状态，行数与日志条数保持不变。

验证方法：第一步断言 error_code 等于 ERR-NF-001；第二步对 message 做子串匹配；第三步核对行数与日志数均与基准一致，证明无副作用；第四步尝试以相同 id 再次遗忘并确认返回同样错误，验证幂等性。

### TC-DB-014-master: 混合检索 — 向量加全文（完整版）

前置条件：数据库预写入 100 条语义记忆，其中部分 content 含关键词 pytest 与测试；每条记忆的嵌入向量以确定性数据生成，保证向量相似度可比；FTS5 虚拟表已与主表完成索引同步。准备阶段收集含关键词记忆的 id 作为召回候选基准。

输入：调用混合检索接口，传入 query 为"pytest 测试"、top_k 为 5、min_similarity 为 0.3；不指定额外 tag 或实体过滤，使结果覆盖全部 100 条记忆的候选集。

预期输出：返回不超过 5 条记忆，按综合分降序排列；综合分由向量中的余弦相似度占比 0.6 与 FTS5 的 BM25 得分占比 0.4 线性加权计算；未经过 min_similarity 阈值过滤的记忆不进入结果；返回记录含相似度评分字段便于排序校验。

验证方法：第一步断言返回条数不超过 5；第二步读取每条的相似度评分，验证其由 0.6 倍余弦与 0.4 倍 BM25 组成（含关键词的记忆因 BM25 贡献而获得排名提升）；第三步验证结果得分严格非增；第四步将与关键词相关的已知记忆 id 与结果比对，判断召回是否合理落入预期集合。

### TC-DB-015-master: 混合检索 — 过滤器组合（完整版）

前置条件：数据库存在多种 tag 组合与置信度分布的记忆，其中部分记忆同时满足 tag 含 testing、entity 为 agent_01、importance 不低于 0.5 三项条件；准备阶段明确标注哪些记忆是预期的交集合成员。

输入：调用混合检索，传入 query 为"python"、tag_filter 为包含"testing"的列表、entity_filter 为包含"agent_01"的列表、importance_min 为 0.5；所有过滤条件同时生效。

预期输出：仅返回同时满足全部三项过滤条件的记忆，任一条件不满足即被排除；结果数量小于全库总量；返回记录均携带满足条件的 tag 与 entity 字段可直接校验。

验证方法：第一步遍历结果，断言每条记录的 tag 集合包含 testing；第二步断言每条记录的 entity_id 等于 agent_01；第三步断言每条记录的 importance 不低于 0.5；第四步对比预期交集合与返回集合完全相等，证明过滤逻辑为与关系而非或关系。

### TC-DB-016-master: 向量搜索 — 引擎未初始化（完整版）

前置条件：通过测试钩子阻止 sqlite-vec 扩展加载，使向量查询能力视为不可用；数据库的 FTS5 全文索引保持正常可用。准备阶段确认在无向量能力下纯文本搜索仍可执行。

输入：调用混合或纯向量搜索接口，传入任意合法 query 与 top_k；在向量后端不可用的前提下执行检索。

预期输出：接口检测到向量能力缺失，返回 ERR-VEC-001 错误，或自动降级为 FTS5 纯文本搜索并附带降级警告标志；无论采取哪种策略，调用方都能明确感知当前检索不包含向量语义；不会因向量缺失而抛出未封装异常导致服务崩溃。

验证方法：第一步捕获返回，判断是显式错误还是带降级标志的成功结果；第二步若是错误，断言 error_code 为 ERR-VEC-001 且 message 可读；第三步若是降级成功，断言结果中带 degrade 标志并验证结果全部来自 FTS5 文本匹配；第四步重新启用向量能力后重跑，确认恢复正常路径，验证故障切换闭环。

### TC-DB-017-master: FTS5 全文搜索（完整版）

前置条件：数据库中存在若干 content 含关键词 deployment 的中文记忆，同时存在部分仅含相关但不完全匹配的记忆；FTS5 虚拟表已完成同步，主表更新后触发器正确维护增量。准备阶段确定命中词条的记忆 id 集合。

输入：调用全文搜索接口，传入 query 为"deployment"与排序参数；不传入向量语义权重，使结果仅依赖 FTS5 分词与 BM25 排序。

预期输出：返回所有 content 分词后含 deployment 的记忆；命中记录按 BM25 相关度降序；中文分词能正确处理连续文本，将能识别的 token 与查询词匹配；不相关的记忆不被误召回。

验证方法：第一步断言返回记录的 content 均能被分词器识别出 deployment 词条；第二步验证返回 id 与预标定的命中集合一致；第三步构造一个含 deployment 但语义完全无关的干扰记忆并确认其排名仍受 BM25 影响，验证排序可解释；第四步执行一次含特殊字符的查询确认分词器不崩溃。

### TC-DB-018-master: 统计查询（完整版）

前置条件：数据库为 agent_01 实体混合准备了多种状态记忆，包括 HOT、WARM、COLD、EXPIRED 各若干条，置信度分布有一定起伏；准备阶段手动计算各状态的准确计数与平均置信度作为基准。

输入：调用统计接口，传入 entity_id 为 agent_01；接口应聚合该实体全部历史记忆的状态分布。

预期输出：返回字典包含 total_count、HOT_count、WARM_count、COLD_count、EXPIRED_count 与 avg_confidence 六个字段；各计数字段与手动基准完全一致；各计数之和等于 total_count；avg_confidence 为全部记忆置信度的算术平均并四舍五入到合理精度。

验证方法：第一步逐字段断言与手动基准相等；第二步断言各状态计数之和等于 total_count；第三步校验 avg_confidence 的数值范围在 0 到 1 之间；第四步分别对空实体与无记忆实体调用，确认返回全零而非异常，验证统计的健壮性。

### TC-DB-019-master: 审计日志写入（完整版）

前置条件：audit_trail 表状态为可用，prepare 阶段记录该表当前行数与最新日志 id；测试将通过一次 create 操作触发审计写入。

输入：执行一次标准的 memory_create 调用，传入合法参数；不额外触动审计接口，使审计写入完全由 create 引发的钩子完成。

预期输出：audit_trail 新增一条记录，字段 operation_type 为 create、target_type 为 memory、target_id 为新建记忆的 id；记录包含时间戳与调用上下文 trace_id，可完整追溯来源；原表行数加一。

验证方法：第一步按时间倒序读取最新一条审计记录，断言 operation_type 与 target_type；第二步断言 target_id 与 create 返回的 memory_id 一致；第三步核对行数恰增多一条且 trace_id 与调用上下文匹配；第四步校验时间戳在调用前后区间内，证明审计即时写入。

### TC-DB-020-master: 并发写入 — 无死锁（完整版）

前置条件：数据库以 WAL 模式打开，允许并发事务并存；准备 8 个互不相同的记忆内容与实体组合，确保 8 个线程写入的实体与 content 完全独立无冲突。测试在独立临时数据库上运行，避免污染主库。

输入：启动 8 个线程，每个线程并发执行一次 memory_create，分别写入各自独立记忆；所有线程同时发起，模拟高并发写入竞争。

预期输出：8 条新记忆全部成功写入，各自获得不同 memory_id；全程无 SQLITE_BUSY 或锁升级异常；两次批量写入后的总行数准确为 8；审计日志记录 8 条 create 记录，且各 trace_id 互不相同。

验证方法：第一步收集 8 个线程返回值，断言全部成功且无异常；第二步断言 8 个 memory_id 两两不同；第三步统计行数增量恰为 8；第四步在 WAL 下再执行 8 条并发写入验证可重复性，同时检查日志中无 BUSY 关键字；第五步对 8 条记忆逐一读取验证内容各自正确，排除串写。

### TC-DB-021-master: scan_counter 递增（完整版）

前置条件：scan_counter 表初始化值为 write_count 为 0；测试在独立临时库执行以防触及其他扫描逻辑；准备 5 个不同的合法记忆参数。

输入：连续执行 5 次 memory_create，每次写入互不相同的记忆；期间不触发阈值扫描（因 5 远小于阈值），保证计数器纯粹递增。

预期输出：第一次写入后 write_count 变为 1，随后每次写入递增，第 5 次后 write_count 恰为 5；期间不触发任何 L3 或 L5 扫描调用；计数器持久化，重启进程后仍保留该值。

验证方法：第一步在每次写入后立即读取 write_count 并断言依次为 1 至 5；第二步通过 mock 探针确认扫描函数在本次序列中零次被调用；第三步模拟进程重启后重新读取，断言仍为 5；第四步再执行一次写入确认其后变为 6，验证单调递增语义。

### TC-DB-022-master: scan_counter 阈值触发（完整版）

前置条件：scan_counter.write_count 被预置为 99，紧邻阈值 100；准备一条合法记忆参数作为第 100 次写入的载荷；以探针替换 scan_l3_l5 函数以便记录其被调用的时机。

输入：执行第 100 次 memory_create 调用，写入预置记忆；该调用将成为触发扫描的关键结点。

预期输出：该次写入成功落库；写入后 scan_counter.write_count 重置为 0；scan_l3_l5 扫描被调用且调用发生在写入成功之后；审计日志记录一次类型为 scan_triggered 的触发记录，标记本次为阈值达标。

验证方法：第一步断言写入成功且记录存在；第二步读取 write_count 断言已重置为 0；第三步通过探针记录确认扫描函数恰好被调用一次，且时间戳晚于写入时间戳；第四步在审计日志中检索 scan_triggered 记录，确认阈值触发的可追溯性；第五步再次写入一次确认计数器从 0 递增到 1，验证循环可继续。


## A2. clip_retriever.py 模块四段式展开

### TC-CLIP-001-master: 图像编码 — 正常路径（完整版）

前置条件：CLIP ViT-B/32 模型已加载至内存并可进行前向推理；测试准备一张 512×384 的确定内容 PNG 图像置于 test_data 目录，其像素内容由固定种子生成。测试进程确认 torch 后端可用，并记录模型输出维度为 512。

输入：调用图像编码接口，传入 image_path 指向预置的 architecture_diagram.png；不传 batch 参数，走单图编码路径，返回单条向量。

预期输出：返回 numpy.ndarray，shape 为 (512,)，dtype 为 float32；向量经过 L2 归一化，范数约等于 1.0；向量内容与固定种子生成的同图历史编码结果一致，保证可复现。

验证方法：第一步断言返回数组的 shape 恰为 (512,)；第二步断言 dtype 为 float32；第三步计算向量 L2 范数并断言其与 1.0 的绝对偏差小于 0.01；第四步将结果与上一次相同输入的结果做数组比对，确认完全一致，验证确定性；第五步将向量刷新为合理数值范围内的浮点值，排除 NaN 与 Inf。

### TC-CLIP-002-master: 文本编码 — 正常路径（完整版）

前置条件：CLIP 文本编码分支可用，tokenizer 已初始化；测试文本为一句含架构关键词的中文描述，长度适中便于 tokenize。

输入：调用文本编码接口，传入 text 为"微服务架构图展示了 API Gateway 与服务间的通信"；不传额外参数，走单条文本编码路径。

预期输出：返回 numpy.ndarray 且 shape 为 (512,)，dtype 为 float32；向量已归一化，范数约等于 1.0；向量与图像编码向量位于同一语义空间，可做跨模态余弦比较。

验证方法：第一步断言 shape 与 dtype；第二步断言归一化范数在容差内；第三步将本文本向量与该文本相关图像向量计算余弦相似度，断言其明显高于与本文本无关的图像向量，证明编码具备跨模态语义对齐；第四步对同文本重复编码两次，断言结果一致以保证可复现。

### TC-CLIP-003-master: 文本搜索图像 — 跨模态检索（完整版）

前置条件：向量图像索引中已存在 5 张预置图像，文件名分别为 architecture.png、flowchart.jpg、logo.svg、screenshot.png、chart.jpg，各自内容与文件名语义一致；全部图像已完成 CLIP 编码并写入索引。准备阶段确认 architecture.png 的向量最贴近"数据库表结构的架构图"语义。

输入：调用文本检索图像接口，传入 query_text 为"数据库表结构的架构图"、top_k 为 3；接受向量索引返回的相似度评分。

预期输出：返回恰好 3 个结果，按 similarity_score 降序排列；architecture.png 排在首位，其相似度显著高于第二名；每个结果对象包含 image_path 与 similarity_score 字段，便于下游渲染。

验证方法：第一步断言结果长度为 3；第二步断言评分严格非增；第三步断言 architecture.png 出现在结果中且位于首位；第四步断言首位相似度大于 0.7（阈值级校验），确认跨模态检索语义有效而非随机命中；第五步换用另一段描述词再次检索，验证结果的合理漂移。

### TC-CLIP-004-master: 图像搜索图像 — 以图搜图（完整版）

前置条件：图像索引包含 architecture.png，其像素内容为特定架构图形状；另准备一张 query_image.png，其内容与 architecture.png 高度相似（如轻微缩放或裁剪同一图形的变体），但文件名不同。

输入：调用图像检索图像接口，传入 query_image 指向 query_image.png；以架构图图像作为查询图，找出索引中最相似的图像。

预期输出：architecture.png 成为最高相似度结果，相似度评分高于 0.85；结果排序稳定，第一名不随索引顺序波动；返回结果同样携带 image_path 与评分。

验证方法：第一步断言评分最高的结果为 architecture.png；第二步断言其相似度大于 0.85；第三步执行多次检索断言排序一致，排除随机性；第四步换一张与索引完全无关的查询图，确认首名会退化为较低的相似度，验证评分区分度。

### TC-CLIP-005-master: 模型未加载（完整版）

前置条件：通过测试钩子模拟 CLIP 模型文件缺失状态，即编码前未调用 load，或加载失败后模型句柄为空；图像与文本编码分支均处于无模型可用状态。

输入：分别调用 encode_image 与 encode_text，传入合法测试数据；在模型未加载的前提下触发编码路径。

预期输出：两次调用均返回结构化错误对象，error_code 为 ERR-MOD-001；message 包含"CLIP model not loaded"的可检索文案；函数不抛出未封装异常，调用方可统一按错误对象处理。

验证方法：第一步分别对两个接口断言 error_code 为 ERR-MOD-001；第二步对 message 做子串匹配确认文案；第三步验证调用方预期行为——此错误可被 cross_modal 层捕获并触发降级，因此额外断言错误可被特定异常类型识别；第四步在正常加载模型后重跑，确认恢复到成功路径。

### TC-CLIP-006-master: 图像文件不存在（完整版）

前置条件：test_data 目录确认不存在名为 nonexistent.png 的文件；图像加载层在读到不存在的路径时应返回明确的文件错误。

输入：调用 encode_image，传入 image_path 为"nonexistent.png"；路径指向不存在的文件。

预期输出：函数返回错误对象，error_code 为 ERR-MOD-002 或等价的文件相关错误包装；message 中指明文件缺失；函数不崩溃，调用方继续持有流程控制权。

验证方法：第一步断言返回错误对象而非异常逃逸；第二步断言 error_code 匹配约定的文件错误码；第三步确认日志中记录了缺失路径，便于诊断；第四步验证错误对象可序列化为 JSON，保证 MCP 管道可传递。

### TC-CLIP-007-master: 无效图像格式（完整版）

前置条件：创建一个内容为随机字节的 corrupt.jpg 文件，其扩展名为合法图像扩展但内部不是有效图像流；图像解码层应识别出解码失败。

输入：调用 encode_image 传入指向 corrupt.jpg 的路径；触发解码失败分支。

预期输出：返回错误对象，error_code 为 ERR-MOD-002；message 包含"unsupported image format"；不带有效的嵌入向量返回，调用方不会拿到伪造向量。

验证方法：第一步断言 error_code；第二步对 message 做子串匹配；第三步断言返回对象中 embedding 字段为空或缺失，确认无伪造数据；第四步将随机字节文件改为 .png 扩展再验证同样被拒，排除扩展名误判。

### TC-CLIP-008-master: 图像过大（完整版）

前置条件：生成一张 8192×8192 分辨率、文件超过 20MB 的大图；图像加载层具备按分辨率与文件大小的双重限制检查。

输入：调用 encode_image 传入大图路径；触发尺寸上限检查分支。

预期输出：函数返回错误对象，error_code 为 ERR-MOD-003；message 包含"image too large"；函数在解码前即拒绝，避免耗尽内存；调用前内存占用保持平稳。

验证方法：第一步断言 error_code 为 ERR-MOD-003；第二步确认 message 文案；第三步在调用前后记录进程内存，断言峰值增长在限定范围内，证明大图未真正载入解码；第四步换一张恰在边界内的图验证上限判定准确，避免误伤合法图像。

### TC-CLIP-009-master: CPU Fallback（完整版）

前置条件：测试环境将推理设备强制设为 CPU，模拟无 GPU 环境；模型前向在 CPU 分支运行但逻辑等价。

输入：调用 encode_image 传入一张正常图像；在 CPU 设备上完成编码。

预期输出：返回正确的 512 维归一化向量；编码耗时较 GPU 更长但结果数值正确；无显存相关的异常抛出；结果与 GPU 环境历史结果在精度容差内一致。

验证方法：第一步断言返回 shape 与范数；第二步断言调用成功未报 CUDA 相关错误；第三步以可接受的精度容差将 CPU 结果与已知的参考向量比对，偏差在阈值内即代表正确；第四步至少执行一次完整调用确认 CPU 路径稳定可重复，覆盖 fallback 分支。

### TC-CLIP-010-master: 空文本编码（完整版）

前置条件：文本编码层对空字符串有既有界定策略，可能是校验拒绝或返回零向量；记录调用前接口行为以便断言。

输入：调用 encode_text，传入 text 为空字符串""；触发空文本分支。

预期输出：依实现存在两种合法行为：返回 ERR-VAL-001 校验错误，或返回一个全零向量并附带空文本警告；无论何种行为，都不会返回基于无意义的 token 产生的随机向量，也不会抛出未处理异常。

验证方法：第一步捕获返回类型判别是错误还是向量；第二步若是错误，断言 error_code 为 ERR-VAL-001 且 message 可读；第三步若是向量，断言其全为零向量并检查警告字段是否存在空文本标识；第四步验证调用方能够区分两种行为从而正确决策。

### TC-CLIP-011-master: 批量编码（完整版）

前置条件：准备 10 张不同内容的图像文件；批量接口支持将图像一次送入模型进行矩阵计算。

输入：调用批量编码接口，传入 10 个图像路径组成的列表；进入 batch 推理路径。

预期输出：返回 shape 为 (10, 512) 的嵌入矩阵，dtype 为 float32；每个 512 维行向量均归一化；第 i 行向量与单独编码第 i 张图的结果在容差内一致，证明批量与单张等价。

验证方法：第一步断言返回矩阵的 shape 为 (10,512)；第二步对每一行计算 L2 范数断言约等于 1；第三步随机抽两行，分别与对应单图编码结果比对，断言逐元素一致；第四步改变 batch 内图像顺序，断言结果行跟随位置正确切换，排除排序错乱。

### TC-CLIP-012-master: 缓存命中（完整版）

前置条件：CLIPRetriever 已通过一次完整调用完成了对 test.png 的编码，结果进入内部缓存；缓存表记录该相对路径与对应向量的映射。准备阶段记录缓存命中前的状态。

输入：再次调用 encode_image 传入相同路径 test.png；此时应走缓存短路，不重新加载图像文件。

预期输出：返回与首次一致的缓存向量；图像加载函数（Pillow 的 open）不被再次调用，验证方式为监控文件读取调用次数；调用耗时显著低于首次（毫秒级），证明命中缓存。

验证方法：第一步断言返回向量与缓存记录一致；第二步对文件打开调用数打桩计数，断言调用数为零；第三步记录两次调用的耗时差，断言缓存调用明显更快；第四步修改缓存键（路径变化）后重调，确认触发重新加载，验证缓存失效逻辑。

## A3. whisper_transcriber.py 模块四段式展开

### TC-WHIS-001-master: 中文音频转录 — 正常路径（完整版）

前置条件：Whisper tiny 模型已加载并可对中文执行转录；测试准备一段 5 秒、16kHz、单声道 WAV 音频，其波形由确定性合成而来并附已知朗读内容"今天我们需要讨论一下系统架构"；准备阶段记录音频的采样率与时长。

输入：调用转录接口，传入 audio_path 指向 chinese_speech.wav；走完整的中文语音识别流水线。

预期输出：返回 Transcript 对象，text 字段包含"系统架构"等关键内容片段；language 为 zh；confidence 大于 0.7，表示模型对该段识别有较高把握；对象附带开始与结束时间戳信息，便于对齐。

验证方法：第一步断言 Transcript 对象 text 中含有关键词"系统架构"（子串匹配或相似度匹配）；第二步断言 language 等于 zh；第三步断言 confidence 大于 0.7；第四步执行二次转录，断言两次文本基本一致，验证不稳定模型下结果的确定性趋势。

### TC-WHIS-002-master: 英文音频转录（完整版）

前置条件：Whisper 语言检测支持英文自动识别；测试准备一段 3 秒英文 WAV，内容"let's deploy the new version"；音频为合成或清洗后的标准美式发音。

输入：调用转录接口传入 english_speech.wav；交由 Whisper 自动检测语种并输出转录。

预期输出：text 字段包含关键词 deploy；language 为 en；confidence 正常水平；首字时间戳与音频起始大致对齐。

验证方法：第一步断言 text 含 deploy 或同义变体；第二步断言 language 为 en；第三步断言 confidence 高于合理阈值且文本不包含系统性重复词；第四步将 transcription 与预录文本做归一化比对，断言关键动词短语一致。

### TC-WHIS-003-master: 转录并嵌入（完整版）

前置条件：转录流水线在 Whisper 之后串联 all-MiniLM-L6-v2 文本嵌入器；测试提供一段简短清晰的 WAV；准备阶段确认文本嵌入接口可直接对转写文本产出 384 维向量。

输入：调用转录加嵌入的复合接口，传入 speech.wav；接口先完成 Whisper 转录，再对转录文本调用 all-MiniLM 产出语义向量。

预期输出：Transcript 对象同时携带 text 字段与一个 shape 为 (384,) 的嵌入向量；向量已归一化；嵌入的语义与文本关键词一致。

验证方法：第一步断言 Transcript 对象含 text 且非空；第二步断言嵌入向量 shape 为 (384,) 且 dtype 合理；第三步计算向量范数断言约等于 1；第四步将本嵌入与文本参考向量的余弦值与无关节点的对比，断言语义上有关联文本得分更高，证明嵌入可信。

### TC-WHIS-004-master: 纯静音音频（完整版）

前置条件：构造一个 5 秒全零采样的 WAV 文件，即 silence.wav；Whisper 对该纯静音输入应识别出无语音内容。

输入：调用转录接口传入 silence.wav；音频不携带任何言语信号。

预期输出：text 字段为空字符串或极短的空白提示文本；has_background_noise 标志为 false；不抛出错误，返回对象结构完整。

验证方法：第一步断言 text 为空或去除空白后长度极短；第二步断言 has_background_noise 为 false；第三步断言语言检测不强行输出某种语种；第四步检查时间戳信息为空或全部为零，验证无语音段不会被误标成内容。

### TC-WHIS-005-master: 高噪声音频（完整版）

前置条件：构造一段信噪比低于 5dB 的音频，即噪声掩盖语音；生成方式为把干净语音叠加高强度白噪声。

输入：调用转录接口传入 noisy_speech.wav；语音被噪声污染，模型识别置信度下降。

预期输出：text 可能不完整或缺失部分关键词；confidence 低于 0.5；has_background_noise 为 true；转录错误率上升是可预见的合理结果。

验证方法：第一步断言 confidence 小于 0.5；第二步断言 has_background_noise 为 true；第三步记录转录结果并确认程序未崩溃，返回对象结构完整可用；第四步将降噪后的同语音重新转录以对照，确认噪声导致的置信度差异确实来自噪声分量。

### TC-WHIS-006-master: 模型未加载（完整版）

前置条件：通过测试钩子令 Whisper 模型句柄为空或加载失败；转录路径在无模型状态下被调用。

输入：传入任意合法 WAV 路径调用转录；无模型可用时触发错误分支。

预期输出：返回错误对象，error_code 为 ERR-MOD-004；message 包含"Whisper model not loaded"文案；函数不崩溃，错误可被上层捕获并触发降级策略。

验证方法：第一步断言 error_code 为 ERR-MOD-004；第二步对 message 匹配子串；第三步确认错误对象可 JSON 序列化以便 MCP 传递；第四步演示该错误能触发 cross_modal 的文本-only 降级路径，完成上下游验证。

### TC-WHIS-007-master: 不支持格式（完整版）

前置条件：系统原生支持 WAV 解码，其余如 OGG、MP3 等依赖额外解码器而默认不支持；准备一个 OGG 文件。

输入：调用转录接口传入 speech.ogg；音频编码不受支持。

预期输出：返回错误对象，error_code 为 ERR-MOD-005；message 包含"unsupported audio format"；不会误判为静音或产生空转录。

验证方法：第一步断言错误码；第二步匹配 message 文案；第三步确认日志记录实际扩展名便于诊断；第四步换 MP3 再测，确认同样被拒，验证解码白名单的收敛性。

### TC-WHIS-008-master: 音频超长（完整版）

前置条件：系统对单段音频时长上限设为 30 分钟；准备一段模拟 45 分钟的音频元数据（可构造时长头而非真实播放）。

输入：调用转录接口传入 long_speech.wav，其声明时长 45 分钟超过上限；触发时长校验。

预期输出：返回错误对象，error_code 为 ERR-MOD-006；message 包含"audio duration exceeds limit (30 minutes)"；函数在加载完整样点前即拒绝，避免内存浪费。

验证方法：第一步断言错误码；第二步匹配消息文案中"30 minutes"字面；第三步在调用前后记录内存，断言峰值无显著增长，证明未真正载入超长音频；第四步构造恰为 30 分钟的边界音频，断言其正常通过，验证上限判定精确。

### TC-WHIS-009-master: 空音频文件（完整版）

前置条件：创建一个 0 字节的 empty.wav 文件；解码层对空文件的处理应优雅。

输入：调用转录接口传入 empty.wav；触发空文件读取分支。

预期输出：返回明确的错误而非程序崩溃；错误信息可指出文件为空或无法读取；函数不向调用方抛出未捕获异常。

验证方法：第一步捕获返回值，断言为错误对象形态；第二步确认 message 说明文件为空；第三步确认进程存活无 traceback 泄漏；第四步在同一进程内再处理一个正常文件，证明空文件失败不影响后续调用。

### TC-WHIS-010-master: 音频采样率转换（完整版）

前置条件：准备一段 48kHz 采样率的 WAV 音频，内容与某 16kHz 对照音频完全一致；系统应自动将输入降采样至 Whisper 所需的 16kHz。

输入：调用转录接口传入 48kHz_speech.wav；触发采样率适配逻辑。

预期输出：音频在送入模型前被自动重采样至 16kHz；转录结果的内容与 16kHz 原版一致；无速率不匹配的错误抛出；时间戳保持正确映射到原始采样时钟。

验证方法：第一步断言转录文本与 16kHz 对照组一致；第二步断言全程无 rate/mismatch 的错误日志；第三步校验时间戳相对原音频的时长不漂移；第四步构造一个 32kHz 与 8kHz 的文件重复验证，覆盖重采样在两种方向上的正确性。

## A4. code_ast.py 模块四段式展开

### TC-AST-001-master: Python 函数解析（完整版）

前置条件：tree-sitter 的 Python grammar 已加载；输入代码为一段简单函数定义，命名与参数清晰，便于断言解析结果。

输入：调用解析接口，language 为 python，code 为单函数实现，函数名 calculate，含两个参数与一条返回语句。

预期输出：AST JSON 包含 FunctionDef 节点，name 为 calculate；参数列表恰为 x 与 y 两个；return 语句节点存在；提取出的 function_signatures 数组包含字符串"calculate(x,y)"。

验证方法：第一步在 AST 中定位所有 FunctionDef 节点，断言仅一个；第二步读取其 name 字段断言为 calculate；第三步遍历参数节点断言为 x、y 且顺序正确；第四步断言 function_signatures 列表包含期望签名；第五步用格式化的 AST JSON 反序列化成功，证明输出结构合法。

### TC-AST-002-master: Python 类解析（完整版）

前置条件：tree-sitter Python grammar 加载完成；输入代码为含初始化方法的类，类属性为字典。

输入：调用解析接口，code 为 DataStore 类的定义，含 __init__ 方法且函数体给 self.data 赋空字典。

预期输出：AST 包含 ClassDef 节点，name 为 DataStore；methods 列表含 __init__；class_names 列表含 DataStore；方法内部语句被正确归入该类作用域。

验证方法：第一步定位 ClassDef 节点断言 name；第二步断言 class_names 含 DataStore；第三步断言方法列表含 __init__；第四步检查 __init__ 内是否识别到 self.data 赋值，验证类作用域嵌套解析正确；第五步对含继承的类定义再测一次，确认基类信息同样被抽取。

### TC-AST-003-master: JavaScript 函数解析（完整版）

前置条件：tree-sitter 的 JavaScript grammar 已加载；输入为一段函数声明式 JS 代码。

输入：调用解析接口，language 为 javascript，code 为对 url 参数调用 api.get 并返回结果的函数。

预期输出：AST 正确解析 JS 语法；function_signatures 包含"fetch(url)"；函数体内调用表达式被识别，可提取出依赖 api 对象的调用痕迹。

验证方法：第一步断言 AST 无语法错误节点；第二步断言 function_signatures 包含期望签名；第三步检查函数体内是否识别出对 api.get 的调用；第四步换用箭头函数语法再验证，确认两种函数声明形态都被支持，扩大分支覆盖。

### TC-AST-004-master: Go 函数解析（完整版）

前置条件：tree-sitter 的 Go grammar 已加载；输入为一段含 main 函数的 Go 代码，含 fmt.Println 调用。

输入：调用解析接口，language 为 go，code 为 main 函数体调用 fmt.Println 输出 hello。

预期输出：AST 正确解析 Go 语法；function_signatures 包含"main()"；包声明与导入段被识别；函数体内调用被捕获。

验证方法：第一步断言 no 语法错误节点；第二步断言 function_signatures 含 main()；第三步检查已识别 fmt 包导入与 Println 调用；第四步构造一个含多个函数与类型声明的 Go 文件，断言所有函数签名都被抽取，验证多符号解析的完整性。

### TC-AST-005-master: 语法错误（完整版）

前置条件：tree-sitter Python grammar 就绪；输入为一处括号不匹配的定义，制造必然的语法错误节点。

输入：调用解析接口，language 为 python，code 为"def broken(:"这一不完整定义；触发语法错误识别。

预期输出：返回错误对象，error_code 为 ERR-MOD-008；message 同时包含行号与"syntax error"字样；明确指出出错位置所在行，便于定位。

验证方法：第一步断言 error_code 为 ERR-MOD-008；第二步对 message 匹配"syntax error"；第三步从 message 中解析出行号并断言其等于输入中出错的真实行号；第四步确认返回错误不影响同一 grammar 后续正常解析调用的复用。

### TC-AST-006-master: 语法错误 — 部分恢复（完整版）

前置条件：输入代码为两段：前段合法函数 valid，后段含语法错误的 broken；tree-sitter 具备错误恢复能力，能保留合法部分。

输入：调用解析接口解析该混合代码；期望返回部分 AST。

预期输出：返回 partial AST，保留 valid 函数的完整解析结果；附带 warning 指出第 3 行的语法错误；broken 段被标记为 error 节点而非丢弃整个文件。

验证方法：第一步在 partial AST 中定位 valid 函数，断言其被完整保留；第二步断言 warning 列表含第 N 行的语法错误说明；第三步断言 error 节点存在而未导致整个解析返回空；第四步仍能提取 valid 的 function_signatures，证明部分恢复有效。

### TC-AST-007-master: 不支持语言（完整版）

前置条件：当前支持的 grammar 集合不包含 haskell；解析器遇到未知语言应降级而非报错。

输入：调用解析接口，language 为 haskell，code 为一段合法的 haskell 表达式；触发降级分支。

预期输出：不进行 AST 解析；返回 text_only_mode 为 true 的对象；内容改为走纯文本嵌入管道；不抛出不支持语言的异常。

验证方法：第一步断言返回对象 text_only_mode 为 true；第二步断言 function_signatures 为空或缺失；第三步确认调用方收到明确降级标记从而改走纯文本嵌入；第四步以同样方式测试其他未支持语言，验证降级的普遍适用性而不局限于 haskell。

### TC-AST-008-master: 代码超长（完整版）

前置条件：系统设定代码长度上限为 5000 字符；构造一段 6000 字符的 Python 代码，其尾部含关键定义，用于验证截断。

输入：调用解析接口传入该 6000 字符代码；触发超长截断逻辑。

预期输出：代码被截断至 5000 字符并附加截断标记；AST 解析在截断处可能不完整，但不抛出致命错误；返回带 warning 说明截断发生与原始长度。

验证方法：第一步断言接收到的内容长度不超过 5000；第二步确认截断标记存在于返回内容尾部；第三步断言 warning 说明截断；第四步确认在多行注释或字符串中截断时，解析仍能容错地返回可用结果而非崩溃，覆盖截断位置影响解析的边界。

### TC-AST-009-master: 代码结构向量化（完整版）

前置条件：结构编码器已加载，能对 AST 结构产出 384 维向量；准备两组对照代码：一组为同名不同实现的函数，一组为完全不同的函数。

输入：分别解析并编码这三段代码；得到各自的结构向量并计算两两距离。

预期输出：返回 384 维结构向量；同名不同实现的两函数距离（结构化谱系相近）明显小于其与完全无关函数之间的距离；结构向量区别于纯文本向量，可通过距离比较证实语义与结构的分野。

验证方法：第一步断言向量 shape 为 384；第二步计算同名不同实现两向量的余弦或欧氏距离 d1；第三步计算与无关函数距离 d2；第四步断言 d1 明显小于 d2，证明结构向量编码能反映代码结构亲缘性而非退化为文本哈希；第五步断言该距离度量用于检索时能让结构近似的代码排前。

### TC-AST-010-master: 危险代码检测（完整版）

前置条件：危险调用规则库包含对 os.system、subprocess、eval 等高危调用的定义；解析器具备危险调用识别能力。

输入：调用解析接口，输入含 os.system('rm -rf /') 的 Python 代码；触发安全标记分支。

预期输出：判定检测到危险调用并返回 security_warning 为 true；AST 仍正常解析，不被拦截；warning 明确指出危险调用类型与所在行；不阻止代码作为记忆被存储，仅做标注。

验证方法：第一步断言 security_warning 为 true；第二步确认 AST 中 os.system 节点仍被保留，证明解析未被破坏；第三步断言 warning 包含 os.system 标识与行号；第四步用一个安全版同样函数对照调用，断言其 security_warning 为 false，验证规则不误报。

## A5. cross_modal.py 模块四段式展开

### TC-CM-001-master: 文本加图像混合检索（完整版）

前置条件：数据库预置 50 条文本记忆与 30 条图像记忆，文本与图像的向量索引均可用；查询词"微服务部署架构"在文本与图像两个模态下都有相关候选。准备阶段记录各模态候选的预期分布。

输入：调用跨模态检索接口，传入 query 为"微服务部署架构"、modalities 为 all、top_k 为 10；接受融合排序返回结果。

预期输出：返回不超过 10 个结果，其中同时含文本类型与图像类型；结果按融合分数降序排列；融合分数由各模态得分按配置权重归一化后合成。

验证方法：第一步断言结果数不超过 10；第二步断言结果中至少出现一种文本类型与一种图像类型，证明多模态已融合；第三步断言分数非增；第四步比对融合分数与单一模态得分的组成，验证权重归一化正确；第五步调整相关度使文本或图像各占优，确认排序随模态强度翻转变换，验证融合对内容变化的敏感性。

### TC-CM-002-master: CLIP 不可用降级（完整版）

前置条件：通过 mock 令 CLIPRetriever 的搜索接口抛出 ERR-MOD-001；文本检索与 FTS5 保持可用；跨模态层应识别 CLIP 故障并降级。

输入：以 modalities 为 all 调用跨模态检索；查询词对文本有相关候选。

预期输出：仅返回文本结果；Whisper 音频路径同样未被启用；降级模式被显式标记，调用方可感知当前处于纯文本模式；不产生错误打断调用。

验证方法：第一步断言返回中只有文本类型结果；第二步断言返回携带降级标记；第三步断言 Whisper 模型完全未被调用（可通过 mock 计数器验证）；第四步断言原先依赖 CLIP 的图像结果在恢复 CLIP 后重新出现，验证降级-恢复闭环。

### TC-CM-003-master: 权重配置（完整版）

前置条件：配置 fusion 权重为文本 0.3、图像 0.7；查询词既能在文本命中也能在图像命中，其中图像命中同一语义的图像向量，使权重差异影响排序。

输入：调用跨模态检索，query 为"架构图"，modalities 为 all，top_k 覆盖两类结果；图像权重更高的配置下图像应前置。

预期输出：图像类型结果排在文本类型结果之前；图像得分经 0.7 加权后明显超过文本的 0.3 加权；排序可由权重计算复现。

验证方法：第一步断言结果序列中图像类型位于文本类型之前；第二步用配置权重对两类原始得分加权复核排名，断言与实测排序一致；第三步临时将权重对调上传，断言此时文本前移，证明权重是排序的支配因素；第四步核对归一化后权重之和等于 1，避免排序偏差。

### TC-CM-004-master: 仅图像模态（完整版）

前置条件：数据库同时含文本与图像记忆；图像向量索引可用；查询词对两种模态都有候选。

输入：调用跨模态检索，modalities 设为 image；强制只检索图像模态。

预期输出：返回结果全部为图像类型；文本记忆不被召回；文本检索路径在此模式下不被执行（可观察调用计数）；top_k 语义仅作用于图像候选。

验证方法：第一步断言所有返回结果类型为 image；第二步断言调用计数显示文本检索接口未被触发；第三步换 modalities 为 text 验证对偶行为；第四步以 image 模式检索一个只有文本候选的查询，断言返回空而非错误，验证模式的收敛语义。

### TC-CM-005-master: 空结果（完整版）

前置条件：查询词"xyzabc1234567890 不存在的内容"在任一模态索引中均无匹配；各检索后端返回空候选。

输入：以任何 modalities 组合调用跨模态检索传入该查询；触发全空结果分支。

预期输出：返回空数组而非错误对象；调用方可以区分"查无"与"系统错误"；不记录任何错误级日志，仅为正常空命中。

验证方法：第一步断言返回为空数组；第二步断言返回对象形态成功标志而非 error；第三步在日志中确认无 error 级记录；第四步在同一进程内随后执行一次有结果检索，确认系统状态未受空命中影响。

### TC-CM-006-master: 模态路由（完整版）

前置条件：路由规则能基于查询语言特征判断主模态；输入为纯中文文本查询；文本检索路径权重被设定为主路径。

输入：调用跨模态检索，query 为纯中文描述；触发路由判断将 text 作为主检索路径，图像与音频作辅助。

预期输出：路由判其为 text 主路径；文本检索优先执行并贡献主干候选；图像与音频作为辅助补充，不喧宾夺主；路由决策可通过配置开关强制改变以便测试。

验证方法：第一步断言路由标记为 text；第二步断言文本检索被优先调用；第三步验证返回结果以文本为主、多媒体为辅；第四步通过强制路由设置把同查询改为 image 主路径，断言排序随主路径变化，验证路由可控可测。

### TC-CM-007-master: 所有后端不可用（完整版）

前置条件：通过 mock 同时令 CLIP、Whisper 与 sqlite-vec 处于不可用；仅 FTS5 全文索引可用；这是深度降级的最终分支。

输入：以 any 模态调用跨模态检索传入任意查询；所有向量与多媒体能力均不可用。

预期输出：降级为 FTS5 纯文本搜索，作为最后防线返回文本结果；携带深降级标记指明当前仅文本全文模式；整体调用不抛错，调用方仍可获得有意义的文本候选项。

验证方法：第一步断言返回结果为纯文本且携带深降级标记；第二步断言除 FTS5 外其余检索接口零调用（通过 mock 计数）；第三步断言结果确实来自全文匹配，验证降级并非返回空；第四步逐步恢复各后端，验证降级层级可逐级回退到完整多模态。

### TC-CM-008-master: 融合去重（完整版）

前置条件：构造一条同时被文本检索与图像检索命中的记忆（同一底层记录出现在两种模态结果中）；两处得分不同。

输入：以 all 模态执行跨模态检索触发同时命中；调用融合去重逻辑。

预期输出：去重后结果中该记忆仅出现一次；其 fusion_score 取 max(text_score, image_score)；无重复条目占用 top_k 名额；其余唯一结果排序不受干扰。

验证方法：第一步断言结果中该记忆 id 只出现一次；第二步读取其 fusion_score 断言等于两得分中的较大者；第三步断言结果总数未被重复条目拉低有效条数；第四步统计结果 id 的唯一性，确认全列表无重复，保证融合正确性与输出纯净度。

### TC-LLM-001-master: DeepSeek 正常调用（完整版）

前置条件：环境变量 DEEPSEEK_API_KEY 已设置；DeepSeek provider 以 mock 替换，其响应用固定结构返回内容字符串 ok；请求路径不经真实网络。

输入：调用 LLMClient 的对话接口，messages 传入单条用户消息"hello"；不附加额外参数，走默认生成配置。

预期输出：函数返回字符串 ok，与 mock provider 预设响应一致；调用过程被日志记录且不含 API Key 明文；耗时符合 mock 预期（毫秒级）。

验证方法：第一步断言返回值为 ok；第二步检索日志确认请求与响应被记录且无密钥泄露；第三步断言 provider 收到的 messages 结构与原输入一致；第四步断言错误计数为零，证明正常路径未触发任何重试或降级分支。

### TC-LLM-002-master: DeepSeek 超时 — DashScope 降级（完整版）

前置条件：DeepSeek mock 配置为延迟三十秒后超时失败；DashScope mock 配置为立即返回成功；降级链处于使能状态。

输入：调用对话接口传入与常规一致的 messages；在 DeepSeek 超时后应自动切换到 DashScope。

预期输出：先尝试 DeepSeek 并遭遇超时；随后自动切换至 DashScope 并成功返回；函数在可接受的总耗时内返回结果，不因超时无限等待；日志记录一次降级事件。

验证方法：第一步断言最终返回结果来自 DashScope 预设响应；第二步断言总耗时明显小于两次串行超时之和（因为超时被拦截后即切换）；第三步在日志检索降级标记与所选 fallback 名称；第四步断言并无致命异常逃逸，验证降级对调用方透明。

### TC-LLM-003-master: 所有 Provider 不可用（完整版）

前置条件：DeepSeek 与 DashScope 两个 provider 均被 mock 为抛错；降级链全部失败；调用方的降级回调已就绪。

输入：调用对话接口；全部 provider 依次失败。

预期输出：函数返回 None 而非抛出异常；调用方据此执行自己的降级；日志记录所有 provider 失败的顺序与原因；不向进程日志泄露密钥。

验证方法：第一步断言返回值为 None；第二步断言无异常逃逸；第三步检索日志确认 DeepSeek 与 DashScope 的失败均被记录，且标记顺序符合配置优先级；第四步在调用方层捕获 None 并执行规则降级，验证上层能正确处理最终失败。

### TC-LLM-004-master: 健康检查（完整版）

前置条件：两个 provider 的健康检查 mock 均返回健康状态；健康检查接口独立可调用，不消耗 token。

输入：调用 health 接口；遍历所有已注册 provider 的状态。

预期输出：返回字典含 deepseek 与 dashscope 两个键，值均为 healthy；即使个别 provider 异常，健康检查也以可读状态而非抛错返回。

验证方法：第一步断言返回键集合恰为两个配置 provider 名；第二步断言两个值均为 healthy；第三步将 DashScope mock 改为 down 再测，断言字典中 dashscope 值为 unhealthy，验证健康检查能真实反映 provider 状态。

### TC-LLM-005-master: 重试策略（完整版）

前置条件：DeepSeek mock 第一次调用返回 HTTP 503，第二次返回成功；重试机制配置重试前等待一秒。

输入：调用对话接口；第一次失败后应触发一次性重试。

预期输出：第一次调用返回 503 后按策略等待一秒；随后重试并成功返回正确结果；调用总次数为二；日志记录一次 retry 事件包含原因码 503。

验证方法：第一步断言最终返回正确结果；第二步汇总 provider 被调用次数断言为二；第三步断言两次调用间隔约等于一秒（含容差）；第四步在日志检索 retry 事件确认重试由 503 触发，覆盖重试分支。

### TC-LLM-006-master: 速率限制（完整版）

前置条件：provider mock 在短时间窗口内对超限调用返回 rate limit 错误并携带 retry-after 响应头；客户端配置可处理该头。

输入：在短时间内连续发起超过频率限制的多次调用；触发限流分支。

预期输出：对超限调用返回显式的 rate limit 错误；client 解析并处理 retry-after 响应头（记录或用于计算等待）；后续调用在窗口内被合理节流而非无限重试。

验证方法：第一步断言超限调用返回限流错误且可识别；第二步断言 retry-after 值被正确解析进返回元数据；第三步断言不会在同一秒内无限发起重试（通过调用计数上限）；第四步断言健康检查在限流期间仍可用，验证限流不影响可观测性接口。

### TC-LLM-007-master: Token 计数（完整版）

前置条件：token 估算器使用与 provider 一致的统计方式；已实现按字符与词素粗略估算。

输入：传入长度中等的 messages 数组；调用 token 估算接口。

预期输出：返回非负整数的估算 token 数；结果对相同输入可复现；估算值在合理范围内（不因字符串异常而为零或巨大）。

验证方法：第一步断言返回为整数且大于零；第二步对相同输入两次计算断言一致；第三步将输入长度翻倍，断言估算值随之近似翻倍，验证估算器对输入规模的敏感性；第四步对空消息断言返回合理小值或零而不崩溃。

### TC-LLM-008-master: API Key 脱敏（完整版）

前置条件：LLMClient 使用配置中的真实或测试 API Key 初始化；日志收集器捕获该 Client 的任何输出；检索功能开启全文检索日志。

输入：执行若干次真实调用与错误场景，制造包含请求上下文与异常栈的多种日志；随后检索日志中的 Key 形态。

预期输出：日志中任何位置 API Key 均显示为 sk-*** 形式而非完整明文；异常堆栈与请求头中不泄漏密钥；脱敏在日志写入点统一执行。

验证方法：第一步以脚本扫描全部日志文本，断言不存在任何超过脱敏形态的连续密钥字符；第二步定位所有包含 sk- 的片段，断言其均为脱敏形态；第三步故意触发一次含 Authorization 头快照的错误，确认请求头也被脱敏；第四步将脱敏函数单测覆盖到边界（空键、短键），保证脱敏不崩溃。

## A9. 集成测试四段式展开

### TC-INT-001-master: 完整记忆生命周期（完整版）

前置条件：集成测试库初始化完毕，全部模块可协同；测试以独立实体写入开始。

输入：按序执行八个步骤：创建文本记忆并捕获 id，召回验证可检索，更新内容，验证内容已变，软删除，验证 state 为 EXPIRED，硬删除，验证物理删除。

预期输出：每个步骤返回预期结果；创建后召回命中；更新后内容变更生效；软删除后 state 变 EXPIRED 仍可读；硬删除后主键查询为零；全程无未处理异常。

验证方法：第一步在创建后执行召回断言命中；第二步执行更新后读取断言 content 已切换；第三步软删除后断言 state 为 EXPIRED；第四步硬删除后断言行数零；第五步在关键节点断言 audit_trail 分别记录了 create、update、soft_delete、permanent_delete，验证全生命周期皆有审计。

### TC-INT-002-master: 图像记忆完整生命周期（完整版）

前置条件：CLIP 可用或 mock 注入确定向量；图像索引与主表状态干净；准备一个代表架构图概念的 PNG。

输入：执行创建图像记忆，随后以描述性文本做跨模态搜索验证可检索，再按 uuid 召回，最后执行遗忘。

预期输出：create_image 返回 status stored 与 id；跨模态搜索能从文本召回该图像；按 uuid 召回返回完整图像记录；遗忘后索引与主表同步清理。

验证方法：第一步断言 create_image 成功；第二步以相关描述文本搜索断言图像 id 在结果中且得分高于无关图像；第三步按 uuid 召回断言记录字段完整；第四步遗忘后断言主表与向量索引均无该 id，验证多表一致清理。

### TC-INT-003-master: 音频记忆完整生命周期（完整版）

前置条件：Whisper 可用或 mock 返回固定转录；音频文件为短促清晰片段；转录流水线完整可用。

输入：执行创建音频记忆，验证转录文本正确，再以转录关键词搜索，最后遗忘。

预期输出：create_audio 返回转录文本且内容准确；以关键词搜索能召回；遗忘后音频对应记录被清理；转录与嵌入均被持久化。

验证方法：第一步断言转录文本与预期关键词一致；第二步以关键词搜索断言召回该音频记忆；第三步断言转录文本与 384 维嵌入均被写入持久层；第四步遗忘后断言相关记录与向量均被删除，验证音频记忆全生命周期。

### TC-INT-004-master: L3 整合端到端（完整版）

前置条件：集成库写入计数归零以便精确触发；LLM mock 返回固定摘要；准备 100 条含 5 组相似内容的记忆。

输入：创建第一条至第九十九条不触发扫描的记忆，第一百条触发 L3；随后查询 MERGED 记忆与原记忆状态。

预期输出：第一百条写入后触发整合，生成 MERGED 记忆；原相似组记忆 state 更新为 WARM；计数重置；整合摘要与 mock 一致。

验证方法：第一步断言第一百次写入触发 L3 扫描（通过日志或 mock 计数）；第二步断言 MERGED 记忆存在且摘要与 mock 一致；第三步断言被整合的原记忆 state 为 WARM 且 merged_from 指向新 id；第四步断言计数重置，验证端到端整合不损坏后续计数。

### TC-INT-005-master: L4 概念端到端（完整版）

前置条件：为实体写入 30 条高度相似向量记忆，聚类规模达阈值；LLM mock 返回固定概念名。

输入：索引完成后触发 L4 扫描；对聚类产出概念节点。

预期输出：概念节点表新增记录；concept_name 为可读短语；描述非空；概念与聚类记忆建立关联。

验证方法：第一步断言概念表有新增；第二步断言名称与描述非空；第三步断言关联的主键集合覆盖聚类中超过阈值数量的记忆；第四步重复扫描一次断言不生成重复概念（幂等），验证概念层稳定性。

### TC-INT-006-master: L5 蒸馏端到端（完整版）

前置条件：为实体写入 60 条 episodic decision 记忆，outcome 呈可归纳模式；样本量满足阈值。

输入：触发 L5 扫描；对过程样本蒸馏出程序记忆。

预期输出：程序记忆表新增；pattern/condition/action 非空；supporting_episodes 大于等于 50；程序记忆与样本可追溯。

验证方法：第一步断言程序记忆表新增；第二步断言三核心字段非空；第三步断言支撑样本数达标；第四步抽样验证 condition 是样本共同条件，证明蒸馏有据而非凭空。

### TC-INT-007-master: 跨实体隔离（完整版）

前置条件：agent_A 与 agent_B 两个独立实体，隔离机制默认开启；支持显式共享接口。

输入：agent_A 创建记忆；agent_B 召回应返回空；随后 agent_A 显式共享给 agent_B；agent_B 再次召回应能读取。

预期输出：agent_B 在共享前召回为空；共享后召回能读到该记忆；agent_A 自身仍正常访问；共享关系被持久化。

验证方法：第一步断言 agent_B 初始召回为空；第二步执行显式共享后断言 agent_B 召回含该记忆；第三步断言 agent_A 读取不受影响；第四步查询共享关系表确认持久化，验证隔离由默认并可通过显式授权放宽。

### TC-INT-008-master: 导入导出往返（完整版）

前置条件：集成库含 100 条记忆；导出接口按 JSON Lines 输出；导入接口读取并还原。

输入：导出全部记忆到文件；清空数据库；再从文件导入；随后对比恢复情况。

预期输出：导出文件含 100 条记录，字段完整；清空后库为空；导入后恢复 100 条且内容与导出前一致；往返不丢失字段。

验证方法：第一步断言导出文件行数恰为 100；第二步抽样比对若干条记忆的 content、confidence、tags 与源一致；第三步清空后断言库计数零；第四步导入后断言计数恢复 100 且内容集与导出前完全一致（集合比较），验证往返无损。

### TC-INT-009-master: 并发读写（完整版）

前置条件：数据库 WAL 模式；5 个工作线程与 1 个读取线程就绪；各线程写入独立记忆空间避免主键冲突。

输入：5 个写入线程并发各自创建 20 条记忆，同时 1 个线程持续做召回；运行至所有写入结束。

预期输出：全部 100 条写入成功且 id 无冲突；召回线程全程无异常；总库计数准确为 100（加预置）；无死锁与 BUSY 错误。

验证方法：第一步断言收集到的 id 集合大小为 100 且无重复；第二步断言召回线程零异常；第三步断言库计数与 100 加预置一致；第四步在日志中检索 BUSY 或其他锁冲突关键字断言为零，验证并发稳定性。

### TC-INT-010-master: LLM Fallback 端到端（完整版）

前置条件：DeepSeek 与 DashScope 双 provider 可 mock 启停；L3 整合会在 provider 不可用后触发规则降级。

输入：第一步禁用 DeepSeek 保留 DashScope，触发 L3 断言切换；第二步连 DashScope 也禁用，再触发 L3 断言规则降级。

预期输出：第一段场景由 DashScope 完成整合并产生摘要；第二段场景由规则合并完成整合且不报错；两个阶段的整合记忆都存在，且来源标记可区分 provider 与规则。

验证方法：第一步断言第一段 MERGED 记忆的 source 标记为 dashscope 且摘要为 mock 预设；第二步断言第二段 MERGED 记忆的 source 标记为 rule 且来自规则选择；第三步断言两段均无异常逃逸；第四步恢复全部 provider 再触发确认回到主 provider 路径，完成降级链闭环。

### TC-INT-011-master: WebSocket 事件推送（完整版）

前置条件：MCP server 开启 WebSocket 订阅端点；客户端已建立连接并订阅全部事件。

输入：连接后创建一条记忆，观察事件；随后删除该记忆，再次观察事件。

预期输出：创建后收到 memory.created 事件，载荷含新记忆 id；删除后收到 memory.forgotten 事件含同 id；事件顺序正确且不重复。

验证方法：第一步断言收到 memory.created 且 id 匹配；第二步断言收到 memory.forgotten 且 id 匹配；第三步断言两事件时间戳递增；第四步断言消息格式可被客户端解析为 JSON，验证推送通道健壮。

### TC-INT-012-master: REST API 认证（完整版）

前置条件：REST 网关开启 token 认证；已生成有效 token 与无效 token 各一；/api/v1/memories 端点受保护。

输入：无 token 调用；随后带有效 token 调用；期间也用无效 token 调用一次。

预期输出：无 token 返回 401；无效 token 返回 401 或 403；有效 token 返回 200 及正确数据；错误响应体含可解析的 JSON 错误信息而非纯文本。

验证方法：第一步断言无 token 状态码为 401；第二步断言无效 token 同样 401 或 403；第三步断言有效 token 为 200 且响应体字段正确；第四步断言 401 响应 Content-Type 为 JSON 且含 error 字段，验证统一错误格式。

### TC-INT-013-master: 多模态数据一致性（完整版）

前置条件：图像记忆同时落库主表与向量索引；遗忘逻辑需保持双表一致。

输入：创建图像记忆后检查两表；随后执行图像遗忘再检查两表。

预期输出：创建后主表与 vec_images 均出现记录且关联键一致；遗忘后两表均删除对应行；无孤儿记录。

验证方法：第一步断言创建后两表均有对应记录；第二步断言两表主键关联正确；第三步执行遗忘后断言两表均无该 id 记录；第四步执行一次完整性扫描断言无孤儿向量与孤儿主行，验证一致性约束常驻。

### TC-INT-014-master: 审计日志完整性（完整版）

前置条件：审计层对所有写操作登记；集成库状态干净。

输入：分别执行一次 create、一次 update、一次 delete；随后查询审计表。

预期输出：审计表新增三条记录，operation_type 分别为 create、update、delete；每条均含目标 id、时间戳与操作者上下文；可按操作类型过滤查询。

验证方法：第一步断言 create/update/delete 各一条且类型正确；第二步断言每条含目标 id 与时间戳；第三步断言 target_id 分别对应各操作的真实 id；第四步执行条件过滤查询验证可按类型检索，覆盖审计查询路径。

### TC-INT-015-master: 统计准确性（完整版）

前置条件：集成库计数接口实现聚合查询；准备 50 条记忆写入。

输入：创建 50 条记忆后查统计；随后删除其中 10 条再查统计。

预期输出：首次统计 total 为 50；删除后 total 为 40；统计结果与实际库计数一致；各状态子计数之和等于总数。

验证方法：第一步断言首次 total 为 50；第二步删除后断言 total 为 40；第三步直接执行库级 count 交叉验证统计值一致；第四步断言各状态计数之和等于 total，验证统计口径闭环。
---

# 附录 B: 新增测试用例集

> 说明：本附录新增三十一个测试用例，覆盖并发、安全、性能压力、兼容性与回归五个维度，用例编号分别以 TC-CONC、TC-SEC、TC-PERF、TC-COMPAT、TC-REGR 为前缀。每个用例均采用完整的四段式结构描述，并明确各自的环境依赖、数据规模、阈值门禁与验证手段。

## B1. 并发测试（5 个用例）

### TC-CONC-001: 高并发写入压力 — 五百线程竞争

前置条件：数据库以 WAL 模式打开，锁策略设置为可承受多写；测试使用独立临时库，预置 500 条互不相同的记忆参数并预先去重，确保每条 content 唯一；准备一个计数器用于回收各线程的提交结果；测试在一台具有多核 CPU 的机器上运行，避免单核瓶颈掩盖真实并发表现。

输入：一次性启动 500 个 Python 线程，每个线程执行一次 memory_create 写入各自独占的记忆；所有线程由栅栏同步同时开始，模拟尖峰写入；每条记忆的 entity_id 在 10 个实体间循环分配以制造一定索引竞争。

预期输出：500 条记忆全部成功提交，各获得唯一的 UUIDv7；无任何 SQLITE_BUSY、锁超时或死锁异常；数据库进程全程存活；审计表新增恰 500 条 create 记录且 trace_id 互不相同；写入 P99 延迟保持在 800 毫秒以内。

验证方法：第一步收集全部线程的返回与 memory_id，断言集合大小为 500 且 id 无重复；第二步断言无线程报异常（异常列表为空）；第三步统计库行数增量恰为 500；第四步在日志与错误通道中检索 BUSY、deadlock、lock 关键字断言为零；第五步计算提交 P99 延迟并与阈值比对，确认并发写入具备明确可观测的延迟上界。

### TC-CONC-002: 读写混合并发 — 三读写比例

前置条件：数据库预置 10000 条记忆作为读取底座，内容覆盖常用查询词；测试准备 30 个工作线程，按读百分之七十、写百分之三十的比例分配任务；使用统一时钟记录每次操作耗时。

输入：在 30 秒窗口内持续执行混合操作，其中读取线程对随机关键词发起召回，写入线程创建新的独立记忆；读写并行推进，不人为串行化。

预期输出：读取线程的平均延迟在读写混压下保持稳定，P95 低于 400 毫秒；写入线程全部成功且无死锁；读写两种操作合计吞吐达到每秒 500 次量级；全窗口无未捕获异常。

验证方法：第一步分池记录读写两类操作的延迟分布，断言读 P95 低于阈值；第二步断言写入失败数为零；第三步汇总总操作数与窗口时长，计算吞吐量并断言达标；第四步对读取结果抽样，断言结果集合总是反映最近提交数据而非陈旧快照，验证读一致性未因并发受损。

### TC-CONC-003: 同实体并发写入 — 原子性保证

前置条件：数据库内同一 entity_id 指向一个高竞争实体，众多写入集中于此；记录该实体初始记忆条数。

输入：20 个线程同时以相同 entity_id 与不同 content 各写入记忆，共享同一个实体行；所有写入并发扎堆于同一实体键，最大化行锁竞争强度。

预期输出：20 条写入全部成功；该实体记忆条数精确增加 20；全程无死锁或 PARTIAL 提交；每条记忆都可被独立读取且内容正确无串写。

验证方法：第一步断言 20 个返回全部成功且 id 唯一；第二步统计该实体记忆条数断言比初始多恰 20；第三步逐一读取 20 条记忆，断言 content 与提交参数一一对应；第四步在日志中确认无锁升级异常，验证高竞争同键下的原子提交。

### TC-CONC-004: 并发混型操作 — 创建、召回、遗忘交错

前置条件：数据库预置一定量记忆；测试脚本设计三组操作序列并在组内随机排序，创建、召回、遗忘三类操作交错；准备计数器统计各类操作的执行数与失败数。

输入：30 个线程并发执行随机交错的内存操作，其中创建占比四成、召回占比四成、遗忘占比两成；遗忘的对象从已创建集合中随机挑选，制造并发删除竞争。

预期输出：所有创建成功且记录可达；召回始终返回形态完整的结果，即使目标刚好被并发遗忘也应返回空而非报错；遗忘操作幂等，重复删除返回明确的未找到而不崩溃；总失败数控制在约定的容错范围内。

验证方法：第一步断言创建成功率百分之百；第二步断言召回操作零异常，且对恰好被并发删除的目标返回空数组而非错误；第三步断言遗忘对已删记录重复操作返回 ERR-NF-001 而非崩溃；第四步断言无死锁且最终库状态自洽，验证三类操作用并发交错的正确性。

### TC-CONC-005: 长事务与短事务并发 — 隔离级别

前置条件：数据库事务隔离级别为 READ COMMITTED；准备长事务（含多次写入的批处理）与短事务（单条读取）；日志可观察事务提交顺序。

输入：一个线程启动长事务分三次归档写入记忆，同时多个线程执行单条读取；读取在长事务未提交时发起，验证隔离语义。

预期输出：短事务在长事务提交前读取不到其未落库数据，符合 READ COMMITTED；长事务最终全部提交成功；短事务一致看到已提交状态或回到旧状态，无脏读混入；全程无锁死。

验证方法：第一步断言在长事务提交前的短事务读取不到长事务的中间数据；第二步断言长事务提交后所有短事务可见全部新增；第三步断言短事务返回集合一致非脏读；第四步检查日志确认无锁等待超时，验证隔离级别配置的正确性。

## B2. 安全测试（8 个用例）

### TC-SEC-001: SQL 注入防护 — 内容注入向量

前置条件：测试环境启用数据库层安全策略；构造包含经典注入向量的 content 字符串，如单引号拼接、注释符与条件恒真片段。

输入：调用 memory_create 将含注入片段的 content 写入，再以注入片段作为查询词执行 search；随后尝试用单引号变更 SQL 语义的字符串构造 entity_id。

预期输出：注入载荷被作为普通文本存储与检索，不触发任何 SQL 语义变更；数据库返回正常结果而非错误响应数据泄漏；entity_id 注入同样被参数化处理后失效；日志不含原始 SQL 拼接痕迹。

验证方法：第一步断言含注入载荷的记忆被正常存储且可通过字面量检索；第二步断言对实体进行注入式 entity 查询不返回非法数据集合（结果受实体隔离约束）；第三步断言数据库无因注入引发的异常记录；第四步对多种注入语法迭代执行，断言系统零成功率，证明参数化处理彻底.

### TC-SEC-002: 越权访问防护 — 实体间数据泄露

前置条件：数据库存在 agent_A 与 agent_B 两个实体，各含敏感差异数据；隔离策略默认开启；测试以攻击者视角尝试跨实体访问。

输入：以 agent_B 为上下文反复发起针对 agent_A 记忆 id 的读取、更新、遗忘操作；同时尝试用构造的实体名猜测访问。

预期输出：所有跨实体操作被拒绝，agent_B 无法读取 agent_A 内容；猜测实体名不返回任何数据；越权写如编辑 agent_A 记忆被拒绝；审计表记录越权尝试事件。

验证方法：第一步断言 agent_B 读取 agent_A 的记忆返回错误或被过滤为空；第二步断言对 agent_B 发起的更新 agent_A 记忆操作被拒；第三步断言审计中出现 access_denied 且携带双方实体标记；第四步尝试数百个随机实体名，断言无一能绕过隔离，验证枚举攻击无效。

### TC-SEC-003: 敏感信息脱敏 — token 与密钥日志防泄漏

前置条件：LLMClient 与 REST 网关均使用测试密钥初始化；日志抓取开启；脱敏规则覆盖 API Key、token、会话凭据。

输入：执行多次涉及认证与 LLM 调用的操作，制造含请求头与错误堆栈的日志；随后全文扫描日志检索敏感模式。

预期输出：日志中一切 API Key 与授权头均显示为脱敏掩码；错误堆栈不泄漏明文凭据；日志检索到 sk- 开头的片段全部为星号掩码形态；无明文 token 暴露。

验证方法：第一步以正则扫描日志断言无完整密钥模式出现；第二步断言 Authorization 头中的 token 被替换为掩码；第三步主动触发一次含请求快照的错误，确认快照同样脱敏；第四步将脱敏规则以单测覆盖边界（空键、超短键），保证规则稳健不崩溃。

### TC-SEC-004: 危险工具调用审计 — 高风险操作留痕

前置条件：系统对永久删除、跨实体共享、批量导出等高危操作定义审计级别；审计表可检索。

输入：分别执行一次永久删除、一次跨实体共享、一次批量导出；随后按操作类型查询审计。

预期输出：三类高危操作均产生审计记录；记录含操作者、目标 id、时间戳与操作参数摘要；审计记录不可被普通操作清理；查询可精确筛选三类记录。

验证方法：第一步断言三类操作各产生恰好一条高级别审计记录；第二步断言每条含操作者与目标 id 可追溯；第三步断言普通遗忘操作无法清除高危审计行；第四步执行过滤查询验证可按级别检索，覆盖审计查询路径。

### TC-SEC-005: 上传内容校验 — 恶意文件拒绝

前置条件：图像与音频上传接口具备魔数校验与 MIME 白名单；构造伪装成 PNG 的脚本文件与伪装 WAV 的二进制毒文件。

输入：分别以上传图像与音频的方式提交伪装文件，其内容与真实图像音频不符但扩展名合法。

预期输出：伪装文件被魔数校验识破并拒绝；不产生嵌入向量或转录结果；日志记录 type 为 upload_rejected 的告警；拒绝不导致服务崩溃。

验证方法：第一步断言上传伪装 PNG 返回格式错误且不落库；第二步断言伪装 WAV 同样被拒；第三步断言日志出现 upload_rejected 告警；第四步将文件真实 PNG 重新上传成功，验证校验只拦恶意不误伤合法文件。

### TC-SEC-006: 输入长度与载荷上限 — 拒绝服务防护

前置条件：系统对 content、image_data、audio_data、批量尺寸均设上限；由校验层在业务逻辑前统一实施。

输入：构造超长 content、超大分 image_data、超长音频与超大批次的请求，分批提交。

预期输出：各类超限请求在进入业务前即被校验层拒绝，返回对应的 VAL 或 MOD 错误码；不触发昂贵的模型推理或数据库写放大；服务在超限请求风暴下仍对其他合法请求保持响应。

验证方法：第一步断言各超限请求返回约定错误码；第二步断言拒绝过程未触发嵌入或转录逻辑（mock 计数为零）；第三步在混入合法请求的可比并发下断言合法请求延迟显著低于超限风暴时段，验证防护有效阻断了资源占用。

### TC-SEC-007: WebSocket 订阅鉴权 — 未授权订阅拒绝

前置条件：WebSocket 订阅端点要求鉴权；测试构造未携带凭据、伪造凭据与有效凭据三种连接。

输入：分别以三种身份建立 WebSocket 连接并请求订阅事件。

预期输出：未认证与伪造认证的连接被拒绝或立即断开；有效凭据连接可正常订阅并接收事件；被拒连接不泄露任何业务数据帧。

验证方法：第一步断言未认证连接被拒并收到明确错误帧；第二步断言伪造凭据连接被拒；第三步断言有效连接收到可解析事件；第四步断言被拒通道无任何业务载荷泄漏，验证订阅层鉴权完整性。

### TC-SEC-008: 模糊恶意输入 — 异常鲁棒性

前置条件：启用专用安全模糊器，可生成超长、空值、特殊字符、Unicode 高位平面、畸形 JSON 的请求载荷。

输入：将安全模糊器生成的恶意载荷批量注入全部 MCP 工具与 REST 端点，每类工具至少五十个变体。

预期输出：所有注入被校验层统一拦截或安全处理，无未捕获异常逃逸；无 500 错误泄漏堆栈；服务进程全程存活；数据库状态在模糊后仍一致。

验证方法：第一步断言模糊期全程无 traceback 逃逸到响应体；第二步断言 500 错误数为零；第三步断言进程在模糊后仍可处理正常请求；第四步断言数据库完整性校验通过；第五步将发现的可复现崩溃逐一关联固化到回归集，形成安全回归基线。

## B3. 性能压力测试（8 个用例）

### TC-PERF-101: 万条记忆基线检索延迟

前置条件：数据库预置 10000 条文本记忆，向量与 FTS5 索引均建好；测试预热五轮后采样，避免冷缓存干扰。

输入：连续执行 1000 次 memory_search，查询词随机取自预置内容的常用词；记录每次耗时。

预期输出：检索 P50 低于 50 毫秒；P95 低于 150 毫秒；P99 低于 300 毫秒；每万条记忆下检索延迟满足交互式上限。

验证方法：第一步汇总 1000 次耗时计算 P50/P95/P99；第二步断言三档均低于约定阈值；第三步将预置规模翻倍至两万条再测，确认延迟增长幅度在可接受范围（非爆炸式）；第四步产出耗时直方图存入报告，形成基线档案。

### TC-PERF-102: 十万条检索扩展性

前置条件：数据库预置 100000 条文本记忆，索引完整；测试在独立进程运行避免污染开发库。

输入：对单关键词与复合条件分别执行各 500 次检索；复合条件含 tag 与实体过滤。

预期输出：十万条规模下单关键词检索 P95 低于 300 毫秒；复合过滤检索 P95 低于 500 毫秒；索引未退化为全表扫描；内存占用稳定不随检索次数累积。

验证方法：第一步断言单关键词 P95 达标；第二步断言复合过滤 P95 达标；第三步以查询计划检查断言命中索引而非全表扫描；第四步记录检索前后进程内存断言增长在 20 兆以内，验证无泄漏；第五步与万条基线对比计算扩展系数，验证近线性扩展。

### TC-PERF-103: 百万条写入吞吐

前置条件：数据库无向量索引且仅保留建索引前的裸写入；以百万条为目标规模分批写入。

输入：以每批 1000 条、并发度为 8 的方式持续写入直至累计 1 百万条；记录各批次耗时与总吞吐。

预期输出：总吞吐达到每秒 20000 条以上（无向量计算阶段）；全程无写锁中断；单批 P99 延迟低于 500 毫秒；进度可持续跟踪且中途可中断恢复。

验证方法：第一步断言平均吞吐达标；第二步断言批次间无 BUSY 中断；第三步绘制吞吐随时间曲线断言无显著下降（排除索引膨胀导致写放大失控）；第四步在中途做一次进程重启并续写，断言已写数据完好且计数正确续接。

### TC-PERF-104: 图像批量索引性能

前置条件：准备 1000 张 512 乘 384 的 PNG，编码管线批处理可用；CLIP mock 与真实模型各自预热。

输入：连续批量编码并索引一千张图像，记录总耗时与峰值内存。

预期输出：千张图总耗时低于 300 秒；内存峰值低于 2 GB；吞吐随批次滚动平稳无抖动；索引后检索正确。

验证方法：第一步断言总耗时达标；第二步记录峰值内存断言低于阈值；第三步绘制每百张耗时断言无异常尖峰；第四步完成后抽查检索若干关键词确认正确索引；第五步以真实模型在更小样本上对照，保证 mock 估算与真机偏差可解释。

### TC-PERF-105: 音频批量转录性能

前置条件：准备 500 段 5 秒 WAV，Whisper tiny 与文本嵌入器就绪；批处理串行转录避免单批超时。

输入：连续转录五百段音频并同步做文本嵌入，记录总耗时与逐段耗时分布。

预期输出：总耗时低于 600 秒；单段转录 P95 低于 2 秒；转录与嵌入全程无中途失败；每段结果均成功落库。

验证方法：第一步断言总耗时达标；第二步断言逐段 P95 达标；第三步断言失败数为零；第四步抽样断言转录文本与嵌入向量均正确写入持久层，验证性能与正确性双达标。

### TC-PERF-106: 混合检索资源占用峰值

前置条件：数据库含十万文本与千张图像；监控模块采集 CPU、内存、磁盘 IO。

输入：以每轮十并发的方式持续执行跨模态混合检索 10 分钟，同时记录资源占用曲线。

预期输出：CPU 峰值说明内保持平稳；内存峰值稳定在阈值内不逐轮累积；磁盘 IO 无异常放大；检索 P95 全程维持低于阈值不断档。

验证方法：第一步断言 P95 全程稳定不劣化；第二步断言内存曲线收敛而非线性上升（验证无泄漏）；第三步断言磁盘读放大系数处于合理区间；第四步在时段尾部再次执行基线检索与时段首对比，确认延迟未漂移。

### TC-PERF-107: 数据库文件增长曲线

前置条件：记录空库文件体积；设计从零逐步写入的递增规模序列。

输入：从零写入依序累计至 10 万、20 万、50 万、100 万条记忆，每阶段记录库文件体积与检索延迟。

预期输出：每增十万条规模库文件体积增量稳定而非突变；百万条时总体积低于 600 兆；检索延迟随体积增长呈线性温和上升而非指数劣化。

验证方法：第一步记录各阶段文件体积，计算每十万条的平均增量断言在预期区间；第二步断言百万条总体积低于阈值；第三步绘制延迟对体积关系断言斜率稳定；第四步与附录 C 的性能基准比对，确认增长符合设计预算。

### TC-PERF-108: 冷启动与长时间稳定

前置条件：记录从零启动到服务就绪的总时长；24 小时稳定性脚本准备就绪，任务不中断。

输入：测量冷启动总时间（含模型加载）；随后启动 24 小时交替执行创建、检索、删除的稳定性任务，持续监控内存与库文件。

预期输出：冷启动总时长低于 30 秒（首次模型下载除外）；24 小时后内存净增长低于 50 兆；库文件无异常膨胀且回收生效；全程无泄漏与性能漂移。

验证方法：第一步断言冷启动测得时长与秒表对账达标；第二步断言 24 小时内存净增量在阈值内；第三步断言库文件体积相对预期无异常增长；第四步在结束前重跑基线检索，断言延迟相对首日漂移在容差内；第五步汇总稳定性报告入档。

## B4. 兼容性测试（5 个用例）

### TC-COMPAT-001: Python 版本兼容 — 3.9 与 3.11 行为一致

前置条件：系统声明支持 Python 3.9 至 3.11 区间；CI 镜像提供 3.9、3.10、3.11 三个解释器；依赖锁定以兼容最低版本为基准。

输入：在同一套测试套件与同一数据种子下，分别在三个 Python 版本上完整执行单元、集成与端到端测试。

预期输出：三版本测试结果完全一致，无仅因解释器差异导致的失败；sqlite-vec 扩展在三个版本均可加载；异步与类型语法均通过最低版本解析；断言数量与通过数在三版本间相等。

验证方法：第一步以矩阵在 CI 中运行三版本并断言通过数相等；第二步断言 sqlite-vec 在最低版本加载成功无 ABI 冲突；第三步抽样校验依赖解析在三版本间一致（同 lock 文件可安装）；第四步记录三版本耗时差异，若最低版本显著过慢则作为已知项归档而非拦截。

### TC-COMPAT-002: SQLite 版本特征兼容

前置条件：确认本机 SQLite 版本特征；系统依赖 FTS5 与 WAL 与向量扩展这些在主流新版本均具备的能力。

输入：在支持的 SQLite 版本上执行建表、向量检索、FTS 检索、并发写入的全功能回归。

预期输出：FTS5 虚拟表正确构建；WAL 模式生效；向量扩展加载函数与检索正确；并发写无特征差异；版本特征不引发降级。

验证方法：第一步执行 version 查询断言主版本号在支持区间；第二步断言 FTS5 的 compile_options 含 FTS5；第三步断言 WAL journal_mode 返回 wal；第四步断言 sqlite-vec 加载返回成功码；第五步运行最小并发写断言无版本特有锁冲突。

### TC-COMPAT-003: 操作系统兼容 — Windows 与 Linux 双平台

前置条件：系统在 Windows 本地与 Linux CI 双环境均可安装；路径与动态库加载逻辑为平台相关。

输入：分别在两平台上运行完整测试套件；重点关注路径分隔、模型文件定位与扩展 so/dll 加载。

预期输出：两平台测试结果一致；Windows 反斜杠路径与 Linux 正斜杠路径均被正确解析；模型文件在各自 platform 的默认目录可加载；扩展库以平台适配后缀正确加载。

验证方法：第一步断言两平台通过数一致；第二步以混合路径分隔的输入构造记忆，断言两平台均正确处理；第三步断言模型下载与加载在两平台均成功；第四步断言 sqlite 扩展在 Windows 加载 dll、Linux 加载 so 均无 ABI 错误。

### TC-COMPAT-004: 模型文件兼容 — 本地权重与缓存

前置条件：支持从本地目录或首次下载缓存加载 CLIP、Whisper、all-MiniLM 权重；权重以固定版本锁定。

输入：分别以冷缓存（需下载）与热缓存（已下载）两种方式启动并编码采样；比对两路径结果。

预期输出：两路径产生语义等价的向量与转录；缓存命中时无重复下载；权重版本可查与预期一致；缓存损坏时走重新下载并告警而非崩溃。

验证方法：第一步断言冷热两路径结果在容差内一致；第二步断言热启动无网络下载日志；第三步查询模型版本断言与锁定版本一致；第四步故意损坏缓存文件后重启，断言系统重新获取并告警而非崩溃，覆盖缓存容错。

### TC-COMPAT-005: 数据格式兼容 — 浮点精度与导出往返

前置节点：浮点向量与 JSON 导出精度在全流程一致；系统内部以 float32 存储向量。

输入：对一个已知向量执行导出、文本化、再导入的往返；随后以其为查询做检索，比对往返前后排名。

预期输出：往返后向量与原始向量的逐元素误差在 1e-6 以内；往返后检索排名与原始完全一致；JSON 数字精度不被截断破坏向量；导出文件可被跨平台解析。

验证方法：第一步断言往返向量最大绝对误差低于容差；第二步以同一查询比较往返前后的 top-10 排名集合，断言完全一致；第三步将导出文件在另一平台导入断言结果一致；第四步采样验证 JSON 中浮点数字未发生舍入失真的存储，覆盖精度兼容。

## B5. 回归测试（5 个用例）

### TC-REGR-001: 核心记忆流回归 — 创建检索遗忘不回归

前置条件：回归基线由已记录的通过用例快照构成；核心功能按 PRD 关键路径受保护。

输入：每次代码变更后，对创建、召回、更新、遗忘、硬删五个核心操作各执行完整生命周期并比对行为快照。

预期输出：核心操作行为与基线快照一致；状态迁移、错误码、审计副作用均无意外变化；任何回归都能被该用例快速定位到具体操作与错误码。

验证方法：第一步执行五操作生命周期并断言返回字段与基线一致；第二步断言错误码映射未漂移；第三步断言审计副作用计数一致；第四步将本用例纳入提交门禁，任何 PR 合并前必须通过，防止核心路径悄悄退化。

### TC-REGR-002: 多模态管道回归 — 图像与音频不退化

前置条件：采用 mock 固定向量与固定转录，消除模型版本抖动；基线记录 mock 输入输出对的期望。

输入：对图像编码、音频转录、跨模态检索三条管道以固定 mock 数据各执行一遍并比对期望。

预期输出：图像向量与期望一致；音频转录文本与期望一致；跨模态检索排名与期望一致；管道重构不改变对外行为。

验证方法：第一步断言编码/转录/检索三管道结果与基线一致；第二步断言在真机模型上抽样验证语义等价；第三步在每次依赖升级后运行本用例，断言 mock 对仍通过即证明对外契约未破坏；第四步将失败时产出的 diff 用于定位重构引入的偏差。

### TC-REGR-003: 调度器行为回归 — L1 至 L5 状态机稳定

前置条件：调度器状态机逻辑受快照保护；各层现迁移规则为已知常量。

输入：对 L1 TTL 过期、L1 低置信度加速、L2 衰减、L3 整合、L4 概念、L5 蒸馏各触发一次并由 mock LLM 固定输出，比对迁移结果。

预期输出：各层的状态迁移与审计动作与基线一致；错误降级分支同样稳定；扫描计数器在对照中复位符合预期；无意外状态跳变。

验证方法：第一步断言各层触发后的状态与基线一致；第二步断言审计 action 名称未漂移；第三步断言 LLM 缺失时的规则降级行为一致；第四步迭代执行三次断言事件序列完全相同，验证状态机确定性。

### TC-REGR-004: 接口契约回归 — MCP 工具与资源签名稳定

前置条件：工具与资源的输入输出 schema 以 JSON 快照锁定；任何签名变更须显式更新快照。

输入：导出当前全部工具与资源的 schema JSON，与基线快照做结构化比对。

预期输出：除显式记录为变更的项目外，其余 schema 与基线完全一致；无意外的新增、删除或改名；字段类型与必选性不变。

验证方法：第一步断言 schema JSON 与基线逐键一致（差集报告变更多样）；第二步断言工具数量与资源数量不变；第三步断言每个变更多伴随对应的更新日志引用；第四步将 schema 快照检入版本库，任何破坏性变更通过分支对比即可现形。

### TC-REGR-005: 全链路冒烟回归 — 端到端关键路径

前置条件：以一套轻量数据种子构建全链路冒烟环境，覆盖创建到跨模态检索的端到端关键路径；执行时间控制在两分钟内。

输入：单次顺序执行记忆创建、语义检索、图像创建与搜索、音频创建与检索、聚合统计五个环节。

预期输出：五个环节全部成功且返回形态与基线一致；总执行时间在冒烟预算内；任一环节失败使冒烟整体置为失败，阻断不合规发布。

验证方法：第一步断言五环节状态全部成功；第二步断言返回字段与基线一致；第三步断言总耗时低于预算；第四步将冒烟接入 CI 关键节点，任何部署在冒烟失败时自动回滚提示，形成发布前最后一道防线。

---

# 附录 C: 测试数据构造详细方法

> 说明：本附录给出大规模测试数据的分步构造方案，全部采用确定性生成以保障可复现。涉及一万条文本记忆、图像集、音频集与多语言代码集的构造思路、字段设计、规模与校验要点。

## C1. 用 Python 生成一万条测试记忆

目标与思路：为一万条记忆生成稳定的文本、实体、标签与时间序列，使检索、整合、衰减各分支都有足够且可检索的数据。核心原则是放弃随机字符串，改用由固定种子驱动的循环模板，同一工具与同一参数在任何机器上产出完全一致的语料。

数据构造步骤：第一步固定实体池，例如十个实体名 agent_00 至 agent_09，用来模拟分散的用户；固定两个词典，其一是工具的候选列表涵盖检索、测试、日志、调度等二十个领域，其二是动作动词列表涵盖偏好、习惯、拒绝、尝试等八个动词，两词典共同构成组合模板。第二步按索引循环生成，每条记忆的 content 统一为记忆编号加固定句式，编号以五位数补齐保证字典序与数值序一致，entity_id 以索引取模十循环分配到十个实体，实现分布均匀。第三步为 tags 生成规则化标签，依据索引奇偶与取模在不同预定义标签组中挑选一到三个，并保证部分记忆共享相同标签以便测试标签过滤；tags 的生成同样由索引决定，不依赖随机。

第四步对置信度做受控浮动：以索引为种子计算伪随机值，使置信度在 0.1 到 0.99 区间分布，但可刻意保留一批低置信度样本与一批高置信度样本，分别服务于加速过期与高相关检索的用例。第五步时间戳采用基准日期向前递减的确定性排布，保证每条记忆的创建时间递增有序，支持 TTL 与访问衰减用例对时间的确定性依赖。第六步将一万条数据依序写入数据库，写入过程可与性能基线并行记录耗时，一次性为正确性与性能测试复用同一数据集。

数据规模与校验：最终语料应为恰好一万条有效记忆，十个实体各约一千条；记忆文本全部可检索且检索词在语料内有稳定命中；同一语料可将万条规模直接用于高并发检索、标签过滤与整合触发等场景。校验时执行统计查询断言 total 恰为一万，抽样验证文本句式的字典序连贯，并对检索词做最小召回断言确认目标记忆都在候选内。

## C2. 用 PIL 生成测试图像

目标与思路：图像测试数据需同时覆盖语义区分、格式边界与稳定性要求。全部图像以固定种子由 Pillow 生成，保证平台无关可复现，避免网络下载带来的不稳定。

图像集分组：第一组为纯色图像共十张，覆盖红、绿、蓝、黄、紫、橙、青、白、黑、灰十种颜色，尺寸统一为 256 乘 256，用于验证色彩差异与单色向量的区分度。第二组为几何图形图像，用绘图对象在底色上绘制矩形、圆形、折线与文字标签，每张图内嵌一段可被视觉语义区分的文字，如用户登录流程、数据库 ER 图、API 调用时序图等，用于模拟架构图与流程图的真实视觉结构，这一组是跨模态检索中国像语义可区分性的主力。第三组为边界样本，覆盖最小单像素图、纯色单像素图、超大尺寸图与含 alpha 通道的 PNG，用于命中尺寸上限与格式处理分支；第四组若需真实感可用公开许可的自然图像作辅助，但仅作为可选增强而非默认依赖。

格式与一致性：默认保存为 RGB 模式 PNG；对结构图保留充足的线条分辨率以保证编码器能提取边缘特征；所有图像通过 base64 编码后与 memory_create_image 的工具参数对接，编码从文件读入随后转字节流，字节流再经标准编码输出。关键校验是验证几何文字图能被 CLIP 或 mock 向量区分，即不同标签图像的向量距离应显著大于同名重复生成的向量距离，从而保证图像检索用例有真实语义依据。

规模建议：常规用例采用二十五张固定图像集反复复用；性能用例将同一组在采样与批次上扩展至千张，复用相同的生成种子保证扩展后的子集仍与基集一致。

## C3. 用 wave 生成测试音频

目标与思路：音频测试既要覆盖转录分支，也要覆盖格式与时长边界。使用标准 wave 模块直接写帧数据，不依赖外部录音资源，保证轻量与可复现。

音频构造步骤：第一步确定采样参数，统一 16 千赫、单声道、十六位量化，作为 Whisper 优化的母格式。第二步生成确定性音频，对每一段音频按固定频率的正弦波计算采样值，经浮点到整型的缩放后写入帧字节；为区分内容，不同段落使用不同基频并可叠加一个低频包络，使转录语义有可辨识差异。第三步构造特殊音频，包括一段全零采样的静音段、一段叠加高强度白噪声的低信噪比语音模拟段、一段声明时长超过限制的超长音频元数据，分别服务于静音、噪声与超长时限用例。第四步为需要真实语音形态的段落，用文本转语音引擎合成短句后再经采样转换落到 16 千赫，形成带真实语义的语音样本，并通过 Whisper 反向转录形成闭环自检。

特殊处理：需要模拟 48 千赫输入时，先以目标高采样率写帧生成，再在读取路径验证降采样逻辑；需要生成纯静音时直接写定长零字节帧，字节数与时长精确对应。校验方面对每个生成文件校验时长字段、采样率字段与文件可被标准音频读取，并用转录接口抽测确认静音段返回空文本、正弦段返回稳定高置信度而非误报静音。

规模建议：核心集约十段覆盖频率、静音、噪声、超长与采样率五类；性能用例从同类种子工程化扩展出数百段，复用同一生成函数并只变化基频参数，保证扩充样本与核心集同源可比。

## C4. 准备多语言代码测试集

目标与思路：代码测试数据服务 AST 解析与结构向量化的判定，需要覆盖语法正确、语法错误与超长三类片段，并跨越 Python、JavaScript、Go 等核心语言。

代码集分组：对每种支持语言准备二十个正确片段，Python 组刻意覆盖函数、类、装饰器、生成器、异常处理、列表推导、上下文管理器与异步函数等典型模式；JavaScript 组覆盖箭头函数、类、Promise、async 与 await、模板字符串等；Go 组覆盖函数、结构体、接口、goroutine 与 channel。每种语言额外准备两个语法错误片段，一个为括号不匹配致整体失败，一个为错误仅出现在文件末端以便验证部分恢复；另准备一个超过五千字符的超长片段，尾部放置关键定义以验证截断语义。

片段组织与标注：每个片段用结构化的元数据标注其语言、期望的函数签名列表、是否应触发安全警告以及期望的解析结果。所有片段集中存放并以语言与用途命名，例如某语言的某模式片段，保证测试可定向抓取。语法错误片段明确注释期望的错误行号，供断言 message 使用；危险代码片段单独成组，用于安全标记分支的验证。

规模与校验：最终应形成约为支持语言数乘二十四的片段集合，Python、JavaScript、Go 各二十四，合计约七十二个典型片段。校验时对每个正确片段断言能解析出期望签名，对错误片段断言产出预期错误码或部分恢复，对结构向量用例断言同名不同实现与原正常实现的亲缘关系符合预期。此语料同样由确定性脚本生成与命名，保证任何环境克隆结果一致。

# 附录 D: Mock 策略详细说明

> 说明：本附录描述对三个核心外部依赖的 mock 构造方式，原则是依赖注入优先于猴子补丁，固定返回优先于动态模拟，从而让确定性测试不依赖真实模型与网络。

## D1. 如何 Mock LLMClient

目标：让调度器与整合逻辑在测试中始终获得可预测的 LLM 响应，从而对整合结果、降级分支与摘要内容做确定性断言，同时完全避免调用真实 DeepSeek 与 DashScope 产生费用。

构造方式：不直接替换 LLMClient 本身，而是通过其构造注入一个 FakeProvider 列表。FakeProvider 是对 provider 接口的具体实现，对外暴露 chat 与 health 两方法。chat 方法依据输入消息的内容进行模式匹配：当消息中有关键词表示整合请求时返回预设的合并摘要文本；当消息中有概念命名请求时返回固定概念名；其余情况返回通用固定回复。实现上用一个工厂方法按期望响应构造 provider 实例，例如以给定的字符串生成一个总返回该字符串的 provider，从而对任意输入都可制造可预测的输出。

拓展细节：FakeProvider 同时记录每一次被调用的消息快照、调用次数与耗时，供断言验证整合 prompt 是否真的携带着五条相似记忆的上下文。它为每次调用维护可配置的响应延迟与抛错序列，第一层用于验证超时降级，第二层用于验证主 provider 失败后自动切到 fallback 的链式行为。这样既能在正常路径断言响应文本，又能把降级、重试、限流与全失败分支全部用同一套注入体系覆盖，而无需触碰真实 API。

验证要点：断言返回文本与预设一致；断言 provider 收到消息携带期望的上下文；断言在模拟失败时降级链按配置顺序切换；断言日志脱敏后不含密钥。

## D2. 如何 Mock CLIP

目标：让图像编码与跨模态检索在无真实模型环境下拥有确定性向量，从而对向量相似度、排名与融合结果做精确断言，同时规避模型下载与 GPU 依赖。

构造方式：使用一个返回固定向量的 FakeCLIP 实现接口中的图像编码与文本编码两个方法。它将一张特定的输入编码为预先固定的向量，其他输入编码为与内容索引相关的确定性伪随机向量。实现要点是向量完全由固定种子与输入内容哈希共同决定：对同一输入永远返回同一向量，对不同内容产生可区分的向量，但所有向量都落在同一超球面并归一化，保证余弦比较有意义。测试通过构造函数注入该 FakeCLIP 到检索器，使检索器在无真实模型下运行整条管道。

拓展细节：FakeCLIP 额外暴露一个可控的向量表，允许测试预先登记某张图像与某段文本的高相似度对，比如把架构图登记为与架构文字向量余弦接近，从而精确构造以图搜图与文本搜图用例的预期排名。它也可配置为抛出可模拟模型未加载的错误，用于驱动降级分支；还能统计被调用的次数以供断言 CLIP 在跨模态降级时被正确跳过。缓存逻辑同样由 FakeCLIP 模拟，使缓存命中用例可验证不重复加载文件。

验证要点：断言返回向量的形状与范数；断言登记的相似对排名符合预期；断言降级时 CLIP 零调用；断言缓存命中用例中文件加载计数器为零。

## D3. 如何 Mock Whisper

目标：让音频转录及其文本嵌入在测试中获得固定转录结果，从而对转录文本、语种、置信度与嵌入做确定性验证，同时绕开真实模型的速度与稳定性波动。

构造方式：实现一个 FakeWhisper 接口，其转录方法接收音频路径返回一个固定结构的转录对象。该对象默认绑定到传入路径的某种已知映射，例如将名为某文件的路径映射到固定中文语料，将另一文件映射到固定英文语料，实现按输入返回可预期转录。置信度默认设置在一个稳定高值以服务正常路径，并暴露开关以模拟低置信度的噪声输入；语种字段依据所映射语料自动判别为中文或英文。

拓展细节：FakeWhisper 支持将某条固定转录文本与期望的语言、置信度绑定，由工厂方法构造后供集成测试注入到转录器，使多模态管道在真实模型不可用时仍可端到端运行。它同样统计调用次数，供降级用例断言音频路径被跳过；它可以模拟模型未加载错误以驱动降级分支；其内部还记录每次转录的输入路径，供断言验证优先级与缓存行为。

验证要点：断言转录文本与预设映射一致；断言语种与置信度符合期望；断言在仅文本模态下 Whisper 零调用；断言错误注入时接口返回约定错误码而崩溃被妥善处理。
---

# 附录 E: CI/CD 集成方案

> 说明：本附录描述测试如何嵌入到持续集成与持续交付流程，包括自动化工作流配置、测试报告规范与覆盖率门禁，使测试规格文档不仅定义用例，还明确定义它们在发布链路上的执行时机与放行标准。

## E1. GitHub Actions 配置描述

工作流总体设计：采用一个主工作流文件集中编排测试与发布检查，按触发事件与分支划分多个作业。每当推送到主分支与开发分支、发起拉取请求或打出版本标签时，工作流自动运行单元、集成、端到端与覆盖率套件；仅当全部检查通过才允许合并与发布，防止不合规代码流入主干。

作业划分：工作流拆分为依赖分析与单元、集成、端到端、覆盖率与发布六个逻辑作业，使用缓存加速依赖安装，以矩阵并行覆盖多个 Python 与操作系统组合。单元作业运行在独立的临时数据库上并在三分钟内完成；集成作业依赖单元通过并启用可并行的模块级编排；端到端作业在真实或容器化环境模拟完整用户路径；覆盖率作业独立采集并汇总分支覆盖率；发布作业仅在版本标签与全部前序通过时触发构建产物。

环境与缓存：作业初始化阶段锁定 Python 版本与依赖锁文件；模型权重以首次下载或缓存方式就绪，避免每次运行重复联网拉取。使用 apt 或系统包缓存加速 sqlite-vec 与 tree-sitter 的安装，JUnit 格式的测试报告统一收集到制品目录供下游解析与展示。

失败与防串扰：任何作业失败即整体置为失败并中止发布序列；日志与报告上传统一制品以支持失败复盘；对长时间运行的压力测试按预算分阶段执行，避免单个作业超时拖垮整条流水线，达标的性能结果归档为基准档案供后续比对。

## E2. 测试报告格式

报告统一规范：所有测试执行结果以标准 JUnit XML 输出，经解析汇总成人类可读的汇总报告。汇总报告的头部分与元数据记录运行时间、Python 版本、操作系统、数据库版本与代码提交号，供失败复现与版本追溯。

用例与覆盖率记录：每个用例记录类名、方法名、耗时与状态；失败的用例附完整断言信息与简要堆栈，堆栈中密钥与绝对路径按脱敏规则清洗。覆盖率报告以 HTML 与 XML 双格式产出，逐模块标明分支与语句覆盖百分比及未覆盖行清单，方便开发者针对薄弱模块补测试。

多套件聚合：并发、安全、兼容、性能与模糊各自独立成套件并在汇总报告中分节展示；性能与兼容报告额外附阈值达标表，逐条列出实测值与门禁阈值对比。全部分报告归档到制品目录，与构建号绑定，任何一次发布可追溯到完整测试档案。

## E3. 覆盖率门禁

门禁定义：覆盖率门禁以分支覆盖率为准绳，在合并与发布两个节点强制执行。合并门禁设整体分支覆盖不低于百分之八十五，并列出各模块的独立下限，其中数据库模块不低于百分之九十五、图像与音频路径不低于百分之九十、服务器与调度器不低于百分之九十、LLM 与代码解析不低于百分之八十五、Web 面板不低于百分之八十。

执行方式：覆盖率作业在完整套件结束后解析 XML 覆盖报告，将各模块实测值与门禁值比对，任一不达标即置为失败并阻断合并；结果以注释形式回贴到拉取请求，让开发者即时看到未达标模块与缺失行。防抖动设计对执行时间较长的端到端或压力类用例不计入门禁覆盖率，避免偶发衰减造成误拦截，同时避免通过跳过关键用例人为抬高覆盖率。

门禁例外与演进：允许通过显式的例外配置文件将少数因外部依赖无法覆盖的分支列为豁免，且豁免必须附带理由与负责人，经审核方可生效；门禁阈值在发布里程碑由团队重新评估，一经上调即固化到配置文件，杜绝随易随意放宽。覆盖率达到历史最低值的警告会在每日报告中触发提醒，驱动补测与门禁追踪形成长期质量闭环。

# 附录 F: 模糊测试策略

> 说明：本附录描述以自动化方式对 MCP 工具、REST 端点与内部解析器进行随机与暴力输入测试的策略，目标是发现常规用例遗漏的边界崩溃、异常泄漏与状态破坏，并将可复现缺陷固化为回归项。

## F1. 随机输入生成

随机来源与策略：采用受控随机加固定种子结合多来源生成两类输入。第一类基于数据模型语义生成合法字段随机值，如随机长度与随机字符集的 content、随机分布与极端浮点的 confidence、随机长度的 entity_id，用于验证合法范围内的鲁棒性。第二类为对抗性生成，混合超长字符串、高位 Unicode 字符、空串、空白串、控制字符、HTML 脚本片段与畸形 JSON，模拟真实恶意流量。

执行框架：为每个被调工具定义输入 schema 与类型边界，由 fuzz 驱动逐字段变异；每轮对同一工具注入上百个变体并记录结果。注入方式优先走 MCP 工具调用与 REST 端点的真实入口，确保模糊覆盖到协议解析与参数校验全链路，而非仅测底层函数。

结果收集与判定：对每个输入记录返回状态、耗时与是否崩溃；统计合法输入的成功率、对抗输入的拒绝率与被异常逃逸的比例。任何未捕获异常即标记缺陷，冻结其最小复现输入与堆栈写入回归集；统计未覆盖的错误码与未解析路径作为下一轮方向。

可选工具与报告：可将统一的模糊驱动定期运行，产物为含变异个数、通过率、崩溃清单与新增回归项的简报；每次运行以固定种子保证可复现，种子变更即视为新一轮语料，避免同一批输入反复通过造成虚假信心。

## F2. 边界值暴力测试

边界确定：围绕每个数值型与长度型参数的临界点构建暴力网格，覆盖下限减一、下限、下限加一、中值、上限减一、上限与上限加一共七个典型采样点，并叠加交错组合以暴露交互性越界。对 content 与 entity_id 这类长度参数覆盖零字符、单字符、恰达上限、超上限与极大值；对 confidence 覆盖负值、零、恰一、大于一与极小非零值；对 limit 与 top_k 覆盖零、负值、恰一、恰上限与超上限。

组合暴力与状态保持：采用参数两两组合的方式在并发环境下一并执行，验证多个边界同时逼近时的系统行为；每次暴力后执行完整性校验，确认无畸形行、无孤儿向量、无错误码数据库残留。针对时间敏感参数额外用可控时钟推进到各 TTL 边界点，验证 L1 与 L2 在恰达与恰超时刻的状态迁移差异，确保边界语义分毫不差。

结果固化：所有边界用例的行、预期错误码与断言固化为一组可重复执行的边界表；通过者列为常规回归，崩溃或异常者带最小复现转入缺陷修复。边界表与文档中的既有参数边界表保持同源，任何参数约束变更必须先更新边界表再比对模糊结果，防止规格与测试脱节。

# 附录 G: 端到端场景补充展开

> 说明：本附录对既有端到端测试场景作进一步的执行细节补充，聚焦真实用户路径的编排与前置数据准备，与附录 A 的单元与集成展开形成互补，保证端到端层面也有逐场景的四段式可执行描述。

## G1. 文本记忆端到端用户路径

前置条件：服务器与全部模型以就绪状态启动，数据库为空或仅含测试预置实体；客户端具备创建与召回能力。

输入：模拟真实用户依次创建多条偏好记忆、做若干次语义问答式召回、对其中一条执行内容修正、再将其纳入一次整合扫描。

预期输出：创建后的记忆在后续问答中可被语义召回；修正内容在召回中生效；整合后产生合并摘要且原记忆标记温态；全程可通过 Web 面板观察各状态迁移。

验证方法：第一步按用户语义自然语言提问断言首选命中目标记忆；第二步修正后重问断言内容已切换；第三步触发整合断言出现合并摘要记忆；第四步通过面板或统计断言各阶段计数与状态正确。

## G2. 多模态记忆端到端用户路径

前置条件：具备上传图像与音频的能力，CLIP 与 Whisper 就绪；针对演示实体预置部分相关记忆。

输入：上传一张架构图与一段语音说明，随后用自然语言综合查询同时包含两类信息的主题。

预期输出：上传后图像与音频都被编码并存储；综合查询返回同时涉及架构图与语音主题的混合结果；可按记忆类型过滤查看；遗忘后相关记录同步清理。

验证方法：第一步断言图像与音频分别落库且可检索；第二步断言综合查询混合返回两类结果；第三步断言按模态过滤正确；第四步遗忘后断言主表与向量一致清理，覆盖真实双模态工作流。

## G3. 海量数据下的端到端体验

前置条件：以附录 C 的万条语料灌入数据库，索引与统计就绪；Web 面板开启。

输入：在万条数据背景下执行分页查询、标签过滤、全局统计与模糊搜索各若干次，模拟大盘数据浏览。

预期输出：分页与过滤响应在交互时限内返回；统计数值与库实况一致；模糊搜索对部分匹配词有合理召回；页面不出现超时或白屏。

验证方法：第一步断言分页与过滤耗时在时限内；第二步断言统计与库计数一致；第三步断言模糊词召回合理候选；第四步观察面板负载断言无内存异常增长，验证真实负载下的体验质量。

# 附录 H: 测试执行矩阵与优先级

> 说明：本附录将全部用例按执行层级与优先级组织成矩阵，指导在固定时间或资源有限时的取舍，并为 CI 的作业划分提供依据。

## H1. 层级执行矩阵

单元层执行：数据库、CLIP、Whisper、代码解析、跨模态、服务器、调度器与 LLM 八类单元用例在合并门禁中全量执行，总时长控制在十五分钟内，任何新增模块都要求至少达成建议的单测下限并纳入本矩阵。

集成层执行：生命周期、跨实体、导入导出、并发读写、LLM 降级、事件推送、鉴权与审计等集成用例在单元通过后执行，作为第二道防线校验模块协同。

端到端与压力执行：端到端用户路径、并发压力、安全、兼容、性能与模糊套件在发布节点与定期巡检中执行，性能与兼容配阈值门禁，安全与模糊配合回归固化。

## H2. 优先级与时间预算

高通优先级：数据库核心路径、服务器工具契约、调度器状态机与多模态一致性命中最高，任何改动必跑且失败即拦截合并，预算相对充足以优先保障正确性。

中通优先级：LLM 降级链、审计完整性、导入导出往返与并发错交命中变更相关的回归，预算适中，作为发布检查的必选组成。

低通优先级：全量兼容矩阵与长时漂移类用例作为定期回归而非每次提交必跑，在夜间或指定窗口中执行并归档结果，避免拖慢日常迭代速度。
