"""
evleven - 命令行入口
启动 MCP 服务器或 Web 面板。
"""

import sys
import argparse
import logging


def setup_logging(level: str = "INFO"):
    """配置日志"""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main():
    """主入口"""
    parser = argparse.ArgumentParser(
        prog="evleven",
        description="evleven - Self-Learning Multimodal Memory Server",
    )
    parser.add_argument(
        "--mode",
        choices=["mcp", "web", "both"],
        default="mcp",
        help="运行模式: mcp (默认), web, both",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="配置文件路径 (JSON)",
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="数据库文件路径",
    )
    parser.add_argument(
        "--web-port",
        type=int,
        default=None,
        help="Web 面板端口",
    )
    parser.add_argument(
        "--web-host",
        type=str,
        default=None,
        help="Web 面板监听地址",
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default="INFO",
        help="日志级别: DEBUG, INFO, WARNING, ERROR",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="显示版本信息",
    )

    args = parser.parse_args()

    # 显示版本
    if args.version:
        from . import __version__
        print(f"evleven v{__version__}")
        return

    # 设置日志
    setup_logging(args.log_level)
    logger = logging.getLogger("evleven")

    # 加载配置
    from .config import load_config
    config = load_config(args.config)

    # 覆盖配置
    if args.db_path:
        config.db_path = args.db_path
    if args.web_port:
        config.web_port = args.web_port
    if args.web_host:
        config.web_host = args.web_host

    logger.info(f"evleven starting in {args.mode} mode")
    logger.info(f"Database: {config.db_path}")

    # 初始化数据库
    from .db import MemoryForgeDB
    db = MemoryForgeDB(config.db_path, config.embedding_dim)
    logger.info("Database initialized")

    # 初始化 LLM 客户端
    from .llm import LLMClient
    llm = LLMClient(
        deepseek_api_key=config.deepseek_api_key,
        dashscope_api_key=config.dashscope_api_key,
        http_proxy=config.http_proxy,
        https_proxy=config.https_proxy,
    )
    logger.info(f"LLM client: {llm.state}")

    # 初始化多模态模块
    clip = None
    whisper = None
    ast_parser = None
    cross_modal = None

    # CLIP 图像检索（延迟加载）
    try:
        from .clip_retriever import CLIPRetriever
        clip = CLIPRetriever(model_name=config.clip_model_name)
        logger.info("CLIP retriever initialized (lazy load)")
    except Exception as e:
        logger.warning(f"CLIP retriever init failed: {e}")

    # Whisper 音频转录（延迟加载）
    try:
        from .whisper_transcriber import WhisperTranscriber
        whisper = WhisperTranscriber(model_size=config.whisper_model_size)
        logger.info("Whisper transcriber initialized (lazy load)")
    except Exception as e:
        logger.warning(f"Whisper transcriber init failed: {e}")

    # 代码 AST 解析
    try:
        from .code_ast import CodeASTParser
        ast_parser = CodeASTParser()
        logger.info(f"Code AST parser initialized ({ast_parser.state})")
    except Exception as e:
        logger.warning(f"Code AST parser init failed: {e}")

    # 跨模态融合
    try:
        from .cross_modal import CrossModalFusion
        cross_modal = CrossModalFusion(
            db=db,
            clip_retriever=clip,
            whisper_transcriber=whisper,
            ast_parser=ast_parser,
        )
        logger.info(f"Cross-modal fusion initialized ({cross_modal.state})")
    except Exception as e:
        logger.warning(f"Cross-modal fusion init failed: {e}")

    # 初始化调度器
    from .scheduler import ForgetScheduler
    scheduler = ForgetScheduler(
        db=db,
        llm_client=llm,
        l3_threshold=config.l3_threshold,
        l4_threshold=config.l4_threshold,
        l5_threshold=config.l5_threshold,
    )
    logger.info("Forget scheduler initialized")

    # 初始化 MCP 服务器
    from .server import MCPServer
    mcp_server = MCPServer(
        db=db,
        llm_client=llm,
        clip_retriever=clip,
        whisper_transcriber=whisper,
        ast_parser=ast_parser,
        cross_modal_fusion=cross_modal,
        scheduler=scheduler,
    )
    logger.info("MCP server initialized")

    # Web 面板
    web_panel = None
    if args.mode in ("web", "both") and config.web_enabled:
        from .web import WebPanel
        web_panel = WebPanel(
            db=db,
            mcp_server=mcp_server,
            cross_modal=cross_modal,
            host=config.web_host,
            port=config.web_port,
            api_token=config.api_token,
        )
        web_panel.start()
        logger.info(f"Web panel started on http://{config.web_host}:{config.web_port}")

    # MCP 服务器
    if args.mode in ("mcp", "both"):
        try:
            from mcp.server.fastmcp import FastMCP

            mcp = FastMCP("evleven")
            mcp_server.register_all_tools(mcp)
            mcp_server.register_all_resources(mcp)

            logger.info("Starting MCP server (stdio transport)...")
            mcp.run()
        except ImportError:
            logger.warning("FastMCP not installed, MCP server unavailable")
            logger.warning("Install with: pip install fastmcp")

            # 如果只有 MCP 模式且 FastMCP 不可用，启动 Web 面板
            if args.mode == "mcp" and web_panel is None:
                logger.info("Falling back to web mode...")
                from .web import WebPanel
                web_panel = WebPanel(
                    db=db,
                    mcp_server=mcp_server,
                    cross_modal=cross_modal,
                    host=config.web_host,
                    port=config.web_port,
                    api_token=config.api_token,
                )
                web_panel.start()
                logger.info(f"Web panel started on http://{config.web_host}:{config.web_port}")

                # 保持运行
                try:
                    import time
                    while True:
                        time.sleep(1)
                except KeyboardInterrupt:
                    logger.info("Shutting down...")
                    web_panel.stop()

    # Web 模式下保持运行
    if args.mode == "web" and web_panel:
        try:
            import time
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Shutting down...")
            web_panel.stop()

    # 清理
    db.close()
    logger.info("evleven stopped")


if __name__ == "__main__":
    main()
