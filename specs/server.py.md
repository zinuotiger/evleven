# server.py — 编码规格
> evleven | 模块: MCPServer | 行数估算: ~450

## 模块职责
FastMCP 服务器。注册 15 个 MCP 工具和 6 个 MCP 资源。处理 STDIO JSON-RPC 协议。参数验证、错误映射、审计日志自动注入 entity_id。

## 函数清单

### register_all_tools(mcp: FastMCP) -> None
功能: 注册 15 个 MCP 工具——memory_create, memory_read, memory_update, memory_delete, memory_delete_permanent, memory_search, memory_queue_add, memory_queue_process, memory_export, memory_import, entity_create, entity_link, memory_stats, memory_create_image, memory_create_audio, memory_search_cross_modal

### register_all_resources(mcp: FastMCP) -> None
功能: 注册 6 个资源 URI——memory://, entity://, queue://, stats://, memory://image/, memory://audio/

### tool_handler(tool_name, params, context) -> dict
伪代码: ① 提取 entity_id from context ② 路由到对应 handler ③ 参数验证 ④ 调用业务逻辑 ⑤ 异常→MCP 错误码 ⑥ 返回 JSON

## 关联文档: DIS.md §7, Appendix-B.md §1
