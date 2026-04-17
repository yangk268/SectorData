#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""结果格式化：统一最终输出结构"""

from typing import Any, Dict


def format_pipeline_output(raw_result: Dict[str, Any]) -> Dict[str, Any]:
    """
    将流程原始输出标准化为稳定结构，便于CLI/API/前端消费。
    """
    final_summary = raw_result.get("final_summary", {}) or {}
    final_summary_text = str(final_summary.get("conclusion") or final_summary.get("raw_text") or "").strip()

    return {
        "success": bool(raw_result.get("success", False)),
        "stage": raw_result.get("stage", ""),
        "theme_name": raw_result.get("theme_name", ""),
        "dimension_inputs": raw_result.get("dimension_inputs", {}),
        "dimension_opinions": raw_result.get("dimension_opinions", {}),
        "bullish_opinion": raw_result.get("bullish_opinion", {}),
        "bearish_opinion": raw_result.get("bearish_opinion", {}),
        "final_summary": final_summary,
        "final_summary_text": final_summary_text,
        "pipeline_logs": raw_result.get("pipeline_logs", []),
        "error_type": raw_result.get("error_type", ""),
        "error_message": raw_result.get("error_message", ""),
        "message": raw_result.get("message", ""),
    }