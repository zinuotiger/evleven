"""
evleven - LLM 客户端模块
Provider 抽象的 LLM 客户端。DeepSeek 主力 + DashScope 备选。
自动 fallback 链。Token 成本跟踪。
"""

import time
import json
import logging
import threading
from typing import Optional, List, Dict, Any, Tuple

logger = logging.getLogger("evleven.llm")

# 错误码
ERR_LLM_001 = "ERR-LLM-001"  # All providers unavailable
ERR_LLM_002 = "ERR-LLM-002"  # Invalid API key
ERR_LLM_003 = "ERR-LLM-003"  # Rate limit exceeded
ERR_LLM_004 = "ERR-LLM-004"  # Context length exceeded
ERR_LLM_005 = "ERR-LLM-005"  # Request timeout

# 模型定价（元/百万 token）
PRICING = {
    "deepseek-chat": {"input": 1.0, "output": 2.0},
    "deepseek-coder": {"input": 1.0, "output": 2.0},
    "qwen-max": {"input": 1.2, "output": 1.2},
    "qwen-plus": {"input": 0.8, "output": 0.8},
    "qwen-turbo": {"input": 0.3, "output": 0.6},
}


class LLMError(Exception):
    """LLM 异常"""
    def __init__(self, code: str, message: str, http_status: int = 500):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"{code}: {message}")


class TokenCostTracker:
    """Token 成本跟踪器"""

    def __init__(self):
        self._lock = threading.Lock()
        self.total_input_tokens = 0
        self.total_output_tokens = 0
        self.total_cost = 0.0
        self.provider_usage = {}  # {provider: {input, output, cost}}

    def record(self, provider: str, model: str, input_tokens: int, output_tokens: int):
        """记录一次调用的 token 消耗"""
        pricing = PRICING.get(model, {"input": 1.0, "output": 2.0})
        cost = (input_tokens * pricing["input"] + output_tokens * pricing["output"]) / 1_000_000

        with self._lock:
            self.total_input_tokens += input_tokens
            self.total_output_tokens += output_tokens
            self.total_cost += cost

            if provider not in self.provider_usage:
                self.provider_usage[provider] = {
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cost": 0.0,
                    "calls": 0,
                }
            self.provider_usage[provider]["input_tokens"] += input_tokens
            self.provider_usage[provider]["output_tokens"] += output_tokens
            self.provider_usage[provider]["cost"] += cost
            self.provider_usage[provider]["calls"] += 1

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        with self._lock:
            return {
                "total_input_tokens": self.total_input_tokens,
                "total_output_tokens": self.total_output_tokens,
                "total_cost": round(self.total_cost, 6),
                "provider_usage": dict(self.provider_usage),
            }

    def reset(self):
        """重置统计"""
        with self._lock:
            self.total_input_tokens = 0
            self.total_output_tokens = 0
            self.total_cost = 0.0
            self.provider_usage = {}


class LLMClient:
    """
    LLM 客户端，支持多 provider fallback。

    Fallback 链: DeepSeek(30s) → retry(1s) → retry(4s) → DashScope(30s) → retry(1s) → None
    """

    def __init__(self, deepseek_api_key: str = "", dashscope_api_key: str = "",
                 http_proxy: str = None, https_proxy: str = None):
        self.deepseek_api_key = deepseek_api_key
        self.dashscope_api_key = dashscope_api_key
        self.http_proxy = http_proxy
        self.https_proxy = https_proxy

        self._cost_tracker = TokenCostTracker()
        self._state = "INITIALIZING"
        self._active_provider = None

        # 检测可用 provider
        self._providers = {}
        if deepseek_api_key:
            self._providers["deepseek"] = self._check_deepseek()
        if dashscope_api_key:
            self._providers["dashscope"] = self._check_dashscope()

        if self._providers:
            self._state = "READY"
            self._active_provider = next(iter(self._providers.keys()))
            logger.info(f"LLM client ready, providers: {list(self._providers.keys())}")
        else:
            self._state = "UNAVAILABLE"
            logger.warning("No LLM providers available")

    def _check_deepseek(self) -> bool:
        """检查 DeepSeek 是否可用"""
        if not self.deepseek_api_key:
            return False
        # 简单检查 key 格式
        if not self.deepseek_api_key.startswith("sk-"):
            logger.warning("DeepSeek API key format looks invalid")
        return True

    def _check_dashscope(self) -> bool:
        """检查 DashScope 是否可用"""
        if not self.dashscope_api_key:
            return False
        return True

    def _get_proxies(self) -> Optional[Dict[str, str]]:
        """获取代理配置"""
        proxies = {}
        if self.http_proxy:
            proxies["http"] = self.http_proxy
        if self.https_proxy:
            proxies["https"] = self.https_proxy
        return proxies if proxies else None

    def _call_deepseek(self, messages: List[Dict[str, str]], model: str = "deepseek-chat",
                       temperature: float = 0.7, max_tokens: int = 1000,
                       timeout: int = 30) -> Tuple[Optional[str], int, int]:
        """
        调用 DeepSeek API。

        Returns:
            (content, input_tokens, output_tokens)
        """
        import requests

        url = "https://api.deepseek.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.deepseek_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        proxies = self._get_proxies()
        response = requests.post(url, headers=headers, json=payload,
                                 timeout=timeout, proxies=proxies)

        if response.status_code == 401:
            raise LLMError(ERR_LLM_002, "DeepSeek API key invalid", 401)
        if response.status_code == 429:
            raise LLMError(ERR_LLM_003, "DeepSeek rate limit exceeded", 429)
        if response.status_code == 413:
            raise LLMError(ERR_LLM_004, "DeepSeek context length exceeded", 413)

        response.raise_for_status()
        data = response.json()

        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        input_tokens = usage.get("prompt_tokens", 0)
        output_tokens = usage.get("completion_tokens", 0)

        return content, input_tokens, output_tokens

    def _call_dashscope(self, messages: List[Dict[str, str]], model: str = "qwen-max",
                        temperature: float = 0.7, max_tokens: int = 1000,
                        timeout: int = 30) -> Tuple[Optional[str], int, int]:
        """
        调用 DashScope (通义千问) API。

        Returns:
            (content, input_tokens, output_tokens)
        """
        import requests

        url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"
        headers = {
            "Authorization": f"Bearer {self.dashscope_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "input": {
                "messages": messages,
            },
            "parameters": {
                "temperature": temperature,
                "max_tokens": max_tokens,
                "result_format": "message",
            },
        }

        proxies = self._get_proxies()
        response = requests.post(url, headers=headers, json=payload,
                                 timeout=timeout, proxies=proxies)

        if response.status_code == 401:
            raise LLMError(ERR_LLM_002, "DashScope API key invalid", 401)
        if response.status_code == 429:
            raise LLMError(ERR_LLM_003, "DashScope rate limit exceeded", 429)

        response.raise_for_status()
        data = response.json()

        content = data["output"]["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        input_tokens = usage.get("input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)

        return content, input_tokens, output_tokens

    def chat(self, messages: List[Dict[str, str]], model: str = None,
             temperature: float = 0.7, max_tokens: int = 1000) -> Optional[str]:
        """
        发送聊天请求，自动 fallback。

        Fallback 链: DeepSeek(30s) → retry(1s) → retry(4s) → DashScope(30s) → retry(1s) → None

        Args:
            messages: 消息列表 [{"role": "user"/"system"/"assistant", "content": "..."}]
            model: 模型名称，None 则使用默认
            temperature: 温度
            max_tokens: 最大输出 token

        Returns:
            回复文本，全部失败返回 None
        """
        if self._state == "UNAVAILABLE":
            logger.warning("LLM unavailable, returning None")
            return None

        # DeepSeek 尝试
        if "deepseek" in self._providers:
            ds_model = model or "deepseek-chat"
            # 第一次尝试
            try:
                content, in_tok, out_tok = self._call_deepseek(
                    messages, model=ds_model,
                    temperature=temperature, max_tokens=max_tokens, timeout=30
                )
                self._cost_tracker.record("deepseek", ds_model, in_tok, out_tok)
                self._active_provider = "deepseek"
                return content
            except Exception as e:
                logger.warning(f"DeepSeek attempt 1 failed: {e}")

            # 重试 1（1s 后）
            time.sleep(1)
            try:
                content, in_tok, out_tok = self._call_deepseek(
                    messages, model=ds_model,
                    temperature=temperature, max_tokens=max_tokens, timeout=30
                )
                self._cost_tracker.record("deepseek", ds_model, in_tok, out_tok)
                self._active_provider = "deepseek"
                return content
            except Exception as e:
                logger.warning(f"DeepSeek attempt 2 failed: {e}")

            # 重试 2（4s 后）
            time.sleep(4)
            try:
                content, in_tok, out_tok = self._call_deepseek(
                    messages, model=ds_model,
                    temperature=temperature, max_tokens=max_tokens, timeout=30
                )
                self._cost_tracker.record("deepseek", ds_model, in_tok, out_tok)
                self._active_provider = "deepseek"
                return content
            except Exception as e:
                logger.warning(f"DeepSeek attempt 3 failed: {e}, falling back to DashScope")

        # DashScope fallback
        if "dashscope" in self._providers:
            qwen_model = "qwen-max" if model and "max" in model else "qwen-plus"
            if model and model.startswith("qwen"):
                qwen_model = model

            try:
                content, in_tok, out_tok = self._call_dashscope(
                    messages, model=qwen_model,
                    temperature=temperature, max_tokens=max_tokens, timeout=30
                )
                self._cost_tracker.record("dashscope", qwen_model, in_tok, out_tok)
                self._active_provider = "dashscope"
                logger.warning("Switched to DashScope (DeepSeek unavailable)")
                return content
            except Exception as e:
                logger.warning(f"DashScope attempt 1 failed: {e}")

            # 重试
            time.sleep(1)
            try:
                content, in_tok, out_tok = self._call_dashscope(
                    messages, model=qwen_model,
                    temperature=temperature, max_tokens=max_tokens, timeout=30
                )
                self._cost_tracker.record("dashscope", qwen_model, in_tok, out_tok)
                self._active_provider = "dashscope"
                return content
            except Exception as e:
                logger.error(f"DashScope attempt 2 failed: {e}")

        logger.error("All LLM providers unavailable")
        return None

    def health(self) -> Dict[str, Any]:
        """检查 LLM 服务健康状态"""
        return {
            "state": self._state,
            "active_provider": self._active_provider,
            "available_providers": list(self._providers.keys()),
            "deepseek_configured": bool(self.deepseek_api_key),
            "dashscope_configured": bool(self.dashscope_api_key),
            "cost_stats": self._cost_tracker.get_stats(),
        }

    def estimate_tokens(self, messages: List[Dict[str, str]]) -> int:
        """
        估算消息的 token 数量。
        使用粗略估算：中文约 1.5 字/token，英文约 4 字符/token。
        """
        total_chars = 0
        for msg in messages:
            total_chars += len(msg.get("content", ""))
            total_chars += len(msg.get("role", ""))

        # 粗略估算：假设平均 3 字符/token
        return max(1, total_chars // 3)

    def get_cost_stats(self) -> Dict[str, Any]:
        """获取成本统计"""
        return self._cost_tracker.get_stats()

    def reset_cost_stats(self):
        """重置成本统计"""
        self._cost_tracker.reset()

    @property
    def state(self):
        return self._state

    @property
    def active_provider(self):
        return self._active_provider
