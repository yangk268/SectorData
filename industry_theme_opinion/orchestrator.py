#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""行业主题观点流程编排器：五维度 Agent 执行逻辑"""

import concurrent.futures
import json
import logging
import os
import re
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from industry_theme_opinion.agent_runner import run_agent
from industry_theme_opinion.config import get_runtime_config
from industry_theme_opinion.data_providers import get_all_structured_data
from industry_theme_opinion.prompts import get_agent_prompt
from industry_theme_opinion.rag_provider import get_news_policy_rag_data

DIMENSION_AGENT_MAPPING: Dict[str, str] = {
    "fundamental": "fundamental_agent",
    "technical": "technical_agent",
    "capital_market": "capital_market_agent",
    "fund_flow": "fund_flow_agent",
    "news_policy": "news_policy_agent",
}

LOGGER = logging.getLogger(__name__)
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")

SUMMARY_DIMENSION_KEYS = (
    "fundamental",
    "technical",
    "capital_market",
    "fund_flow",
    "news_policy",
)


def _normalize_score(score_value: int) -> int:
    """将评分限制在 0-100 区间。"""
    return max(0, min(100, score_value))


def _parse_summary_scoring(output_text: str) -> Dict[str, Any]:
    """从汇总Agent文本中抽取结构化评分字段。"""
    text = output_text or ""
    dimension_scores: Dict[str, Optional[int]] = {key: None for key in SUMMARY_DIMENSION_KEYS}

    for key in SUMMARY_DIMENSION_KEYS:
        match = re.search(
            rf"(?:^|\n)\s*[-*]?\s*\**{re.escape(key)}\**\s*[:：]\s*(-?\d+)",
            text,
            flags=re.IGNORECASE,
        )
        if match:
            try:
                dimension_scores[key] = _normalize_score(int(match.group(1)))
            except Exception:
                dimension_scores[key] = None

    final_score: Optional[int] = None
    final_score_match = re.search(r"最终得分\s*[:：]\s*(-?\d+)", text)
    if final_score_match:
        try:
            final_score = _normalize_score(int(final_score_match.group(1)))
        except Exception:
            final_score = None

    core_viewpoint = ""
    core_match = re.search(r"核心观点(?:（100字以内）)?\s*[:：]\s*([^\n\r]+)", text)
    if not core_match:
        core_match = re.search(r"最终的核心观点和关键逻辑\s*[:：]\s*([^\n\r]+)", text)
    if core_match:
        core_viewpoint = core_match.group(1).strip(" -*")

    scoring_rationale = ""
    rationale_match = re.search(r"评分依据\s*[:：]\s*([\s\S]+)", text)
    if rationale_match:
        scoring_rationale = " ".join(rationale_match.group(1).strip().split())[:1000]

    score_extracted = any(score is not None for score in dimension_scores.values()) or final_score is not None
    return {
        "dimension_scores": dimension_scores,
        "final_score": final_score,
        "core_viewpoint": core_viewpoint,
        "scoring_rationale": scoring_rationale,
        "score_extracted": score_extracted,
    }


def _is_rate_limit_error(error_text: str) -> bool:
    """识别429/限流类错误。"""
    txt = (error_text or "").lower()
    return (
        ("429" in txt)
        or ("rate_limit" in txt)
        or ("tokens limit for minute" in txt)
        or ("访问限制" in txt)
    )


def _run_dimension_agent(
    dimension: str,
    agent_name: str,
    theme_name: str,
    input_data: Dict[str, Any],
    model_params: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """执行单个维度Agent，统一输出为“观点+依据”结构。"""
    try:
        prompt_cfg = get_agent_prompt(agent_name)
    except Exception as exc:
        return {
            "dimension": dimension,
            "agent_name": agent_name,
            "success": False,
            "conclusion": "",
            "evidence": f"提示词加载失败: {exc}",
            "raw_text": "",
            "error_message": str(exc),
        }

    user_prompt = prompt_cfg["user_template"].format(
        theme_name=theme_name,
        input_data=json.dumps(input_data, ensure_ascii=False),
    )
    agent_result = run_agent(
        agent_name=agent_name,
        system_prompt=prompt_cfg["system"],
        user_prompt=user_prompt,
        model_params=model_params,
    )

    if not agent_result.get("success", False):
        return {
            "dimension": dimension,
            "agent_name": agent_name,
            "success": False,
            "conclusion": "",
            "evidence": f"Agent调用失败: {agent_result.get('error_message', '')}",
            "raw_text": "",
            "error_message": agent_result.get("error_message", ""),
        }

    output_text = agent_result.get("output_text", "")
    return {
        "dimension": dimension,
        "agent_name": agent_name,
        "success": True,
        "conclusion": output_text,
        "evidence": "依据来源于该维度Agent生成内容（raw_text）。",
        "raw_text": output_text,
        "error_message": "",
    }


def _run_analyst_agent(
    agent_name: str,
    theme_name: str,
    shared_input_payload: str,
    model_params: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """执行多空分析师Agent，确保输入一致。"""
    try:
        prompt_cfg = get_agent_prompt(agent_name)
    except Exception as exc:
        return {
            "agent_name": agent_name,
            "success": False,
            "conclusion": "",
            "raw_text": "",
            "input_payload": shared_input_payload,
            "error_message": f"提示词加载失败: {exc}",
        }

    user_prompt = prompt_cfg["user_template"].format(
        theme_name=theme_name,
        input_data=shared_input_payload,
    )
    agent_result = run_agent(
        agent_name=agent_name,
        system_prompt=prompt_cfg["system"],
        user_prompt=user_prompt,
        model_params=model_params,
    )

    if not agent_result.get("success", False):
        return {
            "agent_name": agent_name,
            "success": False,
            "conclusion": "",
            "raw_text": "",
            "input_payload": shared_input_payload,
            "error_message": f"Agent调用失败: {agent_result.get('error_message', '')}",
        }

    output_text = agent_result.get("output_text", "")
    return {
        "agent_name": agent_name,
        "success": True,
        "conclusion": output_text,
        "raw_text": output_text,
        "input_payload": shared_input_payload,
        "error_message": "",
    }


def _run_summary_agent(
    theme_name: str,
    dimension_opinions: Dict[str, Any],
    bullish_opinion: Dict[str, Any],
    bearish_opinion: Dict[str, Any],
    model_params: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """执行汇总Agent，生成最终综合结论。"""
    agent_name = "summary_agent"
    empty_scoring = _parse_summary_scoring("")
    try:
        prompt_cfg = get_agent_prompt(agent_name)
    except Exception as exc:
        return {
            "agent_name": agent_name,
            "success": False,
            "conclusion": "",
            "support_points": "",
            "risk_points": "",
            "raw_text": "",
            "dimension_scores": empty_scoring["dimension_scores"],
            "final_score": empty_scoring["final_score"],
            "core_viewpoint": empty_scoring["core_viewpoint"],
            "scoring_rationale": empty_scoring["scoring_rationale"],
            "score_extracted": empty_scoring["score_extracted"],
            "error_message": f"提示词加载失败: {exc}",
        }

    bullish_text = bullish_opinion.get("conclusion", "")
    bearish_text = bearish_opinion.get("conclusion", "")
    dimension_text = json.dumps(dimension_opinions, ensure_ascii=False)
    user_prompt = prompt_cfg["user_template"].format(
        theme_name=theme_name,
        dimension_opinions=dimension_text,
        bullish_opinion=bullish_text,
        bearish_opinion=bearish_text,
    )

    agent_result = run_agent(
        agent_name=agent_name,
        system_prompt=prompt_cfg["system"],
        user_prompt=user_prompt,
        model_params=model_params,
    )

    if not agent_result.get("success", False):
        agent_error = f"Agent调用失败: {agent_result.get('error_message', '')}"
        if _is_rate_limit_error(agent_error):
            degraded_text = "汇总Agent触发限流，已降级返回：请参考五维度与多空分析师结论。"
            return {
                "agent_name": agent_name,
                "success": True,
                "degraded": True,
                "conclusion": degraded_text,
                "support_points": "详见五维度与多头分析师结论。",
                "risk_points": "详见空头分析师结论。",
                "raw_text": degraded_text,
                "dimension_scores": empty_scoring["dimension_scores"],
                "final_score": empty_scoring["final_score"],
                "core_viewpoint": "汇总阶段限流降级，建议稍后重跑以获取完整评分。",
                "scoring_rationale": "触发429限流，汇总评分未生成。",
                "score_extracted": False,
                "error_message": agent_error,
            }

        return {
            "agent_name": agent_name,
            "success": False,
            "conclusion": "",
            "support_points": "",
            "risk_points": "",
            "raw_text": "",
            "dimension_scores": empty_scoring["dimension_scores"],
            "final_score": empty_scoring["final_score"],
            "core_viewpoint": empty_scoring["core_viewpoint"],
            "scoring_rationale": empty_scoring["scoring_rationale"],
            "score_extracted": empty_scoring["score_extracted"],
            "error_message": agent_error,
        }

    output_text = agent_result.get("output_text", "")
    parsed_scoring = _parse_summary_scoring(output_text)
    return {
        "agent_name": agent_name,
        "success": True,
        "conclusion": output_text,
        "support_points": "详见 raw_text 的综合支撑点描述。",
        "risk_points": "详见 raw_text 的综合风险点描述。",
        "raw_text": output_text,
        "dimension_scores": parsed_scoring["dimension_scores"],
        "final_score": parsed_scoring["final_score"],
        "core_viewpoint": parsed_scoring["core_viewpoint"],
        "scoring_rationale": parsed_scoring["scoring_rationale"],
        "score_extracted": parsed_scoring["score_extracted"],
        "error_message": "",
    }


def run_theme_opinion_pipeline(
    theme_name: str,
    sector_id: Optional[str] = None,
    sector_alias: Optional[str] = None,
    runtime_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """行业主题观点主流程：完成五维度、多空分析师与汇总Agent执行。"""
    pipeline_logs: List[Dict[str, Any]] = []
    pipeline_start = time.perf_counter()

    file_basename = os.path.splitext(os.path.basename(__file__))[0]
    logs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(logs_dir, exist_ok=True)

    raw_query_for_filename = (
        f"{str(theme_name).strip()} 行业 新闻 政策 监管 事件"
        if theme_name and str(theme_name).strip()
        else "invalid_query"
    )
    safe_query = re.sub(r'[\\/:*?"<>|\s]+', "_", raw_query_for_filename).strip("._")
    if not safe_query:
        safe_query = "invalid_query"
    safe_query = safe_query[:80]
    core_log_file_path = os.path.join(logs_dir, f"{safe_query}__{file_basename}.log")

    def append_core_log(node: str, content: str) -> None:
        try:
            ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            with open(core_log_file_path, "a", encoding="utf-8") as f:
                f.write(f"[{ts}] node={node} {content}\n")
        except Exception as log_exc:
            LOGGER.warning("核心节点文件日志写入失败: %s", log_exc)

    def add_stage_log(stage: str, success: bool, detail: str) -> None:
        pipeline_logs.append({"stage": stage, "success": success, "detail": detail})
        log_text = f"[{stage}] {detail}"
        if success:
            LOGGER.info(log_text)
        else:
            LOGGER.warning(log_text)
        append_core_log("stage", f"stage={stage}, success={success}, detail={detail}")

    def print_stage_elapsed(stage: str, start_time: float) -> None:
        elapsed = time.perf_counter() - start_time
        print(f"[步骤耗时] stage={stage}, elapsed={elapsed:.3f}s")
        append_core_log("elapsed", f"stage={stage}, elapsed={elapsed:.3f}s")

    def print_llm_output(stage: str, result: Dict[str, Any]) -> None:
        if result.get("success", False):
            llm_result = str(result.get("conclusion", ""))
            print(f"[大模型输出] stage={stage}, result={llm_result}")
            append_core_log(
                "llm_output",
                f"stage={stage}, success=True, result={llm_result.replace(chr(10), ' ')[:500]}",
            )
        else:
            llm_error = str(result.get("error_message", ""))
            print(f"[大模型输出] stage={stage}, error={llm_error}")
            append_core_log(
                "llm_output",
                f"stage={stage}, success=False, error={llm_error.replace(chr(10), ' ')[:500]}",
            )

    append_core_log("pipeline_start", f"theme={theme_name}, file={file_basename}, query={raw_query_for_filename}")

    if not theme_name or not str(theme_name).strip():
        add_stage_log("input_validation", False, "主题名称为空")
        print("[步骤耗时] stage=input_validation, elapsed=0.000s")
        append_core_log("pipeline_end", "success=False, reason=input_validation_failed")
        return {
            "success": False,
            "stage": "input_validation_failed",
            "theme_name": theme_name,
            "config": runtime_config or {},
            "dimension_inputs": {},
            "dimension_opinions": {},
            "bullish_opinion": {},
            "bearish_opinion": {},
            "final_summary": {},
            "pipeline_logs": pipeline_logs,
            "error_type": "invalid_input",
            "error_message": "theme_name 不能为空",
            "message": "输入校验失败：主题名称为空。",
        }

    try:
        config_start = time.perf_counter()
        config = runtime_config or get_runtime_config()
        model_params = config.get("model", {})
        add_stage_log("config_loaded", True, "配置加载完成")
        print_stage_elapsed("config_loaded", config_start)

        structured_start = time.perf_counter()
        try:
            if sector_id:
                # 使用真实数据
                structured_data = get_all_structured_data(
                    theme_name=theme_name,
                    sector_id=sector_id,
                    use_mock=False,
                    source_config=config.get("database", {})
                )
                add_stage_log("structured_data_loaded", True, f"四类结构化数据加载成功 (sector_id: {sector_id})")
            else:
                # 使用mock数据
                structured_data = get_all_structured_data(
                    theme_name=theme_name,
                    use_mock=True
                )
                add_stage_log("structured_data_loaded", True, "四类结构化数据加载成功 (mock数据)")
            print_stage_elapsed("structured_data_loaded", structured_start)
        except Exception as exc:
            add_stage_log("structured_data_loaded", False, f"结构化数据加载失败: {exc}")
            print_stage_elapsed("structured_data_loaded", structured_start)
            return {
                "success": False,
                "stage": "structured_data_failed",
                "theme_name": theme_name,
                "config": config,
                "dimension_inputs": {},
                "dimension_opinions": {},
                "bullish_opinion": {},
                "bearish_opinion": {},
                "final_summary": {},
                "pipeline_logs": pipeline_logs,
                "error_type": "structured_data_exception",
                "error_message": str(exc),
                "message": "结构化数据加载失败，流程终止。",
            }

        rag_start = time.perf_counter()
        rag_enabled = bool(config.get("flow", {}).get("enable_rag", True))
        if rag_enabled:
            news_policy_data = get_news_policy_rag_data(
                theme_name=theme_name,
                sector_id=sector_id,
                sector_alias=sector_alias,
                max_size=int(config.get("rag", {}).get("max_size", 10)),
            )
            if news_policy_data.get("success", False):
                add_stage_log("rag_loaded", True, "RAG执行完成")
            else:
                add_stage_log("rag_loaded", False, "RAG降级执行完成")
        else:
            news_policy_data = {
                "success": False,
                "degraded": True,
                "theme_name": theme_name,
                "chunks": [],
                "chunk_count": 0,
                "reason": "rag_disabled",
                "message": "RAG已被流程开关关闭。",
            }
            add_stage_log("rag_loaded", False, "RAG开关关闭，使用降级结果")
        print_stage_elapsed("rag_loaded", rag_start)

        dimension_inputs: Dict[str, Dict[str, Any]] = {
            "fundamental": structured_data.get("fundamental", {}),
            "technical": structured_data.get("technical", {}),
            "capital_market": structured_data.get("capital_market", {}),
            "fund_flow": structured_data.get("fund_flow", {}),
            "news_policy": news_policy_data,
        }

        dimension_opinions: Dict[str, Dict[str, Any]] = {}

        def run_dimension_task(dimension: str, agent_name: str) -> Dict[str, Any]:
            task_start = time.perf_counter()
            result = _run_dimension_agent(
                dimension=dimension,
                agent_name=agent_name,
                theme_name=theme_name,
                input_data=dimension_inputs.get(dimension, {}),
                model_params=model_params,
            )
            return {
                "dimension": dimension,
                "agent_name": agent_name,
                "result": result,
                "elapsed": time.perf_counter() - task_start,
            }

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(DIMENSION_AGENT_MAPPING)) as executor:
            dimension_future_map: Dict[concurrent.futures.Future, Any] = {}
            dimension_items = list(DIMENSION_AGENT_MAPPING.items())
            for index, (dimension, agent_name) in enumerate(dimension_items):
                if index > 0:
                    time.sleep(1.0)
                future = executor.submit(run_dimension_task, dimension, agent_name)
                dimension_future_map[future] = (dimension, agent_name)
                append_core_log(
                    "stagger_submit",
                    f"round=dimension, index={index}, stage=dimension_{dimension}, gap_seconds={1.0 if index > 0 else 0.0}",
                )

            dimension_parallel_results: Dict[str, Dict[str, Any]] = {}
            for future in concurrent.futures.as_completed(dimension_future_map):
                done_dimension, done_agent_name = dimension_future_map[future]
                try:
                    task_output = future.result()
                except Exception as exc:
                    task_output = {
                        "dimension": done_dimension,
                        "agent_name": done_agent_name,
                        "result": {
                            "dimension": done_dimension,
                            "agent_name": done_agent_name,
                            "success": False,
                            "conclusion": "",
                            "evidence": "",
                            "raw_text": "",
                            "error_message": f"并行执行异常: {exc}",
                        },
                        "elapsed": 0.0,
                    }
                dimension_parallel_results[done_dimension] = task_output

        for dimension, agent_name in DIMENSION_AGENT_MAPPING.items():
            stage_name = f"dimension_{dimension}"
            task_output = dimension_parallel_results.get(
                dimension,
                {
                    "result": {
                        "dimension": dimension,
                        "agent_name": agent_name,
                        "success": False,
                        "conclusion": "",
                        "evidence": "",
                        "raw_text": "",
                        "error_message": "并行结果缺失",
                    },
                    "elapsed": 0.0,
                },
            )
            dimension_result = task_output.get("result", {})
            task_elapsed = float(task_output.get("elapsed", 0.0))
            dimension_opinions[dimension] = dimension_result
            add_stage_log(
                stage_name,
                bool(dimension_result.get("success")),
                "维度Agent执行完成" if dimension_result.get("success") else dimension_result.get("error_message", "维度Agent失败"),
            )
            print(f"[步骤耗时] stage={stage_name}, elapsed={task_elapsed:.3f}s")
            print_llm_output(stage_name, dimension_result)

        analyst_shared_input_payload = json.dumps(dimension_opinions, ensure_ascii=False)

        def run_analyst_task(agent_name: str) -> Dict[str, Any]:
            task_start = time.perf_counter()
            result = _run_analyst_agent(
                agent_name=agent_name,
                theme_name=theme_name,
                shared_input_payload=analyst_shared_input_payload,
                model_params=model_params,
            )
            return {
                "agent_name": agent_name,
                "result": result,
                "elapsed": time.perf_counter() - task_start,
            }

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            analyst_future_map: Dict[concurrent.futures.Future, str] = {}
            analyst_agents = ["bullish_analyst_agent", "bearish_analyst_agent"]
            for index, analyst_agent_name in enumerate(analyst_agents):
                if index > 0:
                    time.sleep(1.0)
                future = executor.submit(run_analyst_task, analyst_agent_name)
                analyst_future_map[future] = analyst_agent_name
                append_core_log(
                    "stagger_submit",
                    f"round=analyst, index={index}, stage={analyst_agent_name}, gap_seconds={1.0 if index > 0 else 0.0}",
                )

            analyst_parallel_results: Dict[str, Dict[str, Any]] = {}
            for future in concurrent.futures.as_completed(analyst_future_map):
                done_agent_name = analyst_future_map[future]
                try:
                    task_output = future.result()
                except Exception as exc:
                    task_output = {
                        "agent_name": done_agent_name,
                        "result": {
                            "agent_name": done_agent_name,
                            "success": False,
                            "conclusion": "",
                            "raw_text": "",
                            "input_payload": analyst_shared_input_payload,
                            "error_message": f"并行执行异常: {exc}",
                        },
                        "elapsed": 0.0,
                    }
                analyst_parallel_results[done_agent_name] = task_output

        bullish_task = analyst_parallel_results.get(
            "bullish_analyst_agent",
            {
                "result": {
                    "agent_name": "bullish_analyst_agent",
                    "success": False,
                    "conclusion": "",
                    "raw_text": "",
                    "input_payload": analyst_shared_input_payload,
                    "error_message": "并行结果缺失",
                },
                "elapsed": 0.0,
            },
        )
        bullish_opinion = bullish_task.get("result", {})
        bullish_elapsed = float(bullish_task.get("elapsed", 0.0))
        add_stage_log(
            "bullish_analyst",
            bool(bullish_opinion.get("success")),
            "多头分析师执行完成" if bullish_opinion.get("success") else bullish_opinion.get("error_message", "多头分析师失败"),
        )
        print(f"[步骤耗时] stage=bullish_analyst, elapsed={bullish_elapsed:.3f}s")
        print_llm_output("bullish_analyst", bullish_opinion)

        bearish_task = analyst_parallel_results.get(
            "bearish_analyst_agent",
            {
                "result": {
                    "agent_name": "bearish_analyst_agent",
                    "success": False,
                    "conclusion": "",
                    "raw_text": "",
                    "input_payload": analyst_shared_input_payload,
                    "error_message": "并行结果缺失",
                },
                "elapsed": 0.0,
            },
        )
        bearish_opinion = bearish_task.get("result", {})
        bearish_elapsed = float(bearish_task.get("elapsed", 0.0))
        add_stage_log(
            "bearish_analyst",
            bool(bearish_opinion.get("success")),
            "空头分析师执行完成" if bearish_opinion.get("success") else bearish_opinion.get("error_message", "空头分析师失败"),
        )
        print(f"[步骤耗时] stage=bearish_analyst, elapsed={bearish_elapsed:.3f}s")
        print_llm_output("bearish_analyst", bearish_opinion)

        summary_start = time.perf_counter()
        final_summary = _run_summary_agent(
            theme_name=theme_name,
            dimension_opinions=dimension_opinions,
            bullish_opinion=bullish_opinion,
            bearish_opinion=bearish_opinion,
            model_params=model_params,
        )
        add_stage_log(
            "summary_agent",
            bool(final_summary.get("success")),
            "汇总Agent执行完成" if final_summary.get("success") else final_summary.get("error_message", "汇总Agent失败"),
        )
        print_stage_elapsed("summary_agent", summary_start)
        print_llm_output("summary_agent", final_summary)

        print_stage_elapsed("pipeline_total", pipeline_start)

        dimension_success_count = sum(1 for v in dimension_opinions.values() if v.get("success"))
        analyst_success_count = int(bool(bullish_opinion.get("success"))) + int(bool(bearish_opinion.get("success")))
        summary_success = bool(final_summary.get("success"))
        append_core_log(
            "pipeline_end",
            f"success=True, dimension_success_count={dimension_success_count}, analyst_success_count={analyst_success_count}, summary_success={summary_success}",
        )

        return {
            "success": (dimension_success_count > 0) and (analyst_success_count > 0) and summary_success,
            "stage": "summary_agent_completed",
            "theme_name": theme_name,
            "config": config,
            "dimension_inputs": dimension_inputs,
            "dimension_opinions": dimension_opinions,
            "bullish_opinion": bullish_opinion,
            "bearish_opinion": bearish_opinion,
            "final_summary": final_summary,
            "pipeline_logs": pipeline_logs,
            "error_type": "",
            "error_message": "",
            "message": (
                f"五维度完成 {dimension_success_count}/{len(DIMENSION_AGENT_MAPPING)}，"
                f"多空分析师完成 {analyst_success_count}/2，"
                f"汇总Agent完成 {1 if summary_success else 0}/1。"
            ),
        }
    except Exception as exc:
        add_stage_log("pipeline_exception", False, f"全链路异常: {exc}")
        print_stage_elapsed("pipeline_total", pipeline_start)
        append_core_log("pipeline_end", f"success=False, reason=pipeline_exception, error={str(exc).replace(chr(10), ' ')[:500]}")
        return {
            "success": False,
            "stage": "pipeline_exception",
            "theme_name": theme_name,
            "config": runtime_config or {},
            "dimension_inputs": {},
            "dimension_opinions": {},
            "bullish_opinion": {},
            "bearish_opinion": {},
            "final_summary": {},
            "pipeline_logs": pipeline_logs,
            "error_type": "pipeline_exception",
            "error_message": str(exc),
            "message": "全链路执行出现异常，已返回结构化错误信息。",
        }