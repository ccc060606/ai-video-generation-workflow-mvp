"""大模型接口模块 — OpenAI-compatible API + Ollama 本地模型.

支持火山方舟 Ark、OpenAI、Ollama 及任何兼容接口。
自动检测 API_BASE 选择适配器。
"""

from __future__ import annotations

import json
import logging
from enum import Enum
from typing import Any, Optional

from .config import get_env

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# HTTP 请求（零依赖，仅用标准库 urllib）
# ---------------------------------------------------------------------------

import urllib.error
import urllib.request


class ProviderType(str, Enum):
    """API 运营商类型."""
    VOLCANO_ARK = "volcano_ark"
    OPENAI = "openai"
    OLLAMA = "ollama"
    AUTO = "auto"


# 运营商别名映射（中文 → ProviderType）
PROVIDER_ALIASES: dict[str, ProviderType] = {
    "火山方舟": ProviderType.VOLCANO_ARK,
    "火山": ProviderType.VOLCANO_ARK,
    "ark": ProviderType.VOLCANO_ARK,
    "volcano": ProviderType.VOLCANO_ARK,
    "openai": ProviderType.OPENAI,
    "chatgpt": ProviderType.OPENAI,
    "gpt": ProviderType.OPENAI,
    "ollama": ProviderType.OLLAMA,
    "本地": ProviderType.OLLAMA,
    "local": ProviderType.OLLAMA,
    "auto": ProviderType.AUTO,
    "自动": ProviderType.AUTO,
}


def detect_provider(api_base: str) -> ProviderType:
    """根据 API_BASE URL 自动检测运营商."""
    base_lower = api_base.lower()
    if "ark.cn-beijing.volces.com" in base_lower or "volces.com" in base_lower:
        return ProviderType.VOLCANO_ARK
    if "openai.com" in base_lower:
        return ProviderType.OPENAI
    if "localhost" in base_lower or "127.0.0.1" in base_lower or ":11434" in base_lower:
        return ProviderType.OLLAMA
    # 默认按 OpenAI-compatible 处理
    return ProviderType.OPENAI


def resolve_provider(name_or_alias: str) -> ProviderType:
    """将用户输入的运营商名称解析为 ProviderType."""
    key = name_or_alias.lower().strip()
    if key in PROVIDER_ALIASES:
        return PROVIDER_ALIASES[key]
    # 尝试直接匹配枚举值
    for pt in ProviderType:
        if pt.value == key:
            return pt
    return ProviderType.AUTO


def get_default_model_for_provider(provider: ProviderType) -> str:
    """获取运营商的默认模型."""
    defaults = {
        ProviderType.VOLCANO_ARK: "ep-20260702121526-hkgh2",
        ProviderType.OPENAI: "gpt-4o",
        ProviderType.OLLAMA: "qwen3",
    }
    return defaults.get(provider, "gpt-4o")


# ---------------------------------------------------------------------------
# Ollama API 调用
# ---------------------------------------------------------------------------

def _ollama_chat(
    messages: list[dict[str, str]],
    model: str = "qwen3",
    host: str = "http://localhost:11434",
    temperature: float = 0.7,
    timeout: int = 120,
) -> dict[str, Any]:
    """调用 Ollama 本地 API.

    Ollama API 格式:
      请求: POST /api/chat  {"model":"qwen3","messages":[...],"stream":false}
      响应: {"model":"...","message":{"role":"assistant","content":"..."}}
    """
    url = host.rstrip("/") + "/api/chat"

    payload = json.dumps({
        "model": model,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": temperature,
        },
    }).encode("utf-8")

    headers = {"Content-Type": "application/json"}

    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data.get("message", {}).get("content", "")
            return {"success": True, "content": content, "error": "", "usage": {}}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        logger.error("Ollama HTTP %s: %s", e.code, body[:500])
        return {"success": False, "content": "", "error": f"Ollama HTTP {e.code}: {body[:300]}", "usage": {}}
    except Exception as e:
        logger.error("Ollama 请求异常: %s", e)
        return {"success": False, "content": "", "error": f"Ollama: {e}", "usage": {}}


# ---------------------------------------------------------------------------
# OpenAI-compatible API 调用（火山方舟 / OpenAI 通用）
# ---------------------------------------------------------------------------

def _openai_compatible_chat(
    messages: list[dict[str, str]],
    model: str = "",
    api_key: str = "",
    api_base: str = "",
    temperature: float = 0.7,
    max_tokens: int = 2048,
    timeout: int = 60,
) -> dict[str, Any]:
    """发送 OpenAI-compatible Chat Completion 请求.

    适用于火山方舟 Ark、OpenAI 及任何兼容接口。
    """
    key = api_key
    base = api_base
    model_name = model

    if not key:
        return {"success": False, "content": "", "error": "未配置 API Key", "usage": {}}

    url = base.rstrip("/") + "/chat/completions"

    payload = json.dumps({
        "model": model_name,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
    }

    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            return {"success": True, "content": content, "error": "", "usage": usage}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        logger.error("LLM HTTP %s: %s", e.code, body[:500])
        return {"success": False, "content": "", "error": f"HTTP {e.code}: {body[:300]}", "usage": {}}
    except Exception as e:
        logger.error("LLM 请求异常: %s", e)
        return {"success": False, "content": "", "error": str(e), "usage": {}}


# ---------------------------------------------------------------------------
# LLM 客户端
# ---------------------------------------------------------------------------

class LLMClient:
    """大模型客户端 — 多运营商支持.

    支持:
    - 火山方舟 Ark (OpenAI-compatible)
    - OpenAI (及任何 OpenAI-compatible 接口)
    - Ollama 本地模型 (localhost:11434)
    - 自动检测运营商
    - Mock 模式（测试用）
    """

    def __init__(
        self,
        provider: str | ProviderType = ProviderType.AUTO,
        model: str = "",
        api_key: str = "",
        api_base: str = "",
        ollama_host: str = "",
        mock: bool = False,
    ) -> None:
        self.mock = mock

        # 解析运营商
        if isinstance(provider, str):
            self.provider = resolve_provider(provider)
        else:
            self.provider = provider

        # API 配置
        self.api_key = api_key or get_env("LLM_API_KEY")
        self.api_base = api_base or get_env("LLM_API_BASE", "https://api.openai.com/v1")
        self.ollama_host = ollama_host or get_env("OLLAMA_HOST", "http://localhost:11434")

        # 自动检测运营商
        if self.provider == ProviderType.AUTO:
            self.provider = detect_provider(self.api_base)

        # 模型选择
        if model:
            self.model = model
        elif self.provider == ProviderType.OLLAMA:
            self.model = get_env("OLLAMA_MODEL") or get_default_model_for_provider(self.provider)
        else:
            self.model = get_env("LLM_MODEL") or get_default_model_for_provider(self.provider)

        logger.info("LLMClient: provider=%s model=%s base=%s", self.provider.value, self.model, self.api_base)

    @property
    def is_configured(self) -> bool:
        """是否已配置."""
        if self.provider == ProviderType.OLLAMA:
            return True  # Ollama 不需要 API Key
        return bool(self.api_key)

    @property
    def provider_label(self) -> str:
        """运营商中文标签."""
        labels = {
            ProviderType.VOLCANO_ARK: "火山方舟",
            ProviderType.OPENAI: "OpenAI",
            ProviderType.OLLAMA: f"Ollama ({self.model})",
            ProviderType.AUTO: "自动",
        }
        return labels.get(self.provider, "未知")

    # ------------------------------------------------------------------
    # Ollama 工具方法
    # ------------------------------------------------------------------

    def list_ollama_models(self) -> list[str]:
        """获取已安装的 Ollama 模型列表."""
        try:
            url = self.ollama_host.rstrip("/") + "/api/tags"
            with urllib.request.urlopen(url, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return [m["name"] for m in data.get("models", [])]
        except Exception as e:
            logger.warning("获取 Ollama 模型列表失败: %s", e)
            return []

    def is_ollama_available(self) -> bool:
        """检查 Ollama 服务是否可用."""
        try:
            url = self.ollama_host.rstrip("/") + "/api/tags"
            with urllib.request.urlopen(url, timeout=3) as resp:
                return resp.status == 200
        except Exception:
            return False

    # ------------------------------------------------------------------
    # 对话接口
    # ------------------------------------------------------------------

    def chat(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        timeout: int = 120,
    ) -> dict[str, Any]:
        """发送单轮对话.

        Returns:
            {"success": bool, "content": str, "error": str, "usage": dict}
        """
        if self.mock:
            return self._mock_response(prompt)

        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        if self.provider == ProviderType.OLLAMA:
            return _ollama_chat(
                messages=messages,
                model=self.model,
                host=self.ollama_host,
                temperature=temperature,
                timeout=timeout,
            )
        else:
            return _openai_compatible_chat(
                messages=messages,
                model=self.model,
                api_key=self.api_key,
                api_base=self.api_base,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
            )

    def chat_json(
        self,
        prompt: str,
        system_prompt: str = "",
        temperature: float = 0.3,
        timeout: int = 120,
        max_tokens: int = 2048,
    ) -> dict[str, Any]:
        """对话并解析 JSON 响应.

        Returns:
            {"success": bool, "data": dict|None, "error": str}
        """
        result = self.chat(prompt, system_prompt, temperature, timeout=timeout, max_tokens=max_tokens)
        if not result["success"]:
            return {"success": False, "data": None, "error": result["error"]}

        content = result["content"]
        # 尝试提取 JSON（可能被 ```json ... ``` 包裹）
        if "```json" in content:
            start = content.index("```json") + 7
            end = content.index("```", start)
            content = content[start:end].strip()
        elif "```" in content:
            start = content.index("```") + 3
            end = content.index("```", start)
            content = content[start:end].strip()

        try:
            data = json.loads(content)
            return {"success": True, "data": data, "error": ""}
        except json.JSONDecodeError as e:
            return {"success": False, "data": None, "error": f"JSON 解析失败: {e}"}

    def test_connection(self) -> dict[str, Any]:
        """测试 API 连接.

        Returns:
            {"success": bool, "message": str, "model": str, "latency_ms": float, "provider": str}
        """
        import time
        start = time.time()

        if self.provider == ProviderType.OLLAMA:
            available = self.is_ollama_available()
            latency = (time.time() - start) * 1000
            if available:
                models = self.list_ollama_models()
                return {
                    "success": True,
                    "message": f"Ollama 可用，已安装模型: {', '.join(models[:5])}",
                    "model": self.model,
                    "latency_ms": round(latency, 0),
                    "provider": self.provider.value,
                }
            return {
                "success": False,
                "message": "Ollama 服务不可用，请确认已启动 ollama serve",
                "model": self.model,
                "latency_ms": round(latency, 0),
                "provider": self.provider.value,
            }

        result = self.chat("你好，请用一句话介绍自己。", max_tokens=100)
        latency = (time.time() - start) * 1000

        if result["success"]:
            return {
                "success": True,
                "message": result["content"][:200],
                "model": self.model,
                "latency_ms": round(latency, 0),
                "provider": self.provider.value,
            }
        return {
            "success": False,
            "message": result["error"],
            "model": self.model,
            "latency_ms": round(latency, 0),
            "provider": self.provider.value,
        }

    def _mock_response(self, prompt: str) -> dict[str, Any]:
        """Mock 响应（测试用）."""
        logger.info("LLM Mock: 收到 prompt (len=%d)", len(prompt))
        return {
            "success": True,
            "content": json.dumps({"analysis": "Mock 分析结果", "score": 80}, ensure_ascii=False),
            "error": "",
            "usage": {"prompt_tokens": len(prompt), "completion_tokens": 50, "total_tokens": len(prompt) + 50},
        }


# ---------------------------------------------------------------------------
# 全局单例
# ---------------------------------------------------------------------------

_default_client: Optional[LLMClient] = None


def get_llm_client(
    provider: str | ProviderType = ProviderType.AUTO,
    mock: bool = False,
) -> LLMClient:
    """获取 LLM 客户端（可指定运营商）."""
    global _default_client
    if provider == ProviderType.AUTO and _default_client is not None:
        return _default_client
    client = LLMClient(provider=provider, mock=mock)
    if provider == ProviderType.AUTO:
        _default_client = client
    return client


def reset_llm_client() -> None:
    """重置全局客户端（切换运营商后调用）."""
    global _default_client
    _default_client = None
