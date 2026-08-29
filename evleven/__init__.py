"""
evleven - Self-Learning Multimodal Memory Server
=================================================

evleven 是一个开源的、MCP 原生协议的自学习多模态记忆服务器。
它在 MemoryForge MCP 的 L3-L5 认知学习管道基础上，
新增图像、音频、代码三种记忆模态，支持跨模态检索。

是当前唯一同时具备完整学习能力和多模态支持的 MCP 记忆方案。

版本: v1.0
日期: 2026-07-31
许可证: Apache 2.0
"""

__version__ = "1.0.0"
__author__ = "evleven"
__license__ = "Apache 2.0"

# 核心模块
from .config import Config, load_config
from .db import MemoryForgeDB, MemoryForgeError
from .llm import LLMClient, LLMError
from .scheduler import ForgetScheduler, SchedulerError
from .server import MCPServer

# 多模态模块
from .clip_retriever import CLIPRetriever, CLIPError
from .whisper_transcriber import WhisperTranscriber, WhisperError
from .code_ast import CodeASTParser, ASTError
from .cross_modal import CrossModalFusion, CrossModalError

# Web 模块
from .web import WebPanel, WebError

__all__ = [
    # 核心
    "Config",
    "load_config",
    "MemoryForgeDB",
    "MemoryForgeError",
    "LLMClient",
    "LLMError",
    "ForgetScheduler",
    "SchedulerError",
    "MCPServer",
    # 多模态
    "CLIPRetriever",
    "CLIPError",
    "WhisperTranscriber",
    "WhisperError",
    "CodeASTParser",
    "ASTError",
    "CrossModalFusion",
    "CrossModalError",
    # Web
    "WebPanel",
    "WebError",
    # 版本
    "__version__",
]
