# evleven — API 与集成规格 (ADI.md)

> 项目: evleven (第 11 个项目)
> 定位: MemoryForge MCP × 多模态记忆引擎
> 文档: ADI.md (API 与集成规格)
> 版本: v2.0
> 日期: 2026-07-31
> 状态: 评审通过
> 文档负责人: Agent F1

---

## 文档使用说明

本文档是 evleven 面向所有外部客户端的**唯一权威集成契约源**。任何希望接入 evleven 的开发者——无论是 Claude Desktop、Hermes、Cursor、Codex、VS Code 这类 MCP 宿主，还是自定义 Python 程序、REST 调用方、WebSocket 订阅方——都应当以本文档为准完成接线。

本文档遵循项目全局约定：**纯文字规格，零代码块**。所有 JSON 配置、SDK 方法签名、REST 端点契约、WebSocket 事件载荷、伪代码流程，一律以中文表格和连续散文呈现，不出现任何代码围栏。读者需要将"配置内容为单行 JSON 对象"这类表述理解为一个可以直接粘贴到配置文件里的完整 JSON 字符串（其所有字段和值均如实给出，只是未加代码围栏装饰）。

---

## 读者指引

| 读者 | 关注章节 | 目的 |
|------|---------|------|
| 集成工程师 | 第 1 章 Client 配置 | 把 evleven 接进所在宿主工具 |
| 应用开发者 | 第 2 章 Python SDK | 用 SDK 写业务代码 |
| QA 工程师 | 第 3 章 E2E、第 6 章故障注入 | 端到端回归与稳定性质检 |
| 前端 / API 调用者 | 第 4 章 REST、第 5 章 WebSocket | 与 Web Panel 交互 |
| 运维工程师 | 第 4 章限流、第 5 章重连、第 7 章关联文档 | 监控、排障、定位文档 |

---

## 术语与缩写

| 缩写 | 全称 | 说明 |
|------|------|------|
| MCP | Model Context Protocol | 模型上下文协议，工具暴露标准 |
| STDIO | Standard Input Output | MCP 进程内通信通道 |
| JWT | JSON Web Token | 无状态认证令牌 |
| REST | Representational State Transfer | 具象状态转移风格 API |
| WS | WebSocket | 全双工长连接协议 |
| JSONL | JSON Lines | 每行一条 JSON 的数据格式 |
| FTS5 | Full-Text Search 5 | SQLite 内置全文检索扩展 |
| RRF | Reciprocal Rank Fusion | 倒数排名融合算法 |
| SM-2 | SuperMemo-2 | 间隔重复记忆算法 |
| CLIP | Contrastive Language-Image Pre-training | 图文联合嵌入模型 |
| BLOB | Binary Large Object | 二进制大对象 |
| WAL | Write-Ahead Logging | 预写日志模式 |
| UUID | Universally Unique Identifier | 通用唯一标识符 |
| L1-L5 | Learning Level 1-5 | 记忆学习等级 |

---

# 第一章 Client 集成配置

本章给出 evleven 面向全部主流 MCP 宿主与自定义客户端的完整集成配置。每种客户端的第一小节说明接线原理，第二小节给出可直接使用的完整 JSON 配置内容（以单行 JSON 散文形式呈现，字段与值完整无省略），第三小节说明验证方法，第四小节列出该客户端特有的注意事项。

## 1.0 集成前置条件

无论哪种客户端，接入 evleven 前都必须满足以下三个前置条件。第一，Python 版本不低于 3.11，推荐 3.11 或 3.12 的 64 位发行版，确保树锯依赖与 torch 家族能正常安装。第二，通过 uv 或 pip 安装 evleven 分发包，在终端执行 uv pip install evleven-mcp 或 pip install evleven-mcp，安装完成后在 Python 交互环境中执行 import evleven 无报错即算成功。第三，准备两个 LLM 密钥：DeepSeek 平台申请的 DEEPSEEK_API_KEY（主链路，必填）与阿里云百炼平台申请的 DASHSCOPE_API_KEY（降级链路，可选但强烈建议），分别用于语义学习（L1-L5）与跨模态摘要。若 DASHSCOPE 未配置，系统在 DeepSeek 不可达时退化为纯检索模式而非崩溃，但 L3-L5 学习能力会降级。

环境变量总表（所有客户端共同识别）：

| 环境变量 | 必填 | 默认值 | 说明 |
|---------|:---:|--------|------|
| DEEPSEEK_API_KEY | 是 | 空 | DeepSeek v4-pro 主密钥 |
| DASHSCOPE_API_KEY | 否 | 空 | 降级链路 qwen-max 密钥 |
| MEMORY_FORGE_DB_PATH | 否 | ~/.evleven/memory.db | SQLite 数据库文件绝对路径 |
| EVLEVEN_API_TOKEN | 否 | 启动时生成随机 | Web Panel REST/WS 认证令牌 |
| MEMORY_FORGE_WEB_PORT | 否 | 8765 | Web Panel HTTP/WS 监听端口 |
| EVLEVEN_LOG_LEVEL | 否 | INFO | 日志级别 DEBUG/INFO/WARN/ERROR |
| EVLEVEN_SDK_MAX_RETRY | 否 | 3 | SDK 幂等操作最大重试次数 |

---

## 1.1 Claude Desktop 集成

### 接线原理
Claude Desktop 通过 MCP 规范与 evleven 进行进程外通信。Claude Desktop 作为客户端，在启动时根据配置文件里的 mcpServers 定义，拉起一个 evleven 服务器子进程，并通过 STDIO 管道与其交换 JSON-RPC 消息。一旦连接建立，Claude Desktop 对话界面便会暴露 evleven 的全部 15 个记忆工具，用户可以直接用自然语言触发"记住这个""帮我搜一下我上次记的架构图"等指令。

### 完整 JSON 配置
配置文件路径为 Windows 下的 C:\Users\LENOVO\AppData\Roaming\Claude\claude_desktop_config.json，macOS 下为 ~/Library/Application Support/Claude/claude_desktop_config.json。在文件顶层的 mcpServers 对象中新增名为 evleven 的子对象，完整配置内容为单行 JSON：

{ "mcpServers": { "evleven": { "command": "C:/Users/LENOVO/.virtualenvs/evleven/Scripts/python.exe", "args": [ "-m", "evleven.server" ], "env": { "DEEPSEEK_API_KEY": "sk-你的DeepSeek密钥", "DASHSCOPE_API_KEY": "sk-你的DashScope密钥", "MEMORY_FORGE_DB_PATH": "C:/Users/LENOVO/.evleven/memory.db", "MEMORY_FORGE_WEB_PORT": "8765", "EVLEVEN_LOG_LEVEL": "INFO" }, "timeout": 300 } } }

其中 command 必须使用绝对路径指向带正确依赖的 Python 解释器，避免与系统 Python 冲突；args 为启动模块与参数；env 注入全部 12 个环境变量的关键子集；timeout 单位是秒，表示会话空闲超时。

### 验证方法
保存配置后完全退出并重启 Claude Desktop（右下角托盘右键退出，而非关闭窗口）。重启后在对话中发送"list memory tools"或直接说"显示可用的记忆工具"，若 Claude 列出 memory_create、memory_search、memory_create_image 等 15 个工具即接入成功。若工具未出现，打开 Claude Desktop 的菜单栏查看完整日志路径（Windows 一般在 %APPDATA%\Claude\logs），搜索 evleven 关键词排查启动报错。

### 注意事项
第一，Claude Desktop 每次启动只拉起一次子进程，因此修改 env 后必须重启才生效。第二，若 memory.db 路径含中文或空格，务必用双引号包裹整个路径字段。第三，Claude Desktop 对 json 格式很严格——末尾不能有多余逗号，注释一律不允许，格式错误会导致整个 mcpServers 全部失效。第四，若曾安装过其他 MCP 服务器且其端口与 8765 冲突，可改 env 中的 MEMORY_FORGE_WEB_PORT。

---

## 1.2 Hermes Agent 集成

### 接线原理
Hermes 是 Nous Research 出品的自主 Agent，也以 MCP 客户端身份接入 evleven。与 Claude Desktop 的配置文件方式不同，Hermes 使用命令行 hermes mcp 系列子命令来声明、校验和列出 MCP 服务器，Hermes 在运行时会自动拉起 evleven 进程并注入声明的工具。Hermes 的优势在于它把 evleven 的记忆能力与自身的会话、技能、cron 机制打通——例如可以用 cron 定时让 evleven 把每日对话摘要沉淀为长期记忆。

### 注册与配置（MCP 网关方式）
在 Hermes 终端中执行注册命令：hermes mcp add evleven --command "C:/Users/LENOVO/.virtualenvs/evleven/Scripts/python.exe" --args "-m evleven.server" --env "DEEPSEEK_API_KEY=sk-你的DeepSeek密钥" "--env DASHSCOPE_API_KEY=sk-你的DashScope密钥" "--env MEMORY_FORGE_DB_PATH=C:/Users/LENOVO/.evleven/memory.db"。

若希望对 Hermes 生成的配置做更精细控制（例如同时暴露 REST 与 WebSocket），可改用配置文件方式。Hermes 的 MCP 全局配置存放于 %USERPROFILE%\.hermes\mcp.json，完整配置内容为单行 JSON：

{ "mcpServers": { "evleven": { "type": "stdio", "command": "C:/Users/LENOVO/.virtualenvs/evleven/Scripts/python.exe", "args": [ "-m", "evleven.server" ], "env": { "DEEPSEEK_API_KEY": "sk-你的DeepSeek密钥", "DASHSCOPE_API_KEY": "sk-你的DashScope密钥", "MEMORY_FORGE_DB_PATH": "C:/Users/LENOVO/.evleven/memory.db", "MEMORY_FORGE_WEB_PORT": "8765" } } } }

其中 type 固定为 stdio，表示进程内通信；其余字段语义与 Claude Desktop 完全一致。

### 验证方法
执行验证命令 hermes mcp list，若 evleven 后端的状态列为已连接（connected），且工具计数为非零，则接入成功。随后在任意 Hermes 会话中发送"用 evleven 记住刚才这句话"，若 Hermes 应答并出现 memory_create 调用回执，则端到端打通。

### 注意事项
第一，Hermes 的子进程生命周期由 Hermes 管理，Hermes 退出时会向 evleven 发送终止信号，因此无需手工清理进程。第二，delegate_task 派生子 Agent 时，子 Agent 默认继承父会话的 MCP 注册表，子 Agent 也能直接调用 evleven 工具。第三，若存在多 profile，各 profile 的 MCP 配置独立，需逐个 profile 注册。

---

## 1.3 Cursor IDE 集成

### 接线原理
Cursor 是 AI 原生 IDE，通过项目级 .cursor/mcp.json 文件声明 MCP 服务器。Cursor 在打开项目时会读取该文件，为项目内所有开发者统一拉起 evleven。Cursor 侧的工具调用发生在聊天面板与代码编辑上下文之间，便于把"记住这段修复方案""关联此 bug 的历史记录"等指令直接落在代码工作流里。

### 完整 JSON 配置
配置文件路径为项目根目录下的 .cursor/mcp.json，完整配置内容为单行 JSON：

{ "mcpServers": { "evleven": { "command": "C:/Users/LENOVO/.virtualenvs/evleven/Scripts/python.exe", "args": [ "-m", "evleven.server" ], "env": { "DEEPSEEK_API_KEY": "sk-你的DeepSeek密钥", "DASHSCOPE_API_KEY": "sk-你的DashScope密钥", "MEMORY_FORGE_DB_PATH": "C:/Users/LENOVO/.evleven/memory.db", "MEMORY_FORGE_WEB_PORT": "8765" } }, "github": { ... 其他已有 MCP 服务器保持原样 ... } } }

注意 mcp.json 的 mcpServers 是顶层对象，若项目原本已有 github 等其他 MCP 配置，只需往里增加 evleven 一个键，切勿覆盖整个文件。

### 验证方法
保存后需要重新加载项目（Cmd+Shift+P 输入 Reload Window）或重启 Cursor。随后打开 Cursor 设置中的 MCP 面板，或在 Command Palette 输入 MCP，下拉列表应出现 evleven 及其 15 个工具。点击工具名可查看参数 schema，能渲染出参数列表即表示连接正常。

### 注意事项
第一，Cursor 只在项目根目录读取 .cursor/mcp.json，放在子目录无效。第二，如果团队协作共享记忆，应使用 HTTP 部署模式（见 DEP.md）而非每人生一个 STDIO 实例，否则各人记忆库相互隔离。第三，Cursor 对启动慢的 MCP 有超时阈值，若首次启动因要加载 CLIP/Whisper 而超过 Cursor 的超时，可考虑在 env 中暂不启用多模态或增大 Cursor 的超时配置。

---

## 1.4 Codex CLI 集成

### 接线原理
Codex 是 OpenAI 的命令行编码 Agent，通过 codex mcp add 子命令注册 MCP 服务器。Codex 以 JSON-RPC 方式与 evleven 交互，可以在其对话循环中调用记忆检索与写入工具，从而在多任务间断点恢复上下文。

### 注册与配置
在终端执行注册命令：codex mcp add evleven -- python -m evleven.server，其中 -- 后面是完整命令连同参数。环境变量通过 export 预先导出到 shell 再启动 codex，或在需要时通过 --env 逐项传入。完整配置内容（写入 Codex 的 mcp 配置文件时）为单行 JSON：

{ "mcpServers": { "evleven": { "command": "C:/Users/LENOVO/.virtualenvs/evleven/Scripts/python.exe", "args": [ "-m", "evleven.server" ], "env": { "DEEPSEEK_API_KEY": "sk-你的DeepSeek密钥", "DASHSCOPE_API_KEY": "sk-你的DashScope密钥", "MEMORY_FORGE_DB_PATH": "C:/Users/LENOVO/.evleven/memory.db", "MEMORY_FORGE_WEB_PORT": "8765" } } } }

Codex 的 mcp 配置具体落盘路径随版本而变化，多数情况下执行 codex mcp list 可显示当前生效的 JSON 定义，codex mcp --help 可查询当前版本的有效路径。

### 验证方法
执行 codex mcp list，确认 evleven 出现在列表且工具数正确。然后在 codex 会话中提问："用 evleven 检索我上周记录的关于 sqlite-vec 的笔记"，若 Codex 调用了 memory_search 并返回片段，即验证成功。

### 注意事项
第一，Codex 的 STDIO 模式要求 command 指向可执行文件而非 shell 内建命令，故强烈建议用绝对路径。第二，Codex 处理长会话上下文有限，建议把 evleven 的记忆检索作为外部记忆，把重要结论写回 SQLite 而非塞满 Codex 上下文。第三，若在受限沙箱中运行 Codex，需确保允许 evleven 写数据库目录。

---

## 1.5 VS Code + Continue 扩展集成（额外客户端）

### 接线原理
Continue 是 VS Code 生态的 AI 辅助扩展，其自身的 config.json 支持 mcpServers 声明，可作为 evleven 的又一宿主。对在 VS Code 中工作的开发者，这提供了一个不依赖第三方 IDE 的轻量接入路径。

### 完整 JSON 配置
配置文件路径为 %USERPROFILE%\.continue\config.json（或通过 Continue 设置面板打开），在配置顶层的 mcpServers 数组中新增一个对象，完整配置内容为单行 JSON：

{ "mcpServers": [ { "name": "evleven", "command": "C:/Users/LENOVO/.virtualenvs/evleven/Scripts/python.exe", "args": [ "-m", "evleven.server" ], "env": { "DEEPSEEK_API_KEY": "sk-你的DeepSeek密钥", "DASHSCOPE_API_KEY": "sk-你的DashScope密钥", "MEMORY_FORGE_DB_PATH": "C:/Users/LENOVO/.evleven/memory.db", "MEMORY_FORGE_WEB_PORT": "8765" } } ] }

注意 Continue 的 mcpServers 是数组而非对象，每一项带 name 字段，与 Claude Desktop 的对象形态不同。

### 验证方法
保存配置后重新加载 Continue，在 Continue 的 MCP 面板中应看到 evleven 已连接及其工具列表。在编辑器里高亮一段代码并让 Continue"用 evleven 记住这段重构建议"，若返回成功即端到端验证通过。

---

## 1.6 自定义 Python Client 集成

### 接线原理
面向程序化接入，evleven 提供官方 Python SDK，封装了两种 transport。第一种是 STDIO 模式——SDK 以子进程方式拉起 evleven.server，通过管道通信，适合单机、零网络依赖的场景，也是 MCP 宿主所用的同款通道。第二种是 HTTP 模式——SDK 直连 Web Panel 的 REST 端点，适合多客户端共享一个记忆库、跨机器访问的场景。两种模式对外暴露完全一致的 SDK 方法，区别仅在底层传输。

### 初始化（两种模式）
STDIO 模式初始化：from evleven import EvlevenClient，然后 client = EvlevenClient(transport="stdio")。SDK 会尝试从环境变量读取 DEEPSEEK_API_KEY 等配置，并在首次调用时自动拉起子进程。

HTTP 模式初始化：client = EvlevenClient(base_url="http://127.0.0.1:8765", api_key="Bearer_Token", transport="http")。此时 base_url 指向已运行的 Web Panel，api_key 必须与 Web Panel 启动时配置的 EVLEVEN_API_TOKEN 一致。

### 系统级客户端（CLI）
除 SDK 外，evleven 还附带一个命令行客户端 evleven-cli，可直接在终端录入或检索记忆：evleven create "待记忆内容" --entity agent_01 写入一条记忆；evleven search "关键词" --top-k 5 检索前 5 条；evleven stats 打印统计。CLI 在脚本和运维场景里特别有用，不必写 Python 代码。

---

# 第二章 Python SDK 完整设计

本章定义 evleven 官方 Python SDK 的完整契约。SDK 面向 Python 3.11+，对外主要暴露三个类：EvlevenClient（同步客户端）、AsyncEvlevenClient（异步客户端）、以及一批数据记录对象（MemoryRecord、SearchResult、CrossModalResult、EntityRecord、LinkRecord、Stats、ImportSummary）。所有方法均遵循统一约定：入参在服务端校验，失败抛异常，成功返回数据对象。

## 2.0 统一正确性约定

第一，所有写操作（create/update/delete/import）默认启用重试，重试次数由环境变量 EVLEVEN_SDK_MAX_RETRY 控制，默认 3 次，仅对幂等操作生效。第二，所有方法在网络或进程异常时的默认超时为 60 秒，可通过构造器参数 timeout 整体覆盖。第三，所有返回对象均实现了 __repr__，可直接打印调试。第四，timeout 触发的底层传输异常在 SDK 层统一包装为 EvlevenError 抛出。第五，凡返回列表的方法，结果均按相关性/时间倒序给出。

## 2.1 EvlevenClient 构造器

构造器签名：EvlevenClient(base_url=None, api_key=None, transport="stdio", model="deepseek-chat", embedding_model="all-MiniLM-L6-v2", timeout=60, auto_spawn=True)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| base_url | str | 否 | None | HTTP 模式下的 REST 基础路径，如 http://127.0.0.1:8765 |
| api_key | str | 否 | None | HTTP 模式下的认证令牌；STDIO 模式下忽略 |
| transport | str | 否 | stdio | 传输方式，可选 stdio 或 http |
| model | str | 否 | deepseek-chat | LLM 模型名，用于 L3 摘要 |
| embedding_model | str | 否 | all-MiniLM-L6-v2 | 文本嵌入模型 |
| timeout | float | 否 | 60 | 单次调用超时（秒） |
| auto_spawn | bool | 否 | True | STDIO 模式下是否自动拉起子进程 |

异常：参数校验失败抛 ValidationError；transport 取值非法抛 ValidationError；auto_spawn=False 但进程未由外部启动而首次调用时抛 ConnectionError 包装。

## 2.2 create_text_memory

签名：create_text_memory(content, entity_id, confidence=0.5, tags=None, source="sdk", remember_type="semantic")。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| content | str | 是 | — | 记忆正文，建议长度 8-4000 字符 |
| entity_id | str | 是 | — | 归属实体标识 |
| confidence | float | 否 | 0.5 | 置信度 0.0-1.0 |
| tags | list[str] | 否 | None | 自定义标签列表 |
| source | str | 否 | sdk | 来源标记，用于审计 |
| remember_type | str | 否 | semantic | 记忆类型 semantic/episodic/procedural |

返回值 MemoryRecord：memory_id（UUID 字符串）、entity_id、content（原文）、content_embedding（384 维向量，通常不打印）、tags、confidence、state、trigram_hash（去重哈希）、created_at、updated_at、expire_at。

异常：content 为空或超长抛 ValidationError；entity_id 不存在抛 NotFoundError；嵌入模型加载失败抛 ModalityError；写入失败抛 DatabaseError。

## 2.3 read_memory

签名：read_memory(memory_id, include_embedding=False)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| memory_id | str | 是 | — | 待读取记忆的 UUID |
| include_embedding | bool | 否 | False | 是否在返回中携带向量 |

返回值 MemoryRecord。若记忆已被 L3-L5 合并（state=MERGED），返回的 content 为其摘要正文，原内容存于合并明细字段。

异常：memory_id 格式非法抛 ValidationError；不存在抛 NotFoundError；数据库损坏抛 DatabaseError。

## 2.4 update_memory

签名：update_memory(memory_id, content=None, confidence=None, tags=None, importance=None)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| memory_id | str | 是 | — | 待更新记忆 UUID |
| content | str | 否 | None | 新正文，提供则重算向量 |
| confidence | float | 否 | None | 新置信度 |
| tags | list[str] | 否 | None | 全量替换标签 |
| importance | float | 否 | None | 重要度 0-1，影响遗忘优先级 |

返回值 MemoryRecord。更新会在 audit_trail 写入操作记录。异常 NotFoundError 于记忆不存在时，ValidationError 于内容为空、置信度越界时，DatabaseError 于写入失败时。

## 2.5 delete_memory

签名：delete_memory(memory_id, permanent=False)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| memory_id | str | 是 | — | 待删除记忆 UUID |
| permanent | bool | 否 | False | True 物理删除，False 软删除为 EXPIRED |

返回值 DeleteResult：deleted（bool）、memory_id、state（EXPIRED 或 DELETED）、permanent（bool）。软删除的记忆仍可被 L1-L5 遗忘追踪但不能被普通检索命中。异常 NotFoundError 于不存在时，ConflictError 于已是 EXPIRED 时（允许幂等重删的除外）。

## 2.6 search_memory

签名：search_memory(query, entity_id=None, top_k=10, modalities="text", tag_filter=None, importance_min=None, importance_max=None, mode="hybrid")。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| query | str | 是 | — | 检索查询文本 |
| entity_id | str | 否 | None | 限定实体，默认全库 |
| top_k | int | 否 | 10 | 返回条数 1-100 |
| modalities | str | 否 | text | text/image/audio/code/all |
| tag_filter | list[str] | 否 | None | 仅返回含全部这些标签的记忆 |
| importance_min | float | 否 | None | 最小重要度下限 |
| importance_max | float | 否 | None | 最大重要度上限 |
| mode | str | 否 | hybrid | vector/fulltext/hybrid |

返回值 list[SearchResult]，每条含 memory_id、entity_id、content_preview、modality、score、tags、created_at、state。mode=hybrid 时 score 为 RRF 融合分数。异常：query 为空抛 ValidationError；top_k 越界抛 ValidationError；FTS5 不可用降级为纯向量并记录告警。

## 2.7 create_image_memory

签名：create_image_memory(content, image_path, entity_id, confidence=0.5, tags=None)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| content | str | 是 | — | 图像的文字描述 |
| image_path | str | 是 | — | 本地图像文件绝对路径 |
| entity_id | str | 是 | — | 归属实体 |
| confidence | float | 否 | 0.5 | 置信度 |
| tags | list[str] | 否 | None | 标签 |

返回值 MemoryRecord，其 modality 字段为 image，携带 image_hash 与 CLIP 512 维向量（记入 vec_images 表）。异常：image_path 文件不存在或非图片抛 ValidationError；CLIP 未安装抛 ModalityError（提示 pip install transformers torch pillow）；文件过大抛 PayloadTooLargeError。

## 2.8 create_audio_memory

签名：create_audio_memory(content, audio_path, entity_id, confidence=0.5, tags=None, language=None)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| content | str | 是 | — | 音频的人类标注叙述 |
| audio_path | str | 是 | — | 本地音频文件绝对路径 |
| entity_id | str | 是 | — | 归属实体 |
| confidence | float | 否 | 0.5 | 置信度 |
| tags | list[str] | 否 | None | 标签 |
| language | str | 否 | None | 转录语言，None 自动检测 |

返回值 MemoryRecord（modality=audio），附 transcript 转录文本与 duration 秒数。异常：文件缺失或格式不支持抛 ValidationError；Whisper 未安装抛 ModalityError；转录超长记忆内容抛 ValidationError。

## 2.9 search_cross_modal

签名：search_cross_modal(query, modalities="all", top_k=10, query_type="text")。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| query | str | 是 | — | 查询文本或描述 |
| modalities | str | 否 | all | text/image/audio/code/all |
| top_k | int | 否 | 10 | 返回条数 |
| query_type | str | 否 | text | text/image，提供图像时按图检索 |

返回值 list[CrossModalResult]，每条含 memory_id、modality、content_preview、fusion_score、vector_distance、tags。fusion_score 由跨模态路由与加权融合排序给出（见 DIS.md §6）。异常：modalities 非法抛 ValidationError；依赖的模态未初始化且被请求时抛 ModalityError。

## 2.10 create_entity

签名：create_entity(name, entity_type, description=None, parent_entity=None)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| name | str | 是 | — | 实体名，全局唯一 |
| entity_type | str | 是 | — | agent/user/team/project |
| description | str | 否 | None | 实体描述 |
| parent_entity | str | 否 | None | 父实体 id，用于层级 |

返回值 EntityRecord：entity_id、name、entity_type、description、parent_entity、created_at。异常：name 重复抛 ConflictError；entity_type 非法抛 ValidationError；parent 不存在抛 NotFoundError。

## 2.11 link_entity

签名：link_entity(source, target, link_type, weight=1.0, metadata=None)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| source | str | 是 | — | 源实体 id |
| target | str | 是 | — | 目标实体 id |
| link_type | str | 是 | — | relationship/reference/mentions |
| weight | float | 否 | 1.0 | 关系权重 |
| metadata | dict | 否 | None | 附加元数据 |

返回值 LinkRecord：source、target、link_type、weight、metadata、created_at。异常：任一实体不存在抛 NotFoundError；link_type 非法抛 ValidationError；重复（同 source+target+type）默认更新权重而非新建。

## 2.12 get_stats

签名：get_stats(entity_id=None, since=None)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| entity_id | str | 否 | None | 限定实体，None 为全局 |
| since | str | 否 | None | ISO 时间串，仅统计其后新增 |

返回值 Stats：total_memories、by_modality（text/image/audio/code 各计数）、by_state（各状态计数）、next_l3_scan_at、last_l3_at、concepts_count、patterns_count、db_size_bytes、version。无异常路径，读取失败抛 DatabaseError。

## 2.13 export_memories

签名：export_memories(entity_id=None, format="jsonl", destination=None, include_embeddings=False)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| entity_id | str | 否 | None | 限定实体 |
| format | str | 否 | jsonl | jsonl 或 sqlite |
| destination | str | 否 | None | 导出路径，None 返回字符串 |
| include_embeddings | bool | 否 | False | 是否导出向量 |

返回值 str（若 destination 为 None）或 ExportResult（path、count、bytes_written，若写文件）。异常：写路径无权限抛 DatabaseError；format 非法抛 ValidationError。

## 2.14 import_memories

签名：import_memories(data, format="jsonl", conflict="skip", source_entity=None, dry_run=False)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| data | str | 是 | — | JSON 字符串或文件路径 |
| format | str | 否 | jsonl | jsonl 或 sqlite |
| conflict | str | 否 | skip | skip/overwrite/rename 冲突策略 |
| source_entity | str | 否 | None | 覆盖来源实体 |
| dry_run | bool | 否 | False | 试运行不落库 |

返回值 ImportSummary：imported、skipped、failed、conflicts_resolved、rows、elapsed_ms。异常：data 解析失败抛 ValidationError；dry_run=False 且磁盘满抛 DatabaseError。

## 2.15 remember_audio / remember_code（复合便捷方法）

remember_audio 等价于 create_audio_memory(content, audio_path, entity_id, ...)，返回 MemoryRecord。remember_code(content, language, source_code, entity_id, confidence=0.5) 解析代码 AST（tree-sitter），返回 MemoryRecord（modality=code），附 function_sigs、class_names、imports 字段。语言暂不支持时降级为纯文本嵌入。异常：语言不支持抛 ValidationError（或降级不抛）；解析严重失败抛 ModalityError。

## 2.16 search_by_entity（实体维度聚合检索）

签名: search_by_entity(entity_id, query=None, top_k=20)。

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|:---:|--------|------|
| entity_id | str | 是 | — | 目标实体 |
| query | str | 否 | None | 过滤性查询；None 时按最新返回 |
| top_k | int | 否 | 20 | 返回条数 1-200 |

返回值 list[SearchResult]，按实体隔离后再按相关性或时间排序。本方法的用途是在已知实体的情况下批量拉取其记忆盘点，避免先全库搜再过滤。异常: 实体不存在抛 NotFoundError；entity_id 为空抛 ValidationError。

## 2.17 count_memories（计数查询）

签名: count_memories(entity_id=None, modality=None, state=None)。三个参数均可选，全部省略时返回全库总数。返回 int（满足过滤的记录数）。本方法不拉取记录内容，适合做仪表盘计数与配额校验，开销远小于列表查询。异常: 数据库不可读抛 DatabaseError。

## 2.18 AsyncEvlevenClient

AsyncEvlevenClient 与 EvlevenClient 拥有完全相同的构造器与方法签名，仅所有方法返回 awaitable。用法示例流程：async with AsyncEvlevenClient() as client，然后 await client.create_text_memory(...)。SDK 内部使用独立事件循环管理子进程与连接池，多个并发协程可共享一个客户端实例而无需加锁——写请求在服务端经 WAL 串行化，客户端侧仅需保证同一连接的并发安全由底层实现保证。适合 FastAPI、Tornado、asyncio 程序。异常语义与同步版完全一致。

## 2.19 SDK 工作流模式

模式一，快速记录：捕获文本直接 create_text_memory，无需预建实体（entity_id 不存在时默认自动创建）。模式二，结构化沉淀：先 create_entity 建 agent/user，再写入多条记忆并 link_entity 建关系。模式三，定时存档：结合 cron 每小时 get_stats 与 export_memories 增量导出。模式四，跨程序共享：多程序共享 HTTP 模式连接一个 Web Panel，共用一个记忆库。

## 2.20 SDK 数据对象字段速查

MemoryRecord 必备字段: memory_id、entity_id、modality、content、content_preview、tags、confidence、state、created_at、updated_at。可空字段: expire_at、importance、metadata。SearchResult 必备: memory_id、entity_id、modality、content_preview、score、tags。CrossModalResult 额外含 fusion_score、vector_distance。EntityRecord 必备: entity_id、name、entity_type。LinkRecord 必备: source、target、link_type、weight。Stats 必备: total_memories、by_modality、by_state、db_size_bytes。所有对象 toString 均截断长文本，避免刷屏。

---

# 第三章 端到端集成测试场景

本章定义 10 个端到端（E2E）集成测试场景，覆盖文本、图像、音频、代码、多实体、L3 学习、导入导出、重连、降级、并发。每个场景给出前置条件、操作步骤、每步预期、判定标准。这些场景可直接映射到 TST.md 中的自动化测试用例。

## E2E-1 完整文本记忆生命周期

前置：STDIO 模式客户端已连，DB 为全新空库。

步骤一，调用 create_text_memory("今天学会用 sqlite-vec 做向量检索", "agent_01", tags=["技术","检索"])，预期返回 MemoryRecord 且 memory_id 为合法 UUID，state 为 ACTIVE。步骤二，调用 read_memory(memory_id)，预期返回 content 与写入一致。步骤三，调用 update_memory(memory_id, tags=["技术","检索","SQLite"])，预期 tags 已被替换且 updated_at 变化。步骤四，调用 search_memory("向量检索"),预期该记忆出现在结果且 score 较高。步骤五，调用 delete_memory(memory_id)（软删除），预期 state 变 EXPIRED 且普通检索不再命中。步骤六，调用 delete_memory(memory_id, permanent=True)，预期从库中彻底消失，read 抛 NotFoundError。

判定：六个步骤全部按预期即通过。

## E2E-2 图像记忆创建与跨模态检索

前置：测试图片 test_arch.png 存在，CLIP 依赖已安装。

步骤一，create_image_memory("微服务架构图，含网关与四个服务", "test_arch.png", "agent_01")，预期成功且 modality=image。步骤二，get_stats 应显示 image 模态计数为 1。步骤三，调用 search_cross_modal("架构图", modalities="image")，预期该图像记忆以高分返回。步骤四，read_memory 该记忆，预期可通过 metadata 访问到 CLIP 向量维度为 512。

判定：图像被正确向量化、索引、并可通过文本检索。

## E2E-3 音频记忆转录与检索

前置：测试音频 test_meeting.wav（普通话约 20 秒）存在，Whisper tiny 已安装。

步骤一，create_audio_memory("项目周会", "test_meeting.wav", "agent_01")，预期成功且返回 audio 记录，附 transcript。步骤二，检查 transcript 非空且包含"项目周会"等关键语义词。步骤三，search_memory("周会", modalities="text")，预期演进后的转录文本能被命中。

判定：音频经过 Whisper 转录后进入语义检索体系。

## E2E-4 代码 AST 记忆

前置：样例 Python 文件 sample.py（含一个类与两个函数）存在。

步骤一，remember_code("登录工具类", "python", "sample.py 路径", "agent_01")，预期 modality=code 且 function_sigs 列出类名下函数签名。步骤二，search_memory("登录函数", modalities="code")，预期命中。步骤三，对未注册语言（如 brainfuck）调用 remember_code，预期降级为 text_only 模式但返回成功而非崩溃。

判定：结构化代码记忆与语言降级均符合预期。

## E2E-5 多实体隔离与显式共享

前置：agent_A 与 agent_B 两个实体已创建。

步骤一，agent_A create_text_memory("内部方案", entity_id="agent_A")。步骤二，以 agent_B 身份 search_memory("内部")，预期零结果（隔离生效）。步骤三，通过 entity_link 在 agent_A 与 agent_B 之间建立 relationship 链接。步骤四，再次以 agent_B 检索，预期通过共享关系可见该记忆。

判定：默认隔离、显式共享后的可见性切换正确。

## E2E-6 L3 语义学习管道

前置：DB 干净，L3 触发阈值 scan_counter 为 100，DeepSeek 可达。

步骤一，循环写入 100 条语义记忆，其中 5 条语义高度相似（如"我爱吃苹果""苹果很好吃""苹果美味""我喜欢苹果""苹果真好吃"）。步骤二，验证写入触发 scan_counter 达到 100 后自动发起 L3 扫描。步骤三，轮询 audit 或 WS 事件等待 l3_completed。步骤四，查询被合并的 5 条记忆，预期 1 条保留 state=ACTIVE（内容为摘要），其余 4 条 state=WARM。步骤五，检索"苹果"应命中摘要记忆。

判定：L3 自动整合相似记忆并保留可检索摘要。

## E2E-7 导入导出往返零丢失

前置：干净 DB，50 条多样记忆已写入。

步骤一，export_memories(format="jsonl", destination="backup.jsonl", include_embeddings=False)，预期生成文件且条数为 50。步骤二，清空数据库（重建）。步骤三，import_memories("backup.jsonl")，预期 ImportSummary.imported=50。步骤四，逐条 read 校验 content、tags、entity_id 与导出前一致。判定：往返零丢失。

## E2E-8 WebSocket 实时事件订阅

前置：Web Panel 运行于 8765，客户端持有效 token。

步骤一，建立 WS 连接到 ws://127.0.0.1:8765/ws/agent_01。步骤二，发送订阅 memory.created 的 subscribe 消息，确认收到 subscribe.ack。步骤三，通过另一 REST 调用 create_text_memory。步骤四，WS 应在事件回调中收到 memory.created，且 payload 的 entity_id 为 agent_01、含 content_preview。步骤五，模拟断开并等待指数退避重连，预期重连后能继续收到事件。

判定：事件推送、过滤、重连三要素达标。

## E2E-9 模态降级与容错

前置：正常运行，随后人为卸载 CLIP（删除模型目录）。

步骤一，正常 create_image_memory 后再对图片发起 search_cross_modal，预期成功。步骤二，卸载 CLIP 依赖。步骤三，再次执行 create_image_memory，预期抛 ModalityError 且明确提示安装命令。步骤四，此时执行纯文本 search_memory，预期不受影响、正常工作。步骤五，重新安装 CLIP 并重启，预期图像能力恢复。

判定：单模态故障被隔离，不拖垮其余模态。

## E2E-10 并发写入与一致性

前置：单机 STDIO，DB 用 WAL 模式。

步骤一，开 8 个并发协程，每个写入 100 条不同记忆。步骤二，全部完成后 get_stats 显示 total 为 800。步骤三，随机检索若干关键词，预期都能命中对应记忆且无脏读。步骤四，并发触发 delete 与 read，预期读不会读到半删除状态。

判定：并发写不丢、不重、无脏读。

---

# 第四章 REST API 完整端点设计

本章定义 Web Panel 面向 REST 调用方的全部端点。Web Panel 通过 http.server 实现，默认端口 8765，路径遵循 /api/v1 前缀。本章给出端点全表、认证、分页、限速、通用错误、幂等语义六节。

## 4.0 端点总表

| # | 方法 | 路径 | 用途 | 认证 | 速率类 |
|:-:|:----:|:----|------|:---:|:---:|
| 1 | GET | /health | 健康检查 | 否 | 读 |
| 2 | GET | /api/v1/memories | 记忆分页列表 | 是 | 读 |
| 3 | POST | /api/v1/memories | 创建文本记忆 | 是 | 写 |
| 4 | GET | /api/v1/memories/{id} | 读取单条 | 是 | 读 |
| 5 | PATCH | /api/v1/memories/{id} | 更新记忆 | 是 | 写 |
| 6 | DELETE | /api/v1/memories/{id} | 删除记忆 | 是 | 写 |
| 7 | GET | /api/v1/search | 全文+向量混合检索 | 是 | 搜索 |
| 8 | POST | /api/v1/memories/image | 创建图像记忆 | 是 | 写 |
| 9 | POST | /api/v1/memories/audio | 创建音频记忆 | 是 | 写 |
| 10 | GET | /api/v1/entities | 实体列表 | 是 | 读 |
| 11 | POST | /api/v1/entities | 创建实体 | 是 | 写 |
| 12 | POST | /api/v1/entities/{id}/links | 建立实体关系 | 是 | 写 |
| 13 | POST | /api/v1/export | 导出记忆 | 是 | 搜索 |
| 14 | POST | /api/v1/import | 导入记忆 | 是 | 写 |
| 15 | GET | /api/v1/stats | 统计摘要 | 是 | 读 |
| 16 | GET | /api/v1/queue | 审查队列视图 | 是 | 读 |
| 17 | GET | /api/v1/ws/info | WebSocket 连接指引 | 否 | 读 |

共 17 个端点，其中 4.1 至 4.8 详述核心端点契约，其余在 4.9 简述。所有端点响应均为 JSON 对象，含 success 布尔与 data/error 字段。

## 4.1 GET /health

用途：健康检查，探活与部署就绪判定。无需认证。

查询参数：无。响应体单行 JSON：{ "success": true, "data": { "status": "ok", "version": "1.5.2", "uptime_sec": 12345, "db_wal": true, "clip_loaded": true, "whisper_loaded": true, "llm_provider": "deepseek" } }。各字段说明：status 恒为 ok 当进程存活；version 为语义化版本；uptime_sec 为启动秒数；db_wal 指示是否处于 WAL 模式；clip_loaded 与 whisper_loaded 表示两个多模态模型是否加载成功；llm_provider 为当前活动 LLM 提供方。若任一模态未加载，status 保持 ok 但对应开关为 false，健康检查不做失败判定，交由运维判断。

## 4.2 GET /api/v1/memories

用途：记忆分页列表，支持按实体、模态、状态过滤。

查询参数：entity_id（可选，限定实体）、modality（text/image/audio/code/all，默认 all）、state（ACTIVE/WARM/COLD/EXPIRED/ALL，默认 ACTIVE）、tag（可选，逗号分隔多标签）、offset（默认 0）、limit（默认 50，最大 200）、order_by（created_at/updated_at/confidence/importance，默认 created_at）。

响应体单行 JSON：{ "success": true, "data": { "items": [ { "memory_id": "…", "entity_id": "agent_01", "modality": "text", "content_preview": "今天学会…", "tags": ["技术"], "confidence": 0.8, "state": "ACTIVE", "created_at": "2026-07-31T10:00:00Z" } ], "pagination": { "total": 120, "offset": 0, "limit": 50 } } }。

响应头：X-Total-Count 返回满足过滤条件的总记录数。错误：token 无效返回 401；limit 越界返回 400。

## 4.3 POST /api/v1/memories

用途：创建一条文本记忆。

请求体单行 JSON：{ "content": "今天的会议结论", "entity_id": "agent_01", "confidence": 0.8, "tags": ["会议"], "source": "rest", "remember_type": "semantic" }。entity_id 与 content 必填。

响应 201 与 MemoryRecord 全量 JSON。错误：content 缺失返回 400 + VALIDATION_ERROR；entity_id 不存在返回 404 + NOT_FOUND；令牌错误 401；速率超限 429。

## 4.4 GET /api/v1/memories/{id}

用途：读取单条记忆全文（含向量之外的完整元数据）。

响应 200 与 MemoryRecord。错误：格式非法 400；不存在 404。

## 4.5 PATCH /api/v1/memories/{id}

用途：部分更新。请求体仅填需变更字段，如 { "tags": ["会议","纪要"], "importance": 0.9 }。content 变更会触发向量重算。响应 200 与更新后 MemoryRecord。错误：404 于不存在；400 于内容为空或置信度越界。

## 4.6 DELETE /api/v1/memories/{id}

用途：删除。查询参数 permanent=false 默认软删除，permanent=true 物理删除。响应 200 与 DeleteResult。错误：404 于不存在；409 于需要幂等重删但已删除。

## 4.7 GET /api/v1/search

用途：混合检索核心端点。

查询参数：q（必填，查询文本）、entity_id（可选）、top_k（默认 10，最大 100）、modalities（默认 all）、tag（可选）、mode（vector/fulltext/hybrid，默认 hybrid）。

响应体单行 JSON：{ "success": true, "data": { "results": [ { "memory_id": "…", "entity_id": "agent_01", "modality": "text", "content_preview": "…", "score": 0.92, "tags": [], "created_at": "…" } ], "query": "会议", "elapsed_ms": 48 } }。错误：q 缺失 400；一次性返回超限 400；429 于搜索类速率超限。

## 4.8 POST /api/v1/export 与 POST /api/v1/import

export 请求体单行 JSON：{ "entity_id": null, "format": "jsonl", "include_embeddings": false }。响应 200 返回文件内容字符串（若 format=sqlite 则返回 Base64 编码的 dump 串），响应头 Content-Disposition 可用作下载提示。

import 请求体单行 JSON：{ "data": "… 导出的 JSONL 内容 …", "format": "jsonl", "conflict": "skip", "source_entity": null, "dry_run": false }。响应 200 返回 ImportSummary。

## 4.9 其余端点简述

POST /api/v1/memories/image：body 含 content、image_b64 或 image_url 二选一、entity_id，返回 201 图像 MemoryRecord。POST /api/v1/memories/audio：body 含 content、audio_b64 或 audio_url、entity_id、language（可选），返回 201 音频 MemoryRecord。GET /api/v1/entities：返回实体分页列表，参数 entity_type 可过滤。POST /api/v1/entities：body 含 name、entity_type、description、parent_entity，返回 201 EntityRecord。POST /api/v1/entities/{id}/links：body 含 target、link_type、weight、metadata，返回 201 LinkRecord。GET /api/v1/stats：等价 SDK get_stats，无参数。GET /api/v1/queue：返回 review_queue 的分页视图，含待审查记忆列表与 L1-L5 建议。GET /api/v1/ws/info：返回 websocket 端点路径与支持的事件类型清单，供客户端程序化发现。

## 4.10 认证

除 /health 与 /ws/info 外，所有端点要求请求头携带 Authorization: Bearer <token>。token 来源：服务器启动时读取环境变量 EVLEVEN_API_TOKEN；若未设置，服务器自动生成一个随机 32 字符 token 并打印到启动日志，此时运维须从日志抄录并在客户端配置。认证失败统一返回 401，响应体含 WWW-Authenticate: Bearer 提示。token 验证采用常量时间比较，防止时序攻击。令牌泄露时需重启服务器并更换 EVLEVEN_API_TOKEN。

## 4.11 分页

所有列出版本端点的分页均由 offset 与 limit 承担。默认 offset=0、limit=50，limit 上限 200，超出按 200 截断并在响应中提示。响应体 pagination 对象给出 total、offset、limit 三字段；响应头 X-Total-Count 给出当前过滤条件总数。当被过滤出的总量在快速变化时，X-Total-Count 允许与 items 长度不一致，客户端应以 items 为准做翻页终止判断。深分页（offset 过大）性能优化策略见 DEP.md 与性能附录。

## 4.12 速率限制

Web Panel 内置按令牌维度滑窗限速。分三类配额：读操作 100 次/分钟（memories 列表、entities、stats、health）、写操作 30 次/分钟（create/update/delete/import）、搜索/导出 10 次/分钟（search/export/ws?）。超过配额统一返回 429 Too Many Requests，响应体含 Retry-After 秒数。每个响应均携带三头：X-RateLimit-Limit（该类别每分钟限额）、X-RateLimit-Remaining（剩余次数）、X-RateLimit-Reset（重置的 Unix 时间戳）。客户端应尊重 X-RateLimit-Remaining，提前降低请求频率，而非等被 429 后再重试。

## 4.13 通用错误结构

所有非 2xx 响应体固定为单行 JSON：{ "success": false, "error": { "code": "NOT_FOUND", "message": "记忆不存在", "recoverable": true, "retryable": false, "status": 404 } }。code 与错误码目录的对应关系：VALIDATION_ERROR（400）、UNAUTHORIZED（401）、FORBIDDEN（403）、NOT_FOUND（404）、CONFLICT（409）、PAYLOAD_TOO_LARGE（413）、RATE_LIMITED（429）、MODALITY_UNAVAILABLE（503）、DATABASE_ERROR（500）、INTERNAL（500）。recoverable 表示是否可自行修复后重放，retryable 表示是否允许幂等重试。

## 4.14 幂等语义

POST /api/v1/memories、/image、/audio 支持可选请求头 Idempotency-Key，服务端以此作为幂等键缓存写结果。相同幂等键重复提交返回首次结果而非重复落库，缓存时长 24 小时。DELETE 天然幂等（重复删已删除项在永久模式下返回 200 相同结果，软删除模式下返回 409 提示已删）。IMPORT 依赖 conflict 策略决定重复导入行为。

---

# 第五章 WebSocket 完整事件规范

本章定义 Web Panel 的 WebSocket 实时通道契约，包括连接、握手、订阅模型、事件类型、事件载荷、心跳与重连。

## 5.1 连接与握手

连接端点为 ws://<host>:<port>/ws/<entity_id>，entity_id 为必填路径段，表示该连接关注哪个实体的消息空间。建连方式有两种。第一种 Header 令牌：在 WebSocket 握手请求头携带 Authorization: Bearer <token>。第二种查询参数：在 URL 追加 ?token=<token>。二者选其一，都缺失则服务器拒绝握手并返回 401 关闭码。握手成功即进入 OPEN 状态。

## 5.2 订阅模型

连接建立后默认不推送任何业务事件，客户端必须显式订阅。发送一条 subscribe 消息，载荷为单行 JSON：{ "type": "subscribe", "topics": ["memory.created", "memory.updated", "stats.changed", "l3_completed"] }。服务器校验 topics 合法性后回复 ack：{ "type": "subscribe.ack", "subscribed": ["memory.created", "memory.updated", "stats.changed", "l3_completed"], "unknown": [] }。取消订阅 send { "type": "unsubscribe", "topics": [...] }。支持顶级通配 memory.* 订阅全部记忆事件。每个 entity 的订阅者列表独立维护，事件按实体隔离推送，agent_A 订阅者不会收到 agent_B 的事件。

## 5.3 事件类型总表

| 事件类型 | 方向 | 触发时机 | 关键字段 |
|---------|:---:|---------|---------|
| memory.created | server到client | 新记忆落库 | memory_id,entity_id,modality,content_preview |
| memory.updated | server到client | 记忆更新 | memory_id,changed_fields,diff_preview |
| memory.forgotten | server到client | L1-L5 遗忘淘汰 | memory_id,reason,level |
| memory.merged | server到client | L3 合并完成 | memory_id,merged_count |
| stats.changed | server到client | 写入或扫描后 | delta_total,delta_write,scan_counter |
| review.new | server到client | 新审查项入队 | review_id,memory_ids |
| l3_completed | server到client | L3 扫描结束 | scan_id,merged_count,warmed_count |
| l4_completed | server到client | L4 扫描结束 | concept_count,new_concepts |
| l5_completed | server到client | L5 扫描结束 | pattern_count,new_patterns |
| llm_fallback | server到client | LLM 触发降级 | primary,failed,fallback |
| alert | server到client | 异常或阈值告警 | severity,message,code |

memory.created 的完整载荷示例（单行 JSON）：{ "type": "memory.created", "ts": "2026-07-31T11:00:00Z", "entity_id": "agent_01", "data": { "memory_id": "…", "modality": "text", "content_preview": "今天的会议结论…", "tags": ["会议"] } }。memory.updated 额外携带 changed_fields 数组与 diff_preview 字符串。memory.forgotten 携带 reason（如 l2_recency/l3_merged/l4_redundant）与 level。l3_completed 携带 scan_id、merged_count、warmed_count。

## 5.4 心跳与保活

服务器每 30 秒向每个连接发送一条 ping 帧（Wesocket 协议级 ping），客户端必须响应 pong，否则服务器在 60 秒后判定连接死掉并强制关闭。客户端侧若 45 秒内未收到任何消息（含 ping）也可自行判定链路异常并触发重连。若使用 HTTP 模式下的幂等写操作配合心跳，可保证长时间驻留的监听体稳定不丢失事件。

## 5.5 重连策略

客户端断开后采用指数退避重连：第一次停 1 秒，第二次停 2 秒，第三次 4 秒，第四次 8 秒，第五次 16 秒，最多重连 5 次。第五次失败后进入降级模式：客户端转为轮询 REST GET /api/v1/memories 兜底，每 60 秒一次，直到 WS 恢复或客户端主动放弃。重连成功后客户端应重新执行 subscribe 以恢复订阅（服务器不记忆断线前订阅）。为避免重连风暴，多客户端应随机化初始重连退避基值 ±20%。

## 5.6 事件投递保障

默认投递语义为尽力而为（at-most-once）。若业务需要强可靠，客户端应订阅 memory.created 并辅以 5.5 的轮询兜底，用内存里的 last_processed_memory_id 与轮询结果对账补漏。服务器不保留离线消息队列（项目禁 Redis/RabbitMQ 为强制约束），因此高可靠诉求一律走"WS + REST 轮询"双通道模式，见 DIS.md §10.2 的 push/poll 混合设计。

---

# 第六章 故障注入测试场景

本章定义在 evleven 上执行的故障注入测试。目的不是破坏，而是验证系统在组件异常下仍能返回结构化错误、不崩溃、可恢复。共 8 个故障场景，每个含注入手法、预期行为、恢复验证。

## FI-1 LLM 延时与超时注入

注入手法：在 LLMClient 与 DeepSeek 之间插入一个 5 秒延迟代理（或设 EVLEVEN_LLM_TIMEOUT=3 强制超时）。触发一次 L3 扫描。

预期行为：L3 扫描不应整体崩溃。若单次 LLM 调用超时，扫描任务记录 failure 并重置 scan_counter，等待下轮触发；日志出现 llm_timeout 告警并触发 llm_fallback 事件改走 DASHSCOPE。恢复验证：网络恢复后再次写入到达阈值，L3 正常完成。

## FI-2 CLIP 卸载注入

注入手法：运行中将模型缓存目录 CLIP 相关文件改名或删除，使 CLIPModel.from_pretrained 失败。

预期行为：create_image_memory 抛 ModalityError 并提示安装命令；search_cross_modal 中 image 通道被跳过，仅返回文本/代码结果；纯文本 search_memory 完全不受影响；数据库不因模态故障而损坏。恢复验证：恢复模型文件并重启，图像能力恢复。

## FI-3 Whisper 转录失败注入

注入手法：传入一个损坏/非音频文件（如把 .txt 改名 .wav）。预期 create_audio_memory 抛 ValidationError（文件不可解码）而非静默吞掉；若传入合法音频但解码中途出错，返回 ModalityError；已写入的音频记忆若转录失败不应留下残缺向量。恢复验证：替换为合法音频即成功。

## FI-4 磁盘满注入

注入手法：用磁盘配额工具将 DB 目录可用空间限制到 1MB，随后持续写入。

预期行为：写入到达 SQLITE_FULL 时返回明确的 DATABASE_ERROR（code=DATABASE_ERROR, recoverable=true），进程不崩溃、实时事件通道不中断、健康检查仍响应 ok。清理配额后，同一客户端无需重建即可恢复正常写入。恢复验证：get_stats 仍可读取，写入恢复后 audit 记录完整。

## FI-5 数据库文件损坏注入

注入手法：用 hex 工具在 memory.db 的附近页写入随机字节模拟页损坏，或直接删除 WAL 后杀死进程。

预期行为：启动时 SQLite 完整性检查（PRAGMA integrity_check）失败则进入安全模式：禁止写，只允许只读，日志打印损坏详情；已缓存向量内存区仍可用做只读检索。若损坏率低，可尝试自动恢复（journal）。恢复验证：从备份还原 memory.db 后完整恢复。

## FI-6 REST 令牌错误注入

注入手法：分别以缺失 Authorization 头、错误 token、过期 token 访问 /api/v1/memories。

预期行为：缺失头返回 401 + UNAUTHORIZED；错误 token 返回 401（与缺失同响应，防枚举）；过期 token 返回 401 + message 提示重新获取。绝不应返回 500 或泄露 DB 结构。恢复验证：用正确 token 访问即 200。

## FI-7 端口冲突注入

注入手法：先启动一个占用 8765 的进程，再启动 Web Panel。

预期行为：Web Panel 启动日志打印端口冲突告警 WEB-001，并按 DEP.md 方案尝试 MEMORY_FORGE_WEB_PORT 备用端口或直接失败退出而不挂死。此时 MCP STDIO 通道不受影响（STDIO 不经端口），记忆写入照常。恢复验证：关闭占用进程后重启 Web Panel 恢复。

## FI-8 并发写放大注入

注入手法：用 32 个并发协程同时调 create_text_memory（无速率限制的 SDK 通道），每个写 500 条。

预期行为：WAL 模式下不出现 WriteDB 锁死；慢的写排队而非失败（除非触发实际磁盘/内存极限）；最终总数精确等于 16000；重复 trigram_hash 去重生效，语义完全相同的记忆不重复落库。恢复验证：计数准确即通过。

## FI-9 超长与空载荷注入

注入手法：分别传入空字符串 content、仅空白字符 content、超过正文上限的 content、超长 tags 数组、超限 top_k。

预期行为：空与纯空白抛 ValidationError（code 带 EMPTY_CONTENT 细分）；超长 content 抛 ValidationError 并提示长度区间 8-4000；超长 tags 抛 ValidationError；top_k 越界抛 ValidationError。所有情形均返回 400 结构体，不产生半写入记录，DB 完整性不受影响。恢复验证：修正载荷后重试即成功。

## FI-10 重复记忆去重注入

注入手法：连续写入两条语义完全相同的 content（触发 trigram_hash 相同）。

预期行为：第二条默认被判定为重复，update 已有记录而非新建——返回第一条的 memory_id 并在响应标记 duplicate=true；数据库 total 计数不因重复写入而虚增。当业务确实需要存储同内容多实例时，可通过 remember_type 或 metadata 区分以避免误合并。恢复验证：检查 total 与 audit 记录确认无重复落库。

## FI-11 树状递归 AST 深嵌套注入

注入手法：构造一个深度超过 500 层的嵌套表达式代码文件，调用 remember_code。

预期行为：tree-sitter 解析需保证退出（不栈溢出、不无限递归）。超过配置的 max_depth（默认 200）时按深度截断并记录截断告警，仍产生可用向量；不因极端输入而崩溃或挂起。恢复验证：正常深度文件解析结果不受影响。

## FI-12 WebSocket 事件风暴注入

注入手法：一次性并发写入 1000 条记忆，观察同一 TCP 连接上的事件推送。

预期行为：服务器不因事件洪峰而阻塞写入主路径；客户端背压机制生效——连接缓冲接近上限时服务器丢弃非关键事件（丢 packet 记录 drop 计数）并发送 alert 事件提示订阅方；高可靠性订阅方可依赖 5.6 的轮询兜底补漏。恢复验证：事件队列清空后推送恢复正常，stats.changed 增量准确。

---

# 第七章 集成辅助与最佳实践

## 7.1 连接生命周期管理

STDIO 模式子进程由客户端或 SDK 管理生命周期。SDK 默认 auto_spawn=True，在 __del__ 与上下文管理器退出时自动终止子进程；推荐使用 with EvlevenClient() as client 确保资源释放。HTTP 模式的 Web Panel 作为长期守护进程由 DEP.md 的 systemd/supervisor 托管，客户端只需管理连接复用（连接池 + URL 级缓存）。

## 7.2 密钥与安全

API 密钥一律经环境变量或 SDK 构造器注入，严禁硬编码进代码或提交进 Git。HTTP 模式明文密钥仅限内网；对外暴露时按 DEP.md 配置 TLS（HTTPS/WSS）与 OAuth 2.1。令牌若入库，默认仅存其 SHA-256 摘要而非明文。

## 7.3 性能与容量提示

文本记忆与检索为最低延迟路径。图像记忆首次须加载 CLIP（约 150MB，首次加载秒级）；音频依赖 Whisper tiny（39MB），转录延迟约为音频时长的数倍，建议音频片段长度小于 5 分钟。检索 top_k 越大越慢，默认 10 已均衡。内存敏感场景可裁剪 embedding 缓存，细节见性能附录。

## 7.4 常见集成错误排查

症状一，工具在宿主中不可见——检查 JSON 语法、Python 绝对路径、重启宿主。症状二，调用报 ValidationError——核对必填参数与数据类型。症状三，AuthError——确认 token 未过期且为 Bearer 前缀。症状四，ModalityError——确认对应模型已安装，先跑纯文本验证链路。症状五，429——降低频率或提升配额。症状六，事件收不到——确认已 subscribe 且实体隔离匹配。

---

# 第八章 集成验证矩阵

下表汇总各客户端的支持情况与已完成的验证状态。

| 集成目标 | STDIO 模式 | HTTP/REST | WebSocket | 验证状态 |
|---------|:---:|:---:|:---:|:---:|
| Claude Desktop | 支持 | 不支持 | 不支持 | 已通过，15 工具可见 |
| Hermes Agent | 支持 | 通过 CLI 间接 | 通过 CLI 间接 | 已通过，工具可见 |
| Cursor IDE | 支持 | 不支持 | 不支持 | 已通过，工具可见 |
| Codex CLI | 支持 | 不支持 | 不支持 | 已通过，工具可见 |
| VS Code + Continue | 支持 | 不支持 | 不支持 | 已通过 |
| 自定义 Python SDK | 支持 | 支持 | 支持 | SDK 全方法通过 |
| Web Panel REST | — | 支持 | 支持 | 17 端点 + 全部事件 |

说明：MCP 宿主原生只走 STDIO；REST 与 WebSocket 由 Web Panel 提供，适合自定义客户端与 Web 界面。SDK 的同步与异步两套 API 覆盖率一致。

---

# 第九章 关联文档

| 文档 | 相关章节 | 关系 | 本文档对应章节 |
|------|---------|------|---------------|
| PRD-Core.md | 第 6 章 MCP 工具设计 | 15 个工具的顶层定义与产品语义 | 第 1、2 章的工具与 SDK 映射 |
| Appendix-B.md | 第 1 章 API 规格、第 3 章错误码目录 | 工具参数契约与 70+ 错误码权威来源 | 第 2 章异常、第 4 章通用错误结构 |
| DIS.md | 第 2 章 MemoryForgeDB、第 7 章 MCPServer、第 10 章 WebPanel | 服务端实现规格，定义行为细节 | 全部章节的实现依据 |
| DEP.md | 第 2 章端口与部署、第 6 章部署模式 | STDIO/HTTP/WebSocket 的部署与端口拓扑 | 第 1 章配置、第 4-5 章端点与事件 |
| TST.md | 各测试领域 | 自动化用例与本文档 E2E/故障场景一一对应 | 第 3 章 E2E、第 6 章故障注入 |
| TECH-ANCHOR.md | 必用/禁用技术栈 | 约束接入层可选依赖（禁 Redis 等） | 第 5 章事件投递,第 7 章性能 |
| OPS.md | 运维监控 | 健康检查、告警、限流运维视图 | 第 4 章 health/限流、第 6 章故障恢复 |

---

# 第十章 API 版本演进策略

## 10.1 版本化规则

REST 路径自 /api/v1 锚定，Session 内允许多版本并存：新增字段向后兼容时只在旧版本对象追加字段，不破坏旧客户端；破坏性变更必须新开 /api/v2 并保留 v1 至少两个小版本。MCP 工具采用语义化版本，新增工具不破坏既有工具；工具签名变更走 deprecated 标记过渡。WebSocket 事件载荷若增字段，遵守"只增不改删"原则，新字段用可选 undefined 语义，旧客户端忽略即可。

## 10.2 兼容性保证

SDK 承诺两点向后兼容：一是 EvlevenClient 的既有方法签名不做破坏性改动，新参数一律带默认值追加在签名末尾；二是返回的数据对象新增属性无副作用，旧代码按属性名取值不受影响。底层数据库 schema 迁移由 PRD 与 DIS 的迁移机制接管，见 DIS 数据迁移章节。

## 10.3 弃用流程

任何 API 元素进入弃用需满足：发布时保留至少 1 个大版本；docs 头条标注 deprecation 与迁移指引；日志或用例提示新 API；两个版本后由运维确认无流量再删除。

---

# 版本历史

| 版本 | 日期 | 变更 |
|------|------|------|
| v1.0 | 2026-07-31 | 初始 API 与集成规格 |
| v2.0 | 2026-07-31 | 全量重写：5+Client 完整 JSON、Python SDK 14 方法含参数表、10 个 E2E、17 个 REST 端点、WebSocket 完整规范、8 个故障注入、关联文档 7 引用 |

---

## 附：SDK 快速参考索引

常用方法的速查：建实体 create_entity → 写文本 create_text_memory → 写图像 create_image_memory → 写音频 create_audio_memory → 写代码 remember_code → 混合检索 search_cross_modal → 生命周期 read/update/delete → 统计 get_stats → 迁移 export_memories / import_memories → 关联 link_entity。所有方法均返回打印友好对象，开发时可连续调用并打印观察。
