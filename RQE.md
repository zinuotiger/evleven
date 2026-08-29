# evleven — 需求追溯矩阵 (RQE.md)
> 版本: v1.0 | 日期: 2026-07-31

## 需求→设计→实现→测试 追溯

| 需求 ID | 需求描述 | 来源 | 设计文档 | 实现模块 | 测试用例 |
|---------|---------|------|---------|---------|---------|
| REQ-001 | 创建文本语义记忆 | PRD-Core §6 | DIS §2.4 | db.py::remember_fact | TC-DB-001~005 |
| REQ-002 | 语义记忆检索 | PRD-Core §4 | DIS §2.5 | db.py::recall_semantic | TC-DB-006~010 |
| REQ-003 | 记忆遗忘(软删除) | PRD-Core §5 | DIS §2.6 | db.py::forget | TC-DB-011~013 |
| REQ-004 | 混合检索(向量+FTS5) | PRD-Core §6 | DIS §2.7 | db.py::search_memory | TC-DB-014~017 |
| REQ-005 | 图像记忆创建 | PRD-Core §4/§6 | DIS §3 | clip_retriever.py | TC-CLIP-001~012 |
| REQ-006 | 音频记忆创建 | PRD-Core §4/§6 | DIS §4 | whisper_transcriber.py | TC-WHIS-001~010 |
| REQ-007 | 代码记忆创建 | PRD-Core §4/§6 | DIS §5 | code_ast.py | TC-AST-001~010 |
| REQ-008 | 跨模态检索 | PRD-Core §7 | DIS §6 | cross_modal.py | TC-CM-001~008 |
| REQ-009 | L1 TTL 过期 | PRD-Core §5 | DIS §8.1 | scheduler.py | TC-SCH-001~002 |
| REQ-010 | L2 访问衰减 | PRD-Core §5 | DIS §8.2 | scheduler.py | TC-SCH-003~004 |
| REQ-011 | L3 记忆整合 | PRD-Core §4 | DIS §8.3 | scheduler.py | TC-SCH-005~007 |
| REQ-012 | L4 概念抽取 | PRD-Core §4 | DIS §8.4 | scheduler.py | TC-SCH-008 |
| REQ-013 | L5 过程蒸馏 | PRD-Core §4 | DIS §8.5 | scheduler.py | TC-SCH-009~010 |
| REQ-014 | MCP 工具注册 | PRD-Core §6 | DIS §7 | server.py | TC-SRV-001~010 |
| REQ-015 | 实体管理 | PRD-Core §6 | DIS §2 | db.py | TC-DB-SRV |
| REQ-016 | 审计日志 | Appendix-E §4 | DIS §2.2 | db.py | TC-DB-019 |
| REQ-017 | LLM Fallback | ADD ADR-9 | DIS §9 | llm.py | TC-LLM-001~008 |
| REQ-018 | Web 管理面板 | PRD-Core §6 | DIS §10 | web.py | TC-INT-011~012 |
| REQ-019 | 跨实体隔离 | PRD-Core §4 | DIS §2.5 | db.py | TC-DB-009, TC-INT-007 |
| REQ-020 | 多模态 L3-L5 | PRD-Core §4 | DIS §8 | scheduler.py | TC-INT-004~006 |
| REQ-021 | 导入导出 | Appendix-B §1 | DIS §2.8 | db.py | TC-INT-008 |
| REQ-022 | WebSocket 推送 | ADI §5 | DIS §10.2 | web.py | TC-INT-011 |
