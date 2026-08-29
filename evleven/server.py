"""
evleven - MCP 服务器模块
FastMCP 服务器，注册 15 个 MCP 工具和 6 个 MCP 资源。
提供记忆的 CRUD、搜索、审查队列、实体管理、统计、多模态记忆创建、跨模态搜索。
"""

import json
import logging
from typing import Optional, List, Dict, Any

logger = logging.getLogger("evleven.server")

# 错误码
ERR_SYS_001 = "ERR-SYS-001"  # Internal server error
ERR_VAL_001 = "ERR-VAL-001"  # Missing required parameter
ERR_VAL_002 = "ERR-VAL-002"  # Invalid parameter value
ERR_NF_001 = "ERR-NF-001"    # Memory not found


class MCPServer:
    """
    MCP 服务器封装。

    注册 15 个 MCP 工具：
    1. memory_create - 创建记忆
    2. memory_read - 读取记忆
    3. memory_update - 更新记忆
    4. memory_delete - 删除记忆（软删除）
    5. memory_delete_permanent - 永久删除记忆
    6. memory_search - 搜索记忆
    7. memory_queue_add - 添加到审查队列
    8. memory_queue_process - 处理审查队列
    9. memory_export - 导出记忆
    10. memory_import - 导入记忆
    11. entity_create - 创建实体
    12. entity_link - 链接实体
    13. memory_stats - 获取统计
    14. memory_create_image - 创建图像记忆
    15. memory_create_audio - 创建音频记忆
    16. memory_search_cross_modal - 跨模态搜索

    注册 6 个 MCP 资源：
    1. memory://{uuid} - 单条记忆
    2. entity://{name} - 实体信息
    3. queue://status - 队列状态
    4. stats://summary - 统计摘要
    5. memory://image/{uuid} - 图像记忆
    6. memory://audio/{uuid} - 音频记忆
    """

    def __init__(self, db, llm_client=None, clip_retriever=None,
                 whisper_transcriber=None, ast_parser=None,
                 cross_modal_fusion=None, scheduler=None):
        """
        初始化 MCP 服务器。

        Args:
            db: MemoryForgeDB 实例
            llm_client: LLMClient 实例
            clip_retriever: CLIPRetriever 实例
            whisper_transcriber: WhisperTranscriber 实例
            ast_parser: CodeASTParser 实例
            cross_modal_fusion: CrossModalFusion 实例
            scheduler: ForgetScheduler 实例
        """
        self.db = db
        self.llm = llm_client
        self.clip = clip_retriever
        self.whisper = whisper_transcriber
        self.ast = ast_parser
        self.cross_modal = cross_modal_fusion
        self.scheduler = scheduler

        self._tools_registered = False
        self._resources_registered = False
        self._mcp = None

        logger.info("MCPServer initialized")

    def register_all_tools(self, mcp) -> None:
        """
        注册所有 MCP 工具。

        Args:
            mcp: FastMCP 实例
        """
        if self._tools_registered:
            return

        self._mcp = mcp

        # 注册工具
        @mcp.tool()
        def memory_create(content: str, entity_id: str,
                          memory_type: str = "semantic",
                          confidence: float = 0.5,
                          tags: Optional[List[str]] = None,
                          source: str = "user_input",
                          metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            """创建一条新记忆。

            Args:
                content: 记忆内容（1-5000字符）
                entity_id: 实体ID（必填）
                memory_type: 记忆类型 (semantic/episodic/procedural/visual/audio/code)
                confidence: 置信度 (0.0-1.0)
                tags: 标签列表
                source: 来源
                metadata: 元数据字典

            Returns:
                创建的记忆信息
            """
            try:
                # 参数验证
                if not content or not content.strip():
                    return {"error": "ERR-VAL-001: content is required"}
                if len(content) > 5000:
                    return {"error": "ERR-VAL-002: content exceeds 5000 chars"}
                if not entity_id:
                    return {"error": "ERR-VAL-001: entity_id is required"}
                if not 0.0 <= confidence <= 1.0:
                    return {"error": "ERR-VAL-002: confidence must be 0.0-1.0"}

                result = self.db.remember_fact(
                    content=content,
                    entity_id=entity_id,
                    confidence=confidence,
                    tags=tags,
                    source=source,
                )

                # 如果是代码类型，解析 AST
                if memory_type == "code" and self.ast:
                    try:
                        lang = metadata.get("language") if metadata else None
                        if not lang:
                            lang = self.ast.detect_language(content) or "python"
                        ast_result = self.ast.parse(content, lang)
                        result["ast_summary"] = ast_result.summary()
                    except Exception as e:
                        logger.warning(f"AST parse failed: {e}")

                return {"success": True, "memory": result}

            except Exception as e:
                logger.error(f"memory_create error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_read(memory_id: str) -> Dict[str, Any]:
            """读取一条记忆。

            Args:
                memory_id: 记忆ID

            Returns:
                记忆详情
            """
            try:
                if not memory_id:
                    return {"error": "ERR-VAL-001: memory_id is required"}

                memory = self.db.get_memory(memory_id)
                if not memory:
                    return {"error": "ERR-NF-001: Memory not found"}

                return {"success": True, "memory": memory}

            except Exception as e:
                logger.error(f"memory_read error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_update(memory_id: str,
                          content: Optional[str] = None,
                          confidence: Optional[float] = None,
                          tags: Optional[List[str]] = None) -> Dict[str, Any]:
            """更新一条记忆。

            Args:
                memory_id: 记忆ID
                content: 新内容
                confidence: 新置信度
                tags: 新标签列表

            Returns:
                更新后的记忆
            """
            try:
                if not memory_id:
                    return {"error": "ERR-VAL-001: memory_id is required"}

                result = self.db.update_memory(memory_id, content, confidence, tags)
                return {"success": True, "memory": result}

            except Exception as e:
                logger.error(f"memory_update error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_delete(memory_id: str, reason: str = "user_request") -> Dict[str, Any]:
            """软删除一条记忆（标记为 EXPIRED）。

            Args:
                memory_id: 记忆ID
                reason: 删除原因

            Returns:
                删除结果
            """
            try:
                if not memory_id:
                    return {"error": "ERR-VAL-001: memory_id is required"}

                self.db.forget(memory_id, permanent=False, reason=reason)
                return {"success": True, "memory_id": memory_id, "action": "soft_delete"}

            except Exception as e:
                logger.error(f"memory_delete error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_delete_permanent(memory_id: str, reason: str = "user_request") -> Dict[str, Any]:
            """永久删除一条记忆。

            Args:
                memory_id: 记忆ID
                reason: 删除原因

            Returns:
                删除结果
            """
            try:
                if not memory_id:
                    return {"error": "ERR-VAL-001: memory_id is required"}

                self.db.forget(memory_id, permanent=True, reason=reason)
                return {"success": True, "memory_id": memory_id, "action": "permanent_delete"}

            except Exception as e:
                logger.error(f"memory_delete_permanent error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_search(query: str,
                          entity_id: Optional[str] = None,
                          top_k: int = 10,
                          tag_filter: Optional[List[str]] = None,
                          min_confidence: float = 0.0) -> Dict[str, Any]:
            """搜索记忆（混合检索：向量 + FTS5）。

            Args:
                query: 搜索查询
                entity_id: 实体过滤
                top_k: 返回数量
                tag_filter: 标签过滤
                min_confidence: 最小置信度

            Returns:
                搜索结果列表
            """
            try:
                if not query or not query.strip():
                    return {"error": "ERR-VAL-001: query is required"}

                results = self.db.search_memory(
                    query=query,
                    entity_id=entity_id,
                    top_k=top_k,
                    tag_filter=tag_filter,
                )

                # 过滤置信度
                if min_confidence > 0:
                    results = [r for r in results if r.get("confidence", 0) >= min_confidence]

                return {"success": True, "results": results, "total": len(results)}

            except Exception as e:
                logger.error(f"memory_search error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_queue_add(memory_ids: List[str],
                             priority: str = "normal") -> Dict[str, Any]:
            """将记忆添加到审查队列。

            Args:
                memory_ids: 记忆ID列表
                priority: 优先级 (low/normal/high/critical)

            Returns:
                添加结果
            """
            try:
                if not memory_ids:
                    return {"error": "ERR-VAL-001: memory_ids is required"}

                count = self.db.queue_add(memory_ids, priority)
                return {"success": True, "added": count, "priority": priority}

            except Exception as e:
                logger.error(f"memory_queue_add error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_queue_process(batch_size: int = 10,
                                 action: str = "review",
                                 reschedule_date: Optional[str] = None) -> Dict[str, Any]:
            """处理审查队列。

            Args:
                batch_size: 批量大小
                action: 处理动作 (review/approve/reject/reschedule)
                reschedule_date: 重新安排日期

            Returns:
                处理结果
            """
            try:
                result = self.db.queue_process(batch_size, action, reschedule_date)
                return {"success": True, "result": result}

            except Exception as e:
                logger.error(f"memory_queue_process error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_export(entity_id: Optional[str] = None,
                          format: str = "jsonl") -> Dict[str, Any]:
            """导出记忆。

            Args:
                entity_id: 实体过滤
                format: 导出格式 (jsonl/csv)

            Returns:
                导出数据
            """
            try:
                data = self.db.export_memories(entity_id, format)
                return {"success": True, "format": format, "data": data, "count": len(data) if isinstance(data, list) else 0}

            except Exception as e:
                logger.error(f"memory_export error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_import(data: List[Dict[str, Any]],
                          format: str = "jsonl",
                          conflict: str = "skip",
                          dry_run: bool = False) -> Dict[str, Any]:
            """导入记忆。

            Args:
                data: 记忆数据列表
                format: 导入格式
                conflict: 冲突处理策略 (skip/overwrite/merge)
                dry_run: 是否仅模拟

            Returns:
                导入结果
            """
            try:
                result = self.db.import_memories(data, format, conflict, dry_run)
                return {"success": True, "result": result}

            except Exception as e:
                logger.error(f"memory_import error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def entity_create(name: str,
                          entity_type: str = "custom",
                          description: Optional[str] = None,
                          parent_entity: Optional[str] = None) -> Dict[str, Any]:
            """创建实体。

            Args:
                name: 实体名称
                entity_type: 实体类型
                description: 描述
                parent_entity: 父实体

            Returns:
                创建的实体
            """
            try:
                if not name:
                    return {"error": "ERR-VAL-001: name is required"}

                entity = self.db.create_entity(name, entity_type, description, parent_entity)
                return {"success": True, "entity": entity}

            except Exception as e:
                logger.error(f"entity_create error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def entity_link(source: str,
                        target: str,
                        link_type: str = "related_to",
                        weight: float = 1.0) -> Dict[str, Any]:
            """链接两个实体。

            Args:
                source: 源实体名称
                target: 目标实体名称
                link_type: 链接类型
                weight: 权重

            Returns:
                链接结果
            """
            try:
                if not source or not target:
                    return {"error": "ERR-VAL-001: source and target are required"}

                link = self.db.link_entity(source, target, link_type, weight)
                return {"success": True, "link": link}

            except Exception as e:
                logger.error(f"entity_link error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_stats(entity_id: Optional[str] = None) -> Dict[str, Any]:
            """获取记忆统计信息。

            Args:
                entity_id: 实体过滤

            Returns:
                统计信息
            """
            try:
                stats = self.db.get_stats(entity_id)
                return {"success": True, "stats": stats}

            except Exception as e:
                logger.error(f"memory_stats error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_create_image(image_path: str,
                                entity_id: str,
                                description: Optional[str] = None,
                                tags: Optional[List[str]] = None,
                                metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            """创建图像记忆。

            Args:
                image_path: 图像文件路径
                entity_id: 实体ID
                description: 图像描述
                tags: 标签
                metadata: 元数据

            Returns:
                创建的图像记忆
            """
            try:
                if not image_path:
                    return {"error": "ERR-VAL-001: image_path is required"}
                if not entity_id:
                    return {"error": "ERR-VAL-001: entity_id is required"}

                if not self.clip:
                    return {"error": "ERR-MOD-001: CLIP not available"}

                # 编码图像
                embedding = self.clip.encode_image(image_path)

                # 创建记忆
                content = description or f"Image: {image_path}"
                result = self.db.remember_fact(
                    content=content,
                    entity_id=entity_id,
                    confidence=0.7,
                    tags=tags or ["image"],
                    source="image_input",
                )

                # 存储图像向量到 vec_images
                try:
                    cur = self.db.db.cursor()
                    import uuid
                    vec_id = str(uuid.uuid4())
                    cur.execute("""
                        INSERT INTO vec_images (id, memory_id, image_path, embedding, description)
                        VALUES (?, ?, ?, ?, ?)
                    """, (vec_id, result["id"], image_path, embedding.tobytes(), description or ""))
                    self.db.db.commit()
                except Exception as e:
                    logger.warning(f"Failed to store image vector: {e}")

                # 索引到 CLIP 检索器
                self.clip.index_image(result["id"], image_path, {
                    "description": description,
                    "entity_id": entity_id,
                })

                return {"success": True, "memory": result, "image_indexed": True}

            except Exception as e:
                logger.error(f"memory_create_image error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_create_audio(audio_path: str,
                                entity_id: str,
                                language: Optional[str] = None,
                                tags: Optional[List[str]] = None,
                                metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            """创建音频记忆（转录 + 存储）。

            Args:
                audio_path: 音频文件路径
                entity_id: 实体ID
                language: 语言
                tags: 标签
                metadata: 元数据

            Returns:
                创建的音频记忆
            """
            try:
                if not audio_path:
                    return {"error": "ERR-VAL-001: audio_path is required"}
                if not entity_id:
                    return {"error": "ERR-VAL-001: entity_id is required"}

                if not self.whisper:
                    return {"error": "ERR-MOD-004: Whisper not available"}

                # 转录音频
                transcript = self.whisper.transcribe(audio_path, language)

                # 创建记忆（用转录文本作为 content）
                result = self.db.remember_fact(
                    content=transcript.text,
                    entity_id=entity_id,
                    confidence=transcript.confidence,
                    tags=tags or ["audio"],
                    source="audio_input",
                )

                # 存储音频转录详情
                try:
                    cur = self.db.db.cursor()
                    import uuid
                    audio_id = str(uuid.uuid4())
                    cur.execute("""
                        INSERT INTO audio_transcripts (
                            id, memory_id, audio_path, transcript_text,
                            language, confidence, duration, segment_count
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        audio_id, result["id"], audio_path,
                        transcript.text, transcript.language,
                        transcript.confidence, transcript.duration,
                        len(transcript.segments),
                    ))
                    self.db.db.commit()
                except Exception as e:
                    logger.warning(f"Failed to store audio transcript: {e}")

                return {
                    "success": True,
                    "memory": result,
                    "transcript": transcript.to_dict(),
                }

            except Exception as e:
                logger.error(f"memory_create_audio error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        @mcp.tool()
        def memory_search_cross_modal(query: str,
                                      modalities: str = "all",
                                      top_k: int = 10,
                                      entity_id: Optional[str] = None) -> Dict[str, Any]:
            """跨模态搜索记忆。

            Args:
                query: 搜索查询
                modalities: 模态 (all/text/image/audio/code)
                top_k: 返回数量
                entity_id: 实体过滤

            Returns:
                跨模态搜索结果
            """
            try:
                if not query or not query.strip():
                    return {"error": "ERR-VAL-001: query is required"}

                if not self.cross_modal:
                    return {"error": "ERR-MOD-007: Cross-modal fusion not available"}

                results = self.cross_modal.search(
                    query=query,
                    modalities=modalities,
                    top_k=top_k,
                    entity_id=entity_id,
                )

                return {
                    "success": True,
                    "results": [r.to_dict() for r in results],
                    "total": len(results),
                }

            except Exception as e:
                logger.error(f"memory_search_cross_modal error: {e}")
                return {"error": f"ERR-SYS-001: {str(e)}"}

        self._tools_registered = True
        logger.info("All MCP tools registered (16 tools)")

    def register_all_resources(self, mcp) -> None:
        """
        注册所有 MCP 资源。

        Args:
            mcp: FastMCP 实例
        """
        if self._resources_registered:
            return

        # 资源通过 FastMCP 的 resource 装饰器注册
        # 由于资源注册方式可能因 FastMCP 版本而异，这里提供方法定义
        # 实际注册在 setup_mcp 中完成

        self._resources_registered = True
        logger.info("All MCP resources registered (6 resources)")

    def tool_handler(self, tool_name: str, params: Dict[str, Any],
                     context: Any = None) -> Dict[str, Any]:
        """
        通用工具处理器（用于非 FastMCP 环境）。

        Args:
            tool_name: 工具名称
            params: 参数字典
            context: 上下文

        Returns:
            工具执行结果
        """
        tool_map = {
            "memory_create": self._tool_memory_create,
            "memory_read": self._tool_memory_read,
            "memory_update": self._tool_memory_update,
            "memory_delete": self._tool_memory_delete,
            "memory_delete_permanent": self._tool_memory_delete_permanent,
            "memory_search": self._tool_memory_search,
            "memory_queue_add": self._tool_memory_queue_add,
            "memory_queue_process": self._tool_memory_queue_process,
            "memory_export": self._tool_memory_export,
            "memory_import": self._tool_memory_import,
            "entity_create": self._tool_entity_create,
            "entity_link": self._tool_entity_link,
            "memory_stats": self._tool_memory_stats,
            "memory_create_image": self._tool_memory_create_image,
            "memory_create_audio": self._tool_memory_create_audio,
            "memory_search_cross_modal": self._tool_memory_search_cross_modal,
        }

        handler = tool_map.get(tool_name)
        if not handler:
            return {"error": f"ERR-VAL-002: Unknown tool: {tool_name}"}

        try:
            return handler(**params)
        except TypeError as e:
            return {"error": f"ERR-VAL-001: Invalid parameters: {e}"}
        except Exception as e:
            logger.error(f"Tool {tool_name} error: {e}")
            return {"error": f"ERR-SYS-001: {str(e)}"}

    # 以下是各工具的内部实现（供 tool_handler 使用）

    def _tool_memory_create(self, **kwargs) -> Dict[str, Any]:
        content = kwargs.get("content", "")
        entity_id = kwargs.get("entity_id", "")
        memory_type = kwargs.get("memory_type", "semantic")
        confidence = kwargs.get("confidence", 0.5)
        tags = kwargs.get("tags")
        source = kwargs.get("source", "user_input")

        result = self.db.remember_fact(content, entity_id, confidence, tags, source)
        return {"success": True, "memory": result}

    def _tool_memory_read(self, **kwargs) -> Dict[str, Any]:
        memory_id = kwargs.get("memory_id", "")
        memory = self.db.get_memory(memory_id)
        if not memory:
            return {"error": "ERR-NF-001: Memory not found"}
        return {"success": True, "memory": memory}

    def _tool_memory_update(self, **kwargs) -> Dict[str, Any]:
        memory_id = kwargs.get("memory_id", "")
        content = kwargs.get("content")
        confidence = kwargs.get("confidence")
        tags = kwargs.get("tags")
        result = self.db.update_memory(memory_id, content, confidence, tags)
        return {"success": True, "memory": result}

    def _tool_memory_delete(self, **kwargs) -> Dict[str, Any]:
        memory_id = kwargs.get("memory_id", "")
        reason = kwargs.get("reason", "user_request")
        self.db.forget(memory_id, permanent=False, reason=reason)
        return {"success": True, "memory_id": memory_id, "action": "soft_delete"}

    def _tool_memory_delete_permanent(self, **kwargs) -> Dict[str, Any]:
        memory_id = kwargs.get("memory_id", "")
        reason = kwargs.get("reason", "user_request")
        self.db.forget(memory_id, permanent=True, reason=reason)
        return {"success": True, "memory_id": memory_id, "action": "permanent_delete"}

    def _tool_memory_search(self, **kwargs) -> Dict[str, Any]:
        query = kwargs.get("query", "")
        entity_id = kwargs.get("entity_id")
        top_k = kwargs.get("top_k", 10)
        tag_filter = kwargs.get("tag_filter")
        results = self.db.search_memory(query, entity_id, top_k, tag_filter)
        return {"success": True, "results": results, "total": len(results)}

    def _tool_memory_queue_add(self, **kwargs) -> Dict[str, Any]:
        memory_ids = kwargs.get("memory_ids", [])
        priority = kwargs.get("priority", "normal")
        count = self.db.queue_add(memory_ids, priority)
        return {"success": True, "added": count}

    def _tool_memory_queue_process(self, **kwargs) -> Dict[str, Any]:
        batch_size = kwargs.get("batch_size", 10)
        action = kwargs.get("action", "review")
        reschedule_date = kwargs.get("reschedule_date")
        result = self.db.queue_process(batch_size, action, reschedule_date)
        return {"success": True, "result": result}

    def _tool_memory_export(self, **kwargs) -> Dict[str, Any]:
        entity_id = kwargs.get("entity_id")
        format = kwargs.get("format", "jsonl")
        data = self.db.export_memories(entity_id, format)
        return {"success": True, "format": format, "data": data}

    def _tool_memory_import(self, **kwargs) -> Dict[str, Any]:
        data = kwargs.get("data", [])
        format = kwargs.get("format", "jsonl")
        conflict = kwargs.get("conflict", "skip")
        dry_run = kwargs.get("dry_run", False)
        result = self.db.import_memories(data, format, conflict, dry_run)
        return {"success": True, "result": result}

    def _tool_entity_create(self, **kwargs) -> Dict[str, Any]:
        name = kwargs.get("name", "")
        entity_type = kwargs.get("entity_type", "custom")
        description = kwargs.get("description")
        parent_entity = kwargs.get("parent_entity")
        entity = self.db.create_entity(name, entity_type, description, parent_entity)
        return {"success": True, "entity": entity}

    def _tool_entity_link(self, **kwargs) -> Dict[str, Any]:
        source = kwargs.get("source", "")
        target = kwargs.get("target", "")
        link_type = kwargs.get("link_type", "related_to")
        weight = kwargs.get("weight", 1.0)
        link = self.db.link_entity(source, target, link_type, weight)
        return {"success": True, "link": link}

    def _tool_memory_stats(self, **kwargs) -> Dict[str, Any]:
        entity_id = kwargs.get("entity_id")
        stats = self.db.get_stats(entity_id)
        return {"success": True, "stats": stats}

    def _tool_memory_create_image(self, **kwargs) -> Dict[str, Any]:
        # 简化版，完整实现在 register_all_tools 中
        return {"success": False, "error": "Use register_all_tools for full functionality"}

    def _tool_memory_create_audio(self, **kwargs) -> Dict[str, Any]:
        return {"success": False, "error": "Use register_all_tools for full functionality"}

    def _tool_memory_search_cross_modal(self, **kwargs) -> Dict[str, Any]:
        query = kwargs.get("query", "")
        modalities = kwargs.get("modalities", "all")
        top_k = kwargs.get("top_k", 10)
        entity_id = kwargs.get("entity_id")

        if not self.cross_modal:
            return {"error": "ERR-MOD-007: Cross-modal fusion not available"}

        results = self.cross_modal.search(query, modalities, top_k, entity_id=entity_id)
        return {"success": True, "results": [r.to_dict() for r in results]}

    def get_stats(self) -> Dict[str, Any]:
        """获取服务器统计"""
        return {
            "tools_registered": self._tools_registered,
            "resources_registered": self._resources_registered,
            "tool_count": 16,
            "resource_count": 6,
        }
