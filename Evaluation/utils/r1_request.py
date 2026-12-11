"""
General-purpose LLM API request module.

Supports OpenAI-compatible APIs (DeepSeek, Qwen, GLM, etc.) and custom HTTP APIs.
Configure via environment variables or the config dict below.

Environment variables (preferred):
    LLM_API_KEY      - API key
    LLM_BASE_URL     - Base URL (e.g. https://api.openai.com/v1)
    LLM_MODEL        - Model name (e.g. gpt-4o, deepseek-chat)
    LLM_PROVIDER     - "openai_compatible" (default) or "custom"

For custom provider, override _query_for_api_custom() with your own logic.
"""

import os
import re
import requests
from typing import List, Dict

from langchain_openai import ChatOpenAI


# ============================================================
# Configuration — override via env vars or edit defaults below
# ============================================================

_DEFAULTS = {
    "api_key": "sk-your-key-here",
    "base_url": "https://api.openai.com/v1",
    "model": "gpt-4o",
    "provider": "openai_compatible",
}


def _get_config() -> dict:
    """Read config from environment variables, falling back to defaults."""
    return {
        "api_key": os.environ.get("LLM_API_KEY", _DEFAULTS["api_key"]),
        "base_url": os.environ.get("LLM_BASE_URL", _DEFAULTS["base_url"]),
        "model": os.environ.get("LLM_MODEL", _DEFAULTS["model"]),
        "provider": os.environ.get("LLM_PROVIDER", _DEFAULTS["provider"]),
    }


# ============================================================
# Backend: OpenAI-compatible (default)
# ============================================================

def _query_for_api_openai(data: List[Dict], config: dict) -> str:
    """Call an OpenAI-compatible chat-completion endpoint with streaming."""
    model_client = ChatOpenAI(
        model=config["model"],
        base_url=config["base_url"],
        api_key=config["api_key"],
        streaming=True,
        default_headers={"apikey": config["api_key"]},
    )

    try:
        full_response = ""
        for chunk in model_client.stream(data):
            chunk_content = chunk.content
            if chunk_content:
                full_response += chunk_content
        return full_response
    except Exception as e:
        print(f"Request failed: {e}")
        return f"Request failed: {e}"


# ============================================================
# Backend: Custom HTTP (override this for non-OpenAI APIs)
# ============================================================

def _query_for_api_custom(data: List[Dict], config: dict) -> str:
    """
    Custom API caller — edit this function for your own endpoint format.

    data is a list of OpenAI-format messages:
        [{"role": "user", "content": [{"type": "text", "text": "..."}]}]

    Must return the model's text response as a string.
    """
    headers = {
        "Authorization": f"Bearer {config['api_key']}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": config["model"],
        "messages": data,
    }

    try:
        resp = requests.post(
            config["base_url"],
            headers=headers,
            json=payload,
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]
    except Exception as e:
        print(f"Custom API request failed: {e}")
        return f"Request failed: {e}"


# ============================================================
# Dispatcher
# ============================================================

def _query_for_api(data: List[Dict]) -> str:
    """Route to the appropriate backend based on config."""
    config = _get_config()
    if config["provider"] == "custom":
        return _query_for_api_custom(data, config)
    return _query_for_api_openai(data, config)


# ============================================================
# Public API — keep this interface stable for downstream callers
# ============================================================

def get_response_diagnosis(content, sample_count=1, pattern=r'<预测推理诊断列表>中是否存在与<标准诊断结果>一致的诊断：([是|否])'):

    try:
        data = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": content},
                ]
            }
        ]
        
        # 如果只采样1次，直接返回结果
        if sample_count == 1:
            think_ans, final_ans = _query_for_api(data)
            return "successful", think_ans, final_ans
        
        # 多次采样的逻辑
        pos_ans = "" 
        pos_think = ""
        neg_ans = ""
        neg_think = ""
        pos_count = 0
        neg_count = 0
        
        for idx in range(sample_count):
            think_ans, final_ans = _query_for_api(data)

            res = re.findall(pattern, final_ans)
            if not res: continue
                
            res = res[0]

            if res == "是":
                pos_count += 1
                if pos_count == 1:
                    pos_ans = final_ans
                    pos_think = think_ans
            else:
                neg_count += 1
                if neg_count == 1:
                    neg_ans = final_ans
                    neg_think = think_ans
            
            # 达到多数票决条件时提前返回
            majority_threshold = (sample_count + 1) // 2
            if pos_count >= majority_threshold:
                return "successful", pos_think, pos_ans
            if neg_count >= majority_threshold:
                return "successful", neg_think, neg_ans

        # 如果没有达到多数票决，返回票数更多的结果
        if pos_count > neg_count:
            return "successful", pos_think, pos_ans
        else:
            return "successful", neg_think, neg_ans

    except requests.exceptions.RequestException as e:
        print(f"请求失败：{e}")
        return "error", "", str(e)
