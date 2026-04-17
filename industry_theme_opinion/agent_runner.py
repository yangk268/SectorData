#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用 Agent 调用封装：统一调用 simple_llm_call 并标准化返回"""

from typing import Any, Dict, Optional
import time

from industry_theme_opinion.config import get_runtime_config
from industry_theme_opinion.simple_llm_call import simple_llm_call


def run_agent(
    agent_name: str,
    system_prompt: str,
    user_prompt: str,
    model_params: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    通用Agent调用方法。
    - 统一参数：agent名称、系统提示词、用户提示词、模型参数
    - 统一返回：success/output_text/error_message/raw_response
    """
    runtime_config = get_runtime_config()
    default_model_cfg = runtime_config.get("model", {})

    merged_params: Dict[str, Any] = default_model_cfg.copy()
    if model_params:
        merged_params.update(model_params)

    model_name = str(merged_params.get("model", "Gemini-2.5-pro"))
    dry_run = bool(merged_params.get("dry_run", False))

    if not agent_name or not isinstance(agent_name, str):
        return _build_error_result(
            agent_name="unknown",
            model=model_name,
            error_type="invalid_agent_name",
            error_message="agent_name 不能为空且必须为字符串",
        )

    if dry_run:
        return {
            "success": True,
            "agent_name": agent_name,
            "model": model_name,
            "output_text": f"[dry_run] {agent_name} 调用已通过参数校验。",
            "error_type": "",
            "error_message": "",
            "raw_response": None,
        }

    llm_start = time.perf_counter()
    try:
        response, text = simple_llm_call(
            prompt_sys=system_prompt,
            prompt_usr=user_prompt,
            model=model_name,
        )
        llm_elapsed = time.perf_counter() - llm_start
        print(f"[LLM步骤耗时] agent={agent_name}, model={model_name}, elapsed={llm_elapsed:.3f}s")
    except Exception as exc:
        llm_elapsed = time.perf_counter() - llm_start
        print(f"[LLM步骤耗时] agent={agent_name}, model={model_name}, exception_elapsed={llm_elapsed:.3f}s")
        return _build_error_result(
            agent_name=agent_name,
            model=model_name,
            error_type="llm_exception",
            error_message=str(exc),
        )

    if response is None:
        return _build_error_result(
            agent_name=agent_name,
            model=model_name,
            error_type="llm_call_failed",
            error_message=str(text),
        )

    output_text = text if isinstance(text, str) else str(text)

    return {
        "success": True,
        "agent_name": agent_name,
        "model": model_name,
        "output_text": output_text,
        "error_type": "",
        "error_message": "",
        "raw_response": response,
    }


def _build_error_result(
    agent_name: str,
    model: str,
    error_type: str,
    error_message: str
) -> Dict[str, Any]:
    """构造统一错误返回对象。"""
    return {
        "success": False,
        "agent_name": agent_name,
        "model": model,
        "output_text": "",
        "error_type": error_type,
        "error_message": error_message,
        "raw_response": None,
    }