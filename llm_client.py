#!/usr/bin/env python3
"""
Looki AI News - 统一多模型客户端（OpenAI 兼容接口）
支持：
- github_models : GitHub Models 免费层（GitHub Actions 内置 GITHUB_TOKEN）
- gemini        : Google Gemini OpenAI 兼容接口（GEMINI_API_KEY）
- volcengine    : 火山引擎方舟 ARK（VOLC_API_KEY）
- openrouter    : OpenRouter（OPENROUTER_API_KEY）
- openai        : 任意 OpenAI 兼容端点（LLM_API_KEY + LLM_BASE_URL）
"""

import os
from typing import Optional, Tuple
from openai import OpenAI


PROVIDER_DEFAULTS = {
    "gemini": {
        "env_key": "GEMINI_API_KEY",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "filter_model": "gemini-3.5-flash-lite",
        "analyzer_model": "gemini-3.5-flash",
    },
    "groq": {
        "env_key": "GROQ_API_KEY",
        "base_url": "https://api.groq.com/openai/v1",
        "filter_model": "llama-3.3-70b-versatile",
        "analyzer_model": "llama-3.3-70b-versatile",
    },
    "deepseek": {
        "env_key": "DEEPSEEK_API_KEY",
        "base_url": "https://api.deepseek.com/v1",
        "filter_model": "deepseek-chat",
        "analyzer_model": "deepseek-chat",
    },
    "volcengine": {
        "env_key": "VOLC_API_KEY",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "filter_model": "doubao-1-5-pro-32k-250115",
        "analyzer_model": "doubao-seed-1-6-251015",
    },
    "openrouter": {
        "env_key": "OPENROUTER_API_KEY",
        "base_url": "https://openrouter.ai/api/v1",
        "filter_model": "google/gemini-2.5-flash",
        "analyzer_model": "anthropic/claude-sonnet-4",
    },
    "openai": {
        "env_key": "LLM_API_KEY",
        "base_url": "https://api.openai.com/v1",
        "filter_model": "gpt-4o-mini",
        "analyzer_model": "gpt-4o",
    },
}


class FatalLLMError(RuntimeError):
    """致命模型调用错误（认证失败、欠费、权限不足等），应中断流程避免静默降级。"""


def is_fatal_llm_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    fatal_signals = [
        "accountoverdueerror",
        "overdue balance",
        "insufficient_quota",
        "invalid_api_key",
        "authentication",
        "unauthorized",
        "error code: 401",
        "error code: 403",
        "status code: 401",
        "status code: 403",
    ]
    return any(sig in msg for sig in fatal_signals)


def is_retryable_llm_error(exc: Exception) -> bool:
    """判断是否为临时可重试错误（429 限频、500/502/503/504 服务端波动、网络超时等）。"""
    if is_fatal_llm_error(exc):
        return False
    msg = str(exc).lower()
    retryable_signals = [
        "429",
        "500",
        "502",
        "503",
        "504",
        "rate",
        "quota",
        "overloaded",
        "unavailable",
        "internal server error",
        "bad gateway",
        "service unavailable",
        "gateway timeout",
        "timeout",
        "timed out",
        "connection",
        "temporarily",
        "try again",
    ]
    return any(sig in msg for sig in retryable_signals)


def get_fallback_model(provider: str, role: str, current_model: str) -> Optional[str]:
    """当主模型持续 503/过载时的同厂商降级备选模型。"""
    if provider == "gemini":
        if current_model != "gemini-3.5-flash-lite":
            return "gemini-3.5-flash-lite"
        return "gemini-3.5-flash"
    return None


def resolve_llm_config(
    role: str = "filter",
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
) -> Tuple[str, str, str, str]:
    """
    解析 LLM 配置，返回 (provider, api_key, base_url, model)
    role: "filter" 或 "analyzer"
    """
    resolved_provider = (provider or os.getenv("LLM_PROVIDER") or "").strip().lower()

    # 自动探测（如果未显式指定 LLM_PROVIDER）
    if not resolved_provider:
        if model and (model.startswith("anthropic/") or model.startswith("google/")):
            resolved_provider = "openrouter"
        elif os.getenv("GEMINI_API_KEY"):
            resolved_provider = "gemini"
        elif os.getenv("GROQ_API_KEY"):
            resolved_provider = "groq"
        elif os.getenv("DEEPSEEK_API_KEY"):
            resolved_provider = "deepseek"
        elif os.getenv("VOLC_API_KEY"):
            resolved_provider = "volcengine"
        elif os.getenv("OPENROUTER_API_KEY"):
            resolved_provider = "openrouter"
        elif os.getenv("LLM_API_KEY"):
            resolved_provider = "openai"
        else:
            resolved_provider = "gemini"

    if resolved_provider not in PROVIDER_DEFAULTS:
        raise ValueError(
            f"不支持的 LLM_PROVIDER: {resolved_provider}，"
            f"可选: {', '.join(PROVIDER_DEFAULTS.keys())}"
        )

    defaults = PROVIDER_DEFAULTS[resolved_provider]

    resolved_key = (
        api_key
        or os.getenv(defaults["env_key"])
        or os.getenv("LLM_API_KEY")
        or ""
    ).strip()

    if not resolved_key:
        raise ValueError(
            f"未配置 {resolved_provider} 的 API Key！请设置环境变量 {defaults['env_key']}"
        )

    env_base_url = (
        os.getenv("VOLC_ENDPOINT")
        if resolved_provider == "volcengine"
        else os.getenv("LLM_BASE_URL")
    )
    resolved_base_url = (base_url or env_base_url or defaults["base_url"]).strip()

    role_env = "FILTER_MODEL" if role == "filter" else "ANALYZER_MODEL"
    resolved_model = (
        model
        or os.getenv(role_env)
        or defaults[f"{role}_model"]
    ).strip()

    return resolved_provider, resolved_key, resolved_base_url, resolved_model


def create_llm_client(
    role: str = "filter",
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    timeout: float = 180.0,
) -> Tuple[OpenAI, str, str]:
    """创建统一 OpenAI 兼容客户端，返回 (client, model, provider)"""
    resolved_provider, resolved_key, resolved_base_url, resolved_model = resolve_llm_config(
        role=role,
        provider=provider,
        model=model,
        api_key=api_key,
        base_url=base_url,
    )
    client = OpenAI(
        api_key=resolved_key,
        base_url=resolved_base_url,
        timeout=timeout,
    )
    return client, resolved_model, resolved_provider
