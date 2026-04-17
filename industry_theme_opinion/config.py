#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""行业主题观点项目 - 基础配置"""

from typing import Any, Dict

# 默认模型配置（后续任务会在通用Agent调用中实际使用）
# DEFAULT_MODEL_NAME = "Gemini-2.5-pro"
# DEFAULT_MODEL_NAME = "DeepSeek-R1-0528"
DEFAULT_MODEL_NAME = "Qwen3.5-122B-A10B"
# DEFAULT_MODEL_NAME = "Qwen3-235B-A22B"
MODEL_PARAMS: Dict[str, Any] = {
    "model": DEFAULT_MODEL_NAME,
    "temperature": 0.5,
    "stream": False,
}

# RAG 查询参数（后续任务会在 rag_provider 中消费）
RAG_PARAMS: Dict[str, Any] = {
    "max_size": 10,
    "lookback_days": 30,
    "is_gen": False,
    "model_name": "qwen3-30b-a3b-instruct-2507",
}

# 流程开关（后续任务用于流程控制）
FLOW_SWITCHES: Dict[str, bool] = {
    "enable_rag": True,
    "fail_fast": False,
    "debug": True,
}

# 数据库配置
DATABASE_CONFIG: Dict[str, Any] = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "",
    "database": "ktrdata",
    "charset": "utf8mb4",
    # 日期取数策略：
    # - strict_yesterday: 仅查昨天(dt=CURDATE()-1)
    # - fallback_yesterday_latest: 先查昨天，空则回退到昨天之前的最新历史日
    "date_fetch_mode": "fallback_yesterday_latest",
}


def get_runtime_config() -> Dict[str, Any]:
    """统一读取运行配置，供流程模块集中访问。"""
    return {
        "model": MODEL_PARAMS.copy(),
        "rag": RAG_PARAMS.copy(),
        "flow": FLOW_SWITCHES.copy(),
        "database": DATABASE_CONFIG.copy(),
    }