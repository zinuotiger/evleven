"""
evleven - Web 面板模块
HTTP REST API + WebSocket 实时通知。
提供记忆管理、实体管理、统计、队列的 REST 接口。
WebSocket 推送记忆变更事件。
"""

import json
import time
import logging
import threading
from typing import Optional, List, Dict, Any
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

logger = logging.getLogger("evleven.web")

# 错误码
ERR_AUTH_001 = "ERR-AUTH-001"  # Missing or invalid API token
ERR_SYS_001 = "ERR-SYS-001"    # Internal server error


class WebError(Exception):
    """Web 模块异常"""
    def __init__(self, code: str, message: str, http_status: int = 400):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"{code}: {message}")


class WebPanel:
    """
    Web 面板。

    REST API:
    - GET  /health - 健康检查
    - GET  /api/v1/memories - 列出记忆
    - POST /api/v1/memories - 创建记忆
    - GET  /api/v1/memories/{id} - 读取记忆
    - PUT  /api/v1/memories/{id} - 更新记忆
    - DELETE /api/v1/memories/{id} - 删除记忆
    - GET  /api/v1/memories/search - 搜索记忆
    - GET  /api/v1/entities - 列出实体
    - POST /api/v1/entities - 创建实体
    - GET  /api/v1/stats - 统计信息
    - GET  /api/v1/queue - 队列状态
    - POST /api/v1/queue/process - 处理队列
    - GET  /api/v1/cross-modal/search - 跨模态搜索

    WebSocket:
    - WS /ws - 实时事件推送
    """

    def __init__(self, db, mcp_server=None, cross_modal=None,
                 host: str = "0.0.0.0", port: int = 8765,
                 api_token: str = None):
        """
        初始化 Web 面板。

        Args:
            db: MemoryForgeDB 实例
            mcp_server: MCPServer 实例
            cross_modal: CrossModalFusion 实例
            host: 监听地址
            port: 监听端口
            api_token: API 认证 token（可选）
        """
        self.db = db
        self.mcp_server = mcp_server
        self.cross_modal = cross_modal
        self.host = host
        self.port = port
        self.api_token = api_token

        self._server = None
        self._thread = None
        self._running = False
        self._ws_clients = []
        self._ws_lock = threading.Lock()

        logger.info(f"WebPanel initialized, host={host}, port={port}, "
                    f"auth={'enabled' if api_token else 'disabled'}")

    def _check_auth(self, headers) -> bool:
        """检查 API 认证"""
        if not self.api_token:
            return True

        auth_header = headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
            return token == self.api_token

        # 也支持 X-API-Token header
        token = headers.get("X-API-Token", "")
        return token == self.api_token

    def _json_response(self, handler, data: Dict[str, Any], status: int = 200):
        """发送 JSON 响应"""
        response = json.dumps(data, ensure_ascii=False, indent=2)
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(response.encode("utf-8"))))
        handler.send_header("Access-Control-Allow-Origin", "*")
        handler.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        handler.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Token")
        handler.end_headers()
        handler.wfile.write(response.encode("utf-8"))

    def _error_response(self, handler, code: str, message: str, status: int = 400):
        """发送错误响应"""
        self._json_response(handler, {"error": {"code": code, "message": message}}, status)

    def _parse_body(self, handler) -> Dict[str, Any]:
        """解析请求体"""
        content_length = int(handler.headers.get("Content-Length", 0))
        if content_length == 0:
            return {}
        body = handler.rfile.read(content_length)
        try:
            return json.loads(body.decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    def _get_query_params(self, path: str) -> Dict[str, List[str]]:
        """获取查询参数"""
        parsed = urlparse(path)
        return parse_qs(parsed.query)

    def health_handler(self) -> Dict[str, Any]:
        """健康检查"""
        return {
            "status": "ok",
            "service": "evleven",
            "version": "1.0.0",
            "timestamp": int(time.time()),
            "db_connected": self.db is not None,
        }

    def memories_handler(self, method: str, path: str, body: Dict[str, Any],
                         query_params: Dict[str, List[str]]) -> Dict[str, Any]:
        """记忆处理"""
        # 解析路径
        parts = path.strip("/").split("/")
        # parts: ['api', 'v1', 'memories', ...]

        if len(parts) >= 4 and parts[3] == "search":
            # GET /api/v1/memories/search
            query = query_params.get("q", [""])[0]
            entity_id = query_params.get("entity_id", [None])[0]
            top_k = int(query_params.get("top_k", ["10"])[0])
            results = self.db.search_memory(query, entity_id, top_k)
            return {"results": results, "total": len(results)}

        if len(parts) >= 4 and parts[3]:
            memory_id = parts[3]

            if method == "GET":
                memory = self.db.get_memory(memory_id)
                if not memory:
                    raise WebError("ERR-NF-001", "Memory not found", 404)
                return {"memory": memory}

            elif method == "PUT":
                content = body.get("content")
                confidence = body.get("confidence")
                tags = body.get("tags")
                result = self.db.update_memory(memory_id, content, confidence, tags)
                return {"memory": result}

            elif method == "DELETE":
                permanent = body.get("permanent", False) if body else False
                reason = body.get("reason", "user_request") if body else "user_request"
                self.db.forget(memory_id, permanent=permanent, reason=reason)
                return {"success": True, "action": "permanent_delete" if permanent else "soft_delete"}

        else:
            if method == "GET":
                # 列出记忆
                entity_id = query_params.get("entity_id", [None])[0]
                limit = int(query_params.get("limit", ["50"])[0])
                offset = int(query_params.get("offset", ["0"])[0])

                cur = self.db.db.cursor()
                if entity_id:
                    cur.execute("""
                        SELECT id, entity_id, type, content, confidence, state,
                               created_at, updated_at, times_recalled
                        FROM memories
                        WHERE entity_id = ? AND state != 'MERGED'
                        ORDER BY created_at DESC LIMIT ? OFFSET ?
                    """, (entity_id, limit, offset))
                else:
                    cur.execute("""
                        SELECT id, entity_id, type, content, confidence, state,
                               created_at, updated_at, times_recalled
                        FROM memories
                        WHERE state != 'MERGED'
                        ORDER BY created_at DESC LIMIT ? OFFSET ?
                    """, (limit, offset))

                memories = [dict(row) for row in cur.fetchall()]
                return {"memories": memories, "limit": limit, "offset": offset}

            elif method == "POST":
                content = body.get("content", "")
                entity_id = body.get("entity_id", "")
                confidence = body.get("confidence", 0.5)
                tags = body.get("tags")
                source = body.get("source", "api")

                if not content:
                    raise WebError("ERR-VAL-001", "content is required")
                if not entity_id:
                    raise WebError("ERR-VAL-001", "entity_id is required")

                result = self.db.remember_fact(content, entity_id, confidence, tags, source)
                self._broadcast_event(entity_id, "memory_created", {"memory_id": result["id"]})
                return {"memory": result}

        raise WebError("ERR-VAL-002", "Invalid request", 400)

    def entities_handler(self, method: str, path: str, body: Dict[str, Any],
                         query_params: Dict[str, List[str]]) -> Dict[str, Any]:
        """实体处理"""
        if method == "GET":
            cur = self.db.db.cursor()
            cur.execute("""
                SELECT id, name, type, description, created_at
                FROM entities
                ORDER BY created_at DESC
            """)
            entities = [dict(row) for row in cur.fetchall()]
            return {"entities": entities, "total": len(entities)}

        elif method == "POST":
            name = body.get("name", "")
            entity_type = body.get("type", "custom")
            description = body.get("description")
            parent_entity = body.get("parent_entity")

            if not name:
                raise WebError("ERR-VAL-001", "name is required")

            entity = self.db.create_entity(name, entity_type, description, parent_entity)
            return {"entity": entity}

        raise WebError("ERR-VAL-002", "Invalid request", 400)

    def stats_handler(self, query_params: Dict[str, List[str]]) -> Dict[str, Any]:
        """统计信息"""
        entity_id = query_params.get("entity_id", [None])[0]
        stats = self.db.get_stats(entity_id)
        return {"stats": stats}

    def queue_handler(self, method: str, path: str, body: Dict[str, Any],
                      query_params: Dict[str, List[str]]) -> Dict[str, Any]:
        """队列处理"""
        parts = path.strip("/").split("/")

        if len(parts) >= 4 and parts[3] == "process":
            if method == "POST":
                batch_size = body.get("batch_size", 10)
                action = body.get("action", "review")
                result = self.db.queue_process(batch_size, action)
                return {"result": result}

        if method == "GET":
            cur = self.db.db.cursor()
            cur.execute("""
                SELECT id, memory_id, priority, status, review_date, reason
                FROM review_queue
                WHERE status = 'pending'
                ORDER BY review_date ASC
                LIMIT 50
            """)
            items = [dict(row) for row in cur.fetchall()]

            cur.execute("SELECT COUNT(*) as count FROM review_queue WHERE status = 'pending'")
            pending_count = cur.fetchone()["count"]

            return {
                "pending_items": items,
                "pending_count": pending_count,
            }

        elif method == "POST":
            memory_ids = body.get("memory_ids", [])
            priority = body.get("priority", "normal")
            count = self.db.queue_add(memory_ids, priority)
            return {"added": count}

        raise WebError("ERR-VAL-002", "Invalid request", 400)

    def cross_modal_handler(self, query_params: Dict[str, List[str]]) -> Dict[str, Any]:
        """跨模态搜索"""
        if not self.cross_modal:
            raise WebError("ERR-MOD-007", "Cross-modal fusion not available", 503)

        query = query_params.get("q", [""])[0]
        modalities = query_params.get("modalities", ["all"])[0]
        top_k = int(query_params.get("top_k", ["10"])[0])
        entity_id = query_params.get("entity_id", [None])[0]

        results = self.cross_modal.search(query, modalities, top_k, entity_id=entity_id)
        return {
            "results": [r.to_dict() for r in results],
            "total": len(results),
        }

    def _broadcast_event(self, entity_id: str, event_type: str, data: Dict[str, Any]):
        """广播事件到 WebSocket 客户端"""
        with self._ws_lock:
            if not self._ws_clients:
                return

            event = {
                "type": event_type,
                "entity_id": entity_id,
                "data": data,
                "timestamp": int(time.time()),
            }
            event_json = json.dumps(event, ensure_ascii=False)

            # 注意：简化实现，实际 WebSocket 需要完整的 WS 协议
            logger.debug(f"Broadcast event: {event_type} to {len(self._ws_clients)} clients")

    def start(self):
        """启动 Web 服务器"""
        if self._running:
            logger.warning("Web server already running")
            return

        web_panel = self

        class EvlevenHTTPHandler(BaseHTTPRequestHandler):
            """HTTP 请求处理器"""

            def do_OPTIONS(self):
                self.send_response(200)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Token")
                self.end_headers()

            def do_GET(self):
                self._handle_request("GET")

            def do_POST(self):
                self._handle_request("POST")

            def do_PUT(self):
                self._handle_request("PUT")

            def do_DELETE(self):
                self._handle_request("DELETE")

            def _handle_request(self, method):
                try:
                    # 认证检查
                    if not web_panel._check_auth(self.headers):
                        web_panel._error_response(
                            self, ERR_AUTH_001, "Missing or invalid API token", 401
                        )
                        return

                    parsed = urlparse(self.path)
                    path = parsed.path
                    query_params = parse_qs(parsed.query)
                    body = {}

                    if method in ("POST", "PUT", "DELETE"):
                        body = web_panel._parse_body(self)

                    # 路由
                    if path == "/health":
                        result = web_panel.health_handler()
                        web_panel._json_response(self, result)

                    elif path.startswith("/api/v1/memories"):
                        result = web_panel.memories_handler(method, path, body, query_params)
                        web_panel._json_response(self, result)

                    elif path.startswith("/api/v1/entities"):
                        result = web_panel.entities_handler(method, path, body, query_params)
                        web_panel._json_response(self, result)

                    elif path.startswith("/api/v1/stats"):
                        result = web_panel.stats_handler(query_params)
                        web_panel._json_response(self, result)

                    elif path.startswith("/api/v1/queue"):
                        result = web_panel.queue_handler(method, path, body, query_params)
                        web_panel._json_response(self, result)

                    elif path.startswith("/api/v1/cross-modal/search"):
                        result = web_panel.cross_modal_handler(query_params)
                        web_panel._json_response(self, result)

                    elif path == "/" or path == "/index.html":
                        self._serve_dashboard()

                    else:
                        web_panel._error_response(self, "ERR-NF-001", "Not found", 404)

                except WebError as e:
                    web_panel._error_response(self, e.code, e.message, e.http_status)
                except Exception as e:
                    logger.error(f"Request error: {e}")
                    web_panel._error_response(self, ERR_SYS_001, str(e), 500)

            def _serve_dashboard(self):
                """提供简单的仪表盘 HTML"""
                html = web_panel._get_dashboard_html()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html.encode("utf-8"))))
                self.end_headers()
                self.wfile.write(html.encode("utf-8"))

            def log_message(self, format, *args):
                logger.debug(f"HTTP: {args[0]} {args[1]}")

        self._server = HTTPServer((self.host, self.port), EvlevenHTTPHandler)
        self._running = True

        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

        logger.info(f"Web server started on http://{self.host}:{self.port}")

    def _get_dashboard_html(self) -> str:
        """获取仪表盘 HTML"""
        return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>evleven - Memory Forge Dashboard</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
               background: #0f172a; color: #e2e8f0; padding: 20px; }
        .header { margin-bottom: 30px; }
        .header h1 { font-size: 28px; color: #38bdf8; }
        .header p { color: #94a3b8; margin-top: 5px; }
        .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
                gap: 20px; margin-bottom: 30px; }
        .card { background: #1e293b; border-radius: 12px; padding: 20px;
                border: 1px solid #334155; }
        .card h2 { font-size: 16px; color: #94a3b8; margin-bottom: 10px; }
        .card .value { font-size: 32px; font-weight: bold; color: #38bdf8; }
        .section { background: #1e293b; border-radius: 12px; padding: 20px;
                   border: 1px solid #334155; margin-bottom: 20px; }
        .section h2 { font-size: 18px; margin-bottom: 15px; color: #e2e8f0; }
        .memory-item { padding: 12px; border-bottom: 1px solid #334155; }
        .memory-item:last-child { border-bottom: none; }
        .memory-item .content { color: #e2e8f0; margin-bottom: 5px; }
        .memory-item .meta { font-size: 12px; color: #64748b; }
        .badge { display: inline-block; padding: 2px 8px; border-radius: 4px;
                 font-size: 12px; margin-right: 5px; }
        .badge.hot { background: #fef2f2; color: #dc2626; }
        .badge.warm { background: #fffbeb; color: #d97706; }
        .badge.cold { background: #eff6ff; color: #2563eb; }
    </style>
</head>
<body>
    <div class="header">
        <h1>evleven</h1>
        <p>Self-Learning Multimodal Memory Server</p>
    </div>
    <div class="grid">
        <div class="card">
            <h2>Total Memories</h2>
            <div class="value" id="total-memories">--</div>
        </div>
        <div class="card">
            <h2>Entities</h2>
            <div class="value" id="total-entities">--</div>
        </div>
        <div class="card">
            <h2>Memory Density</h2>
            <div class="value" id="memory-density">--</div>
        </div>
        <div class="card">
            <h2>Pending Review</h2>
            <div class="value" id="pending-review">--</div>
        </div>
    </div>
    <div class="section">
        <h2>Recent Memories</h2>
        <div id="recent-memories">Loading...</div>
    </div>
    <script>
        async function loadStats() {
            try {
                const res = await fetch('/api/v1/stats');
                const data = await res.json();
                const stats = data.stats || {};
                document.getElementById('total-memories').textContent = stats.total_memories || 0;
                document.getElementById('total-entities').textContent = stats.total_entities || 0;
                document.getElementById('memory-density').textContent =
                    ((stats.memory_density || 0) * 100).toFixed(1) + '%';
                document.getElementById('pending-review').textContent = stats.pending_review || 0;
            } catch(e) { console.error(e); }
        }
        async function loadRecentMemories() {
            try {
                const res = await fetch('/api/v1/memories?limit=10');
                const data = await res.json();
                const container = document.getElementById('recent-memories');
                if (data.memories && data.memories.length) {
                    container.innerHTML = data.memories.map(m => `
                        <div class="memory-item">
                            <div class="content">${m.content.substring(0, 100)}${m.content.length > 100 ? '...' : ''}</div>
                            <div class="meta">
                                <span class="badge ${m.state.toLowerCase()}">${m.state}</span>
                                ${m.type} | ${m.entity_id} | ${new Date(m.created_at).toLocaleString()}
                            </div>
                        </div>
                    `).join('');
                } else {
                    container.innerHTML = '<p style="color:#64748b">No memories yet</p>';
                }
            } catch(e) { console.error(e); }
        }
        loadStats();
        loadRecentMemories();
        setInterval(() => { loadStats(); loadRecentMemories(); }, 5000);
    </script>
</body>
</html>"""

    def stop(self):
        """停止 Web 服务器"""
        if self._server:
            self._server.shutdown()
            self._running = False
            logger.info("Web server stopped")

    def get_stats(self) -> Dict[str, Any]:
        """获取 Web 面板统计"""
        return {
            "running": self._running,
            "host": self.host,
            "port": self.port,
            "auth_enabled": bool(self.api_token),
            "ws_clients": len(self._ws_clients),
        }
