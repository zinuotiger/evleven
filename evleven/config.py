"""
evleven - 配置模块
环境变量读取和验证，生成 Config dataclass。
"""

import os
import json
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger("evleven.config")


@dataclass
class Config:
    """evleven 配置对象"""

    # LLM API
    deepseek_api_key: str = ""
    dashscope_api_key: str = ""

    # 数据库
    db_path: str = "./memory_forge.db"
    embedding_dim: int = 384

    # Web 面板
    web_enabled: bool = False
    web_port: int = 8765
    web_host: str = "127.0.0.1"
    api_token: str = ""

    # 学习管道阈值
    l3_threshold: int = 5
    l4_threshold: int = 20
    l5_threshold: int = 50
    scan_trigger_count: int = 100

    # 模型配置
    clip_model_name: str = "openai/clip-vit-base-patch32"
    whisper_model_size: str = "tiny"

    # 日志
    log_level: str = "INFO"
    log_file: Optional[str] = None

    # 代理
    http_proxy: Optional[str] = None
    https_proxy: Optional[str] = None

    # 配置文件路径（可选）
    config_path: Optional[str] = None


def _str_to_bool(val: str) -> bool:
    """字符串转布尔值"""
    return val.lower() in ("true", "1", "yes", "on")


def _validate_config(cfg: Config) -> list[str]:
    """验证配置，返回错误列表"""
    errors = []

    # 必填项检查
    if not cfg.deepseek_api_key or not cfg.deepseek_api_key.strip():
        errors.append("DEEPSEEK_API_KEY is required")
    if not cfg.dashscope_api_key or not cfg.dashscope_api_key.strip():
        errors.append("DASHSCOPE_API_KEY is required")

    # 范围校验
    if cfg.embedding_dim not in (384, 768):
        errors.append(f"EMBEDDING_DIM must be 384 or 768, got {cfg.embedding_dim}")

    if cfg.web_port < 1024 or cfg.web_port > 65535:
        errors.append(f"MEMORY_FORGE_WEB_PORT must be 1024-65535, got {cfg.web_port}")

    if cfg.l3_threshold < 3 or cfg.l3_threshold > 20:
        errors.append(f"L3_THRESHOLD must be 3-20, got {cfg.l3_threshold}")

    if cfg.l4_threshold < 10 or cfg.l4_threshold > 100:
        errors.append(f"L4_THRESHOLD must be 10-100, got {cfg.l4_threshold}")

    if cfg.l5_threshold < 10 or cfg.l5_threshold > 200:
        errors.append(f"L5_THRESHOLD must be 10-200, got {cfg.l5_threshold}")

    if cfg.scan_trigger_count < 50 or cfg.scan_trigger_count > 500:
        errors.append(f"SCAN_TRIGGER_COUNT must be 50-500, got {cfg.scan_trigger_count}")

    if cfg.log_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
        errors.append(f"LOG_LEVEL must be DEBUG/INFO/WARNING/ERROR/CRITICAL, got {cfg.log_level}")

    return errors


def load_config() -> Config:
    """
    读取所有环境变量 → 类型转换 → 范围校验 → 返回 Config 对象。
    优先级: 环境变量 > config.json > 默认值
    必填: DEEPSEEK_API_KEY, DASHSCOPE_API_KEY
    """
    cfg = Config()

    # 1. 尝试读取 config.json
    config_path = os.environ.get("MEMORY_FORGE_CONFIG_PATH")
    if config_path and os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                json_cfg = json.load(f)

            # 从 JSON 加载
            db = json_cfg.get("database", {})
            cfg.db_path = db.get("path", cfg.db_path)
            cfg.embedding_dim = db.get("embedding_dim", cfg.embedding_dim)

            models = json_cfg.get("models", {})
            cfg.clip_model_name = models.get("clip_model", cfg.clip_model_name)
            cfg.whisper_model_size = models.get("whisper_size", cfg.whisper_model_size)

            learning = json_cfg.get("learning", {})
            cfg.l3_threshold = learning.get("l3_threshold", cfg.l3_threshold)
            cfg.l4_threshold = learning.get("l4_threshold", cfg.l4_threshold)
            cfg.l5_threshold = learning.get("l5_threshold", cfg.l5_threshold)
            cfg.scan_trigger_count = learning.get("scan_trigger_count", cfg.scan_trigger_count)

            web = json_cfg.get("web", {})
            cfg.web_enabled = web.get("enabled", cfg.web_enabled)
            cfg.web_port = web.get("port", cfg.web_port)
            cfg.web_host = web.get("host", cfg.web_host)
            cfg.api_token = web.get("api_token", cfg.api_token)

            logging_cfg = json_cfg.get("logging", {})
            cfg.log_level = logging_cfg.get("level", cfg.log_level)
            cfg.log_file = logging_cfg.get("file", cfg.log_file)

            cfg.config_path = config_path
            logger.debug(f"Loaded config from {config_path}")
        except (json.JSONDecodeError, IOError) as e:
            logger.warning(f"Failed to load config.json: {e}, using defaults + env vars")

    # 2. 环境变量覆盖
    if val := os.environ.get("DEEPSEEK_API_KEY"):
        cfg.deepseek_api_key = val.strip()

    if val := os.environ.get("DASHSCOPE_API_KEY"):
        cfg.dashscope_api_key = val.strip()

    if val := os.environ.get("MEMORY_FORGE_DB_PATH"):
        cfg.db_path = val.strip()

    if val := os.environ.get("EMBEDDING_DIM"):
        try:
            cfg.embedding_dim = int(val)
        except ValueError:
            pass

    if val := os.environ.get("MEMORY_FORGE_WEB_ENABLED"):
        cfg.web_enabled = _str_to_bool(val)

    if val := os.environ.get("MEMORY_FORGE_WEB_PORT"):
        try:
            cfg.web_port = int(val)
        except ValueError:
            pass

    if val := os.environ.get("MEMORY_FORGE_WEB_HOST"):
        cfg.web_host = val.strip()

    if val := os.environ.get("EVLEVEN_API_TOKEN"):
        cfg.api_token = val.strip()

    if val := os.environ.get("L3_THRESHOLD"):
        try:
            cfg.l3_threshold = int(val)
        except ValueError:
            pass

    if val := os.environ.get("L4_THRESHOLD"):
        try:
            cfg.l4_threshold = int(val)
        except ValueError:
            pass

    if val := os.environ.get("L5_THRESHOLD"):
        try:
            cfg.l5_threshold = int(val)
        except ValueError:
            pass

    if val := os.environ.get("SCAN_TRIGGER_COUNT"):
        try:
            cfg.scan_trigger_count = int(val)
        except ValueError:
            pass

    if val := os.environ.get("CLIP_MODEL_NAME"):
        cfg.clip_model_name = val.strip()

    if val := os.environ.get("WHISPER_MODEL_SIZE"):
        cfg.whisper_model_size = val.strip()

    if val := os.environ.get("LOG_LEVEL"):
        cfg.log_level = val.strip().upper()

    if val := os.environ.get("LOG_FILE"):
        cfg.log_file = val.strip()

    if val := os.environ.get("HTTP_PROXY"):
        cfg.http_proxy = val.strip()

    if val := os.environ.get("HTTPS_PROXY"):
        cfg.https_proxy = val.strip()

    # 3. 自动生成 API Token（如果未设置且 Web 启用）
    if cfg.web_enabled and not cfg.api_token:
        import secrets
        cfg.api_token = secrets.token_hex(16)
        logger.info(f"Auto-generated API token: {cfg.api_token[:8]}...")

    # 4. 验证配置
    errors = _validate_config(cfg)
    if errors:
        for err in errors:
            logger.error(f"Config validation error: {err}")
        raise ValueError(f"Configuration validation failed: {'; '.join(errors)}")

    logger.info("Configuration loaded successfully")
    return cfg
