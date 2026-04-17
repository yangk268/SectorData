#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新闻政策面 RAG 提供层：封装 simple_rag.rag_search 并提供降级能力"""

import datetime
from typing import Any, Dict, List, Optional

from industry_theme_opinion.config import get_runtime_config
from industry_theme_opinion.simple_rag import rag_search


def _build_rag_query(theme_name: str, sector_id: Optional[str] = None, sector_alias: Optional[str] = None) -> str:
    """将主题名映射为RAG查询语句。"""
    query_parts = [theme_name]
    
    if sector_alias:
        query_parts.append(sector_alias)
    
    if sector_id:
        # 提取sector_id中的代码部分，如从"012433.SH"提取"012433"
        code_part = sector_id.split('.')[0] if '.' in sector_id else sector_id
        query_parts.append(code_part)
    
    query_parts.extend(["行业", "新闻", "政策", "监管", "事件"])
    return " ".join(query_parts)


def _build_degraded_result(
    theme_name: str,
    query: str,
    reason: str,
    details: Optional[str] = None
) -> Dict[str, Any]:
    """统一降级返回结构。"""
    return {
        "success": False,
        "degraded": True,
        "theme_name": theme_name,
        "query": query,
        "chunks": [],
        "chunk_count": 0,
        "reason": reason,
        "details": details or "",
        "message": "RAG无可用结果，已降级为空片段并继续后续流程。",
    }


def get_news_policy_rag_data(
    theme_name: str,
    sector_id: Optional[str] = None,
    sector_alias: Optional[str] = None,
    max_size: Optional[int] = None,
    keywords: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    获取新闻政策面RAG数据（统一输出结构）。
    - 成功时返回 chunks 与检索元信息
    - 失败/空结果时返回降级结构，不抛异常
    """
    runtime_config = get_runtime_config()
    rag_cfg = runtime_config.get("rag", {})

    query = _build_rag_query(theme_name, sector_id, sector_alias)
    now = datetime.datetime.now()
    lookback_days = int(rag_cfg.get("lookback_days", 30))
    start_time = (now - datetime.timedelta(days=lookback_days)).strftime("%Y-%m-%d %H:%M:%S")
    end_time = now.strftime("%Y-%m-%d %H:%M:%S")

    request_max_size = int(max_size or rag_cfg.get("max_size", 10))
    request_keywords = keywords if keywords is not None else [theme_name]

    try:
        rag_result = rag_search(
            query=query,
            keywords=request_keywords,
            start_time=start_time,
            end_time=end_time,
            max_size=request_max_size,
            is_gen=bool(rag_cfg.get("is_gen", False)),
            model_name=str(rag_cfg.get("model_name", "qwen3-30b-a3b-instruct-2507")),
        )
    except Exception as exc:
        return _build_degraded_result(
            theme_name=theme_name,
            query=query,
            reason="rag_exception",
            details=str(exc),
        )

    if not isinstance(rag_result, dict):
        return _build_degraded_result(
            theme_name=theme_name,
            query=query,
            reason="invalid_rag_response",
            details=f"type={type(rag_result)}",
        )

    if not rag_result.get("success", False):
        return _build_degraded_result(
            theme_name=theme_name,
            query=query,
            reason="rag_failed",
            details=str(rag_result.get("error", "unknown error")),
        )

    chunks = rag_result.get("chunks", []) or []
    filtered_count = int(rag_result.get("filtered_count", 0))

    if len(chunks) == 0:
        return _build_degraded_result(
            theme_name=theme_name,
            query=query,
            reason="empty_chunks",
            details="RAG检索成功但无可用新闻片段",
        )

    return {
        "success": True,
        "degraded": False,
        "theme_name": theme_name,
        "query": query,
        "chunks": chunks,
        "chunk_count": len(chunks),
        "filtered_count": filtered_count,
        "message": "RAG检索成功。",
    }