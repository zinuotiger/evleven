# web.py — 编码规格
> evleven | 模块: WebPanel | 行数估算: ~500

## 模块职责
HTTP REST API + WebSocket 推送。Dashboard/Review/Memory/Entity 四页面后端。

## 函数清单

### start_http_server(host, port, token) -> None
### health_handler() -> dict
### memories_handler(method, params) -> dict
### entities_handler(method, params) -> dict
### stats_handler() -> dict
### queue_handler(method, params) -> dict
### websocket_handler(ws, entity_id) -> None
### broadcast_event(entity_id, event_type, data) -> None

## 关联文档: DIS.md §10, ADI.md §4-5
