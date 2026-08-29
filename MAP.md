# evleven — 架构映射 (MAP.md)
> 版本: v1.0 | 日期: 2026-07-31

## 系统组件架构


┌─────────────────────────────────────────────────────────────┐
│                    MCP Client Layer                          │
│  Claude Desktop │ Hermes Agent │ Codex CLI │ Cursor        │
└──────────────────────┬──────────────────────────────────────┘
                       │ MCP Protocol (STDIO / HTTP)
                       ▼
┌─────────────────────────────────────────────────────────────┐
│                 MCP Transport Layer                          │
│  ┌──────────────┐  ┌──────────────────┐                    │
│  │ STDIO Server  │  │ HTTP/SSE Server   │                   │
│  └──────┬───────┘  └────────┬─────────┘                    │
├─────────┼───────────────────┼──────────────────────────────┤
│         ▼                   ▼                               │
│  ┌──────────────────────────────────────┐                  │
│  │         MCP Tool Dispatcher           │                  │
│  │  15 Tools + 6 Resources + Prompts    │                  │
│  └──────────┬───────────────────────────┘                  │
│             │                                               │
│  ┌──────────┴───────────────────────────┐                  │
│  │         Business Logic Layer          │                  │
│  │  ┌──────────┐  ┌──────────────────┐  │                  │
│  │  │ CRUD     │  │ ForgetScheduler  │  │                  │
│  │  │ Engine   │  │ L1→L2 (inline)   │  │                  │
│  │  └────┬─────┘  │ L3/L4/L5 (sync)  │  │                  │
│  │       │         └────────┬─────────┘  │                  │
│  │  ┌────┴──────────────────┴──────────┐ │                  │
│  │  │         LLM Client               │ │                  │
│  │  │  DeepSeek (primary)              │ │                  │
│  │  │  DashScope (fallback)            │ │                  │
│  │  │  Rule-based (degradation)        │ │                  │
│  │  └──────────────┬───────────────────┘ │                  │
│  └─────────────────┼─────────────────────┘                  │
│                    │                                         │
│  ┌─────────────────┴─────────────────────┐                  │
│  │           Storage Engine               │                  │
│  │  ┌──────────┐┌──────────┐┌──────────┐ │                  │
│  │  │ SQLite   ││sqlite-   ││  FTS5    │ │                  │
│  │  │ (WAL)    ││vec       ││          │ │                  │
│  │  └──────────┘└──────────┘└──────────┘ │                  │
│  │  ┌──────────┐┌──────────┐┌──────────┐ │                  │
│  │  │  CLIP    ││ Whisper  ││tree-     │ │                  │
│  │  │ (图像)   ││ (音频)   ││sitter    │ │                  │
│  │  └──────────┘└──────────┘└──────────┘ │                  │
│  │         memory_forge.db               │                  │
│  └───────────────────────────────────────┘                  │
│                                                              │
│  ┌───────────────────────────────────────┐                  │
│  │           Web Panel (optional)          │                  │
│  │  HTTP Server + REST API + WebSocket   │                  │
│  └───────────────────────────────────────┘                  │
└─────────────────────────────────────────────────────────────┘

## 技术栈

| 层 | 技术 | 选型理由 |
|----|------|---------|
| Language | Python 3.11+ | AI Agent 生态主流 |
| MCP Framework | FastMCP | 装饰器风格，开发快 |
| Database | SQLite 3.40+ (WAL) | 零进程，单文件 |
| Text Vector | sqlite-vec | 同事务，零额外进程 |
| Image Vector | CLIP ViT-B/32 | 512-dim，CPU 可跑，跨模态 |
| Audio | Whisper tiny | 39MB 本地，离线转录 |
| Code AST | tree-sitter | 结构化解析，多语言 |
| Full-Text | FTS5 | SQLite 内置 |
| Embedding | all-MiniLM-L6-v2 | 22MB，384-dim |
| LLM | DeepSeek v4-pro | 性价比，中文，可达 |
| LLM Fallback | DashScope qwen-max | 阿里云备份 |
| Web Panel | HTTP + REST + WebSocket | 轻量内置 |
| License | Apache 2.0 | 完全开源 |
