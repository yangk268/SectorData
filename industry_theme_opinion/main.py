#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""行业主题观点项目入口"""

import argparse
import json
import re
import os
import sys
from typing import Any, Dict, Optional, List
import db_query as db
import time
from datetime import datetime,timedelta
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

if __package__ is None or __package__ == "":
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

from industry_theme_opinion.formatters import format_pipeline_output
from industry_theme_opinion.orchestrator import run_theme_opinion_pipeline


def generate_theme_opinion(
    theme_name: str,
    sector_id: Optional[str] = None,
    sector_alias: Optional[str] = None,
    runtime_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """供外部模块导入调用的统一入口。"""
    if not theme_name or not str(theme_name).strip():
        return format_pipeline_output(
            {
                "success": False,
                "stage": "input_validation_failed",
                "theme_name": theme_name,
                "sector_id": sector_id,
                "dimension_opinions": {},
                "bullish_opinion": {},
                "bearish_opinion": {},
                "final_summary": {},
                "error_type": "invalid_input",
                "error_message": "theme_name 不能为空",
                "message": "输入校验失败：请提供有效主题名称。",
            }
        )

    raw_result = run_theme_opinion_pipeline(
        theme_name=theme_name,
        sector_id=sector_id,
        sector_alias=sector_alias,
        runtime_config=runtime_config,
    )
    return format_pipeline_output(raw_result)


def main() -> None:
    """CLI入口：接收主题并输出结果。"""
    parser = argparse.ArgumentParser(description="行业主题观点生成")
    parser.add_argument("--theme", type=str, default="新能源", help="主题板块名称")
    parser.add_argument("--sector-id", type=str, help="板块ID，如012433.SH")
    parser.add_argument("--dry-run", action="store_true", help="启用dry_run，跳过真实LLM调用")
    args = parser.parse_args()

    runtime_config = None
    if args.dry_run:
        runtime_config = {
            "model": {"model": "DeepSeek-R1-0528", "dry_run": True},
            "rag": {"max_size": 5, "lookback_days": 30, "is_gen": False, "model_name": "qwen3-30b-a3b-instruct-2507"},
            "flow": {"enable_rag": True, "fail_fast": False, "debug": True},
        }

    result = generate_theme_opinion(args.theme, sector_id=args.sector_id, runtime_config=runtime_config)
    print(
        f"[流程结果] success={result.get('success', False)}, "
        f"stage={result.get('stage', '')}, "
        f"message={result.get('message', '')}"
    )

def get_all_sector_info():
    sql =f'''
    SELECT *
    FROM ktrdata_sector_basic_info t
    WHERE t.dt = (
        SELECT MAX(dt)
        FROM ktrdata_sector_basic_info
        WHERE dt < CURRENT_DATE
    )
    AND (
        (sector_type_name = '行业' AND parent_sector_name IN ('周期', '科技', '消费', '金融', '制造', '医药', '基础设施与地产'))
        OR sector_type_name = '风格'
    )
    '''
    all_sector_df = db.query_ktr_db(sql)
    return all_sector_df

EXPECTED_DIMENSIONS = ["fundamental", "technical", "capital_market", "fund_flow", "news_policy"]


def detect_missing_dimensions(result: Dict[str, Any]) -> List[str]:
    """识别未取到数据的维度。"""
    dimension_inputs = result.get("dimension_inputs", {}) or {}
    missing_dimensions: List[str] = []

    for dim in EXPECTED_DIMENSIONS:
        dim_data = dimension_inputs.get(dim)
        if not isinstance(dim_data, dict) or not dim_data:
            missing_dimensions.append(dim)
            continue

        if dim == "news_policy":
            chunk_count = int(dim_data.get("chunk_count", 0) or 0)
            if (not dim_data.get("success", False)) or chunk_count == 0:
                missing_dimensions.append(dim)
            continue

        if bool(dim_data.get("error")) or dim_data.get("success") is False:
            missing_dimensions.append(dim)

    return missing_dimensions


def collect_sector_scores(all_sector_display_id: List[str], all_sector_list: List[str], all_sector_name: List[str], all_sector_aliases: List[str], max_workers: int = 10) -> List[Dict[str, Any]]:
    """为所有板块收集评分信息"""
    sector_scores = []
    
    # 使用并发处理，仅对LLM调用使用并发
    def process_single_sector(args):
        i, display_id = args
        sector_id = all_sector_list[i]
        theme_name = all_sector_name[i]
        sector_alias = all_sector_aliases[i]
        
        start_time = time.time()
        print(f"开始执行：{theme_name}-{sector_id}-{sector_alias}")
        
        try:
            result = generate_theme_opinion(theme_name, sector_id=sector_id, sector_alias=sector_alias)
            # 提取评分信息
            final_summary = result.get("final_summary", {})
            dimension_scores = final_summary.get("dimension_scores", {})
            final_score = final_summary.get("final_score")
            core_viewpoint = final_summary.get("core_viewpoint", "")
            summary_text = str(result.get("final_summary_text") or final_summary.get("conclusion") or final_summary.get("raw_text") or "")
            dimension_inputs = result.get("dimension_inputs", {}) or {}
            missing_data_dimensions = detect_missing_dimensions(result)
            
            # 记录板块评分信息
            sector_score_info = {
                "sector_display_id": display_id,
                "sector_id": sector_id,
                "theme_name": theme_name,
                "success": result.get("success", False),
                "final_score": final_score,
                "dimension_scores": dimension_scores,
                "core_viewpoint": core_viewpoint,
                "summary_text": summary_text,
                "missing_data_dimensions": missing_data_dimensions,
                "message": result.get("message", "")
            }
            
            # 打印当前板块评分
            if final_score is not None:
                print(f"板块 {theme_name} ({sector_id}) 评分: {final_score}")
            else:
                print(f"板块 {theme_name} ({sector_id}) 评分: 未获取到评分")

            if missing_data_dimensions:
                print(f"未取到数据维度: {', '.join(missing_data_dimensions)}")
            else:
                print("未取到数据维度: 无（全部维度均有数据）")

            print("5个维度获取数据如下：")
            for dim in EXPECTED_DIMENSIONS:
                dim_data = dimension_inputs.get(dim, {})
                try:
                    dim_text = json.dumps(dim_data, ensure_ascii=False, default=str)
                except Exception:
                    dim_text = str(dim_data)
                print(f"  [{dim}] {dim_text}")
                
        except Exception as e:
            print(f"处理板块 {theme_name} ({sector_id}) 时出错: {str(e)}")
            sector_score_info = {
                "sector_display_id": display_id,
                "sector_id": sector_id,
                "theme_name": theme_name,
                "success": False,
                "final_score": None,
                "dimension_scores": {},
                "core_viewpoint": "",
                "missing_data_dimensions": EXPECTED_DIMENSIONS.copy(),
                "message": f"处理异常: {str(e)}"
            }
        
        end_time = time.time()
        total_time = end_time - start_time
        print(f"总耗时：{total_time:.2f}秒")
        print("-" * 50)
        
        return sector_score_info
    
    # 使用并发处理
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # 创建任务
        tasks = [(i, display_id) for i, display_id in enumerate(all_sector_display_id)]
        
        # 使用tqdm显示进度
        futures = [executor.submit(process_single_sector, task) for task in tasks]
        
        # 收集结果并显示进度
        for future in tqdm(as_completed(futures), total=len(futures), desc="处理板块进度"):
            try:
                sector_score_info = future.result()
                sector_scores.append(sector_score_info)
            except Exception as e:
                print(f"获取并发任务结果时出错: {str(e)}")
                # 添加一个空的失败记录
                sector_scores.append({
                    "sector_display_id": "unknown",
                    "sector_id": "unknown",
                    "theme_name": "unknown",
                    "success": False,
                    "final_score": None,
                    "dimension_scores": {},
                    "core_viewpoint": "",
                    "missing_data_dimensions": EXPECTED_DIMENSIONS.copy(),
                    "message": f"并发任务异常: {str(e)}"
                })
    
    return sector_scores

def calculate_score_statistics(sector_scores: List[Dict[str, Any]]) -> Dict[str, Any]:
    """计算评分统计信息"""
    # 筛选出有评分的板块
    valid_scores = [s["final_score"] for s in sector_scores if s["final_score"] is not None]
    
    if not valid_scores:
        return {
            "total_sectors": len(sector_scores),
            "valid_scores_count": 0,
            "average_score": None,
            "max_score": None,
            "min_score": None,
            "score_distribution": {}
        }
    
    # 计算统计信息
    avg_score = sum(valid_scores) / len(valid_scores)
    max_score = max(valid_scores)
    min_score = min(valid_scores)
    
    # 计算分数分布
    score_ranges = {
        "90-100": len([s for s in valid_scores if 90 <= s <= 100]),
        "80-89": len([s for s in valid_scores if 80 <= s < 90]),
        "70-79": len([s for s in valid_scores if 70 <= s < 80]),
        "60-69": len([s for s in valid_scores if 60 <= s < 70]),
        "0-59": len([s for s in valid_scores if 0 <= s < 60])
    }
    
    return {
        "total_sectors": len(sector_scores),
        "valid_scores_count": len(valid_scores),
        "average_score": round(avg_score, 2),
        "max_score": max_score,
        "min_score": min_score,
        "score_distribution": score_ranges
    }

def save_scores_to_file(sector_scores: List[Dict[str, Any]], statistics: Dict[str, Any]):
    """将评分结果保存到文件"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"sector_scores_{timestamp}.json"
    
    output_data = {
        "timestamp": timestamp,
        "statistics": statistics,
        "sector_scores": sector_scores
    }
    
    try:
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)
        print(f"评分结果已保存到: {filename}")
        return filename
    except Exception as e:
        print(f"保存评分结果时出错: {str(e)}")
        return None

def _safe_int(value: Any) -> Optional[int]:
    try:
        if value is None or value == "":
            return None
        return int(value)
    except Exception:
        return None


def _extract_section(text: str, start_pattern: str, end_pattern: Optional[str] = None) -> str:
    if not text:
        return ""
    flags = re.IGNORECASE | re.MULTILINE
    start_match = re.search(start_pattern, text, flags=flags)
    if not start_match:
        return ""
    start_idx = start_match.start()
    if end_pattern:
        end_match = re.search(end_pattern, text[start_match.end():], flags=flags)
        if end_match:
            end_idx = start_match.end() + end_match.start()
            return text[start_idx:end_idx]
    return text[start_idx:]


def _locate_structured_summary_block(text: str) -> str:
    """定位最后一个完整的"1~4"结构化结论块。"""
    if not text:
        return ""
    start_matches = list(re.finditer(r"(?im)^\s*\**1\.\s*核心观点", text))
    if not start_matches:
        return text

    for m in reversed(start_matches):
        candidate = text[m.start():]
        has_2 = re.search(r"(?im)^\s*\**2\.\s*五维度评分", candidate) is not None
        has_3 = re.search(r"(?im)^\s*\**3\.\s*五维度核心观点", candidate) is not None
        has_4 = re.search(r"(?im)^\s*\**4\.\s*最终得分", candidate) is not None
        if has_2 and has_3 and has_4:
            return candidate
    return text[start_matches[-1].start():]


def _parse_summary_text(summary_text: str) -> Dict[str, Any]:
    """
    仅解析汇总Agent最终文本格式：
    1. 核心观点
    2. 五维度评分
    3. 五维度核心观点
    4. 最终得分
    """
    text = (summary_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    text = _locate_structured_summary_block(text)

    result = {
        "core_viewpoint": "",
        "scores": {
            "fundamental": None,
            "technical": None,
            "capital_market": None,
            "fund_flow": None,
            "news_policy": None,
            "final": None,
        },
        "dimension_views": {
            "fundamental": "",
            "technical": "",
            "capital_market": "",
            "fund_flow": "",
            "news_policy": "",
        },
    }

    m_core = re.search(
        r"(?is)^\s*\**1\.\s*核心观点[^\n：:]*[：:]\s*([\s\S]*?)(?=^\s*\**2\.\s*五维度评分)",
        text,
        flags=re.MULTILINE,
    )
    if m_core:
        result["core_viewpoint"] = " ".join(m_core.group(1).strip().split()).strip("* ")

    section_score = _extract_section(
        text,
        r"(?im)^\s*\**2\.\s*五维度评分",
        r"(?im)^\s*\**3\.\s*五维度核心观点",
    )
    for dim in ["fundamental", "technical", "capital_market", "fund_flow", "news_policy"]:
        m = re.search(
            rf"(?im)^\s*-\s*{dim}\s*:\s*(-?\d+)\s*$",
            section_score,
        )
        if m:
            result["scores"][dim] = _safe_int(m.group(1))

    section_views = _extract_section(
        text,
        r"(?im)^\s*\**3\.\s*五维度核心观点",
        r"(?im)^\s*\**4\.\s*最终得分",
    )
    current_dim: Optional[str] = None
    for raw_line in section_views.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        dim_match = re.match(
            r"(?i)^-\s*(fundamental|technical|capital_market|fund_flow|news_policy)\s*:\s*(.*)$",
            line,
        )
        if dim_match:
            current_dim = dim_match.group(1).lower()
            result["dimension_views"][current_dim] = dim_match.group(2).strip()
            continue

        if current_dim and not re.match(r"^\s*\d+\.", line):
            merged = f"{result['dimension_views'][current_dim]} {line}".strip()
            result["dimension_views"][current_dim] = merged

    m_final = re.search(
        r"(?im)^\s*\**4\.\s*最终得分\s*[：:]\s*(-?\d+)\s*$",
        text,
    )
    if m_final:
        result["scores"]["final"] = _safe_int(m_final.group(1))

    return result


def insert_results_to_database(sector_scores: List[Dict[str, Any]], all_sector_df: pd.DataFrame) -> bool:
    """将板块评分结果插入到ktrdata_sector_comprehensive_analysis表中（仅入库最终结论格式内容）"""
    from datetime import datetime
    import db_query as db

    insert_data: List[Dict[str, Any]] = []

    for score_info in sector_scores:
        sector_id = score_info.get("sector_id", "")
        matched_df = all_sector_df[all_sector_df["index_full_code"] == sector_id]
        if matched_df.empty:
            continue
        sector_row = matched_df.iloc[0]

        summary_text = str(score_info.get("summary_text") or "")
        parsed = _parse_summary_text(summary_text)

        raw_dimension_scores = score_info.get("dimension_scores", {}) or {}
        fundamental_score = parsed["scores"]["fundamental"]
        technical_score = parsed["scores"]["technical"]
        capital_market_score = parsed["scores"]["capital_market"]
        fund_flow_score = parsed["scores"]["fund_flow"]
        news_policy_score = parsed["scores"]["news_policy"]
        final_score = parsed["scores"]["final"]

        if fundamental_score is None:
            fundamental_score = _safe_int(raw_dimension_scores.get("fundamental"))
        if technical_score is None:
            technical_score = _safe_int(raw_dimension_scores.get("technical"))
        if capital_market_score is None:
            capital_market_score = _safe_int(raw_dimension_scores.get("capital_market"))
        if fund_flow_score is None:
            fund_flow_score = _safe_int(raw_dimension_scores.get("fund_flow"))
        if news_policy_score is None:
            news_policy_score = _safe_int(raw_dimension_scores.get("news_policy"))
        if final_score is None:
            final_score = _safe_int(score_info.get("final_score"))

        core_viewpoint = parsed["core_viewpoint"] or str(score_info.get("core_viewpoint") or "")

        record = {
            "index_full_code": sector_id,
            "display_name": sector_row.get("display_name", ""),
            "sector_type_name": sector_row.get("sector_type_name", ""),
            "technical_analysis_summary": parsed["dimension_views"]["technical"][:1000],
            "technical_score": technical_score,
            "fundamental_analysis_summary": parsed["dimension_views"]["fundamental"][:1000],
            "fundamental_score": fundamental_score,
            "capital_markets_outlook_summary": parsed["dimension_views"]["capital_market"][:1000],
            "capital_markets_outlook_score": capital_market_score,
            "liquidity_summary": parsed["dimension_views"]["fund_flow"][:1000],
            "liquidity_score": fund_flow_score,
            "news_policy_sentiment_summary": parsed["dimension_views"]["news_policy"][:1000],
            "news_policy_sentiment_score": news_policy_score,
            "comprehensive_analysis": core_viewpoint[:1000],
            "composite_score": final_score,
            "relative_sector_ranking": None,
            "dt": (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        insert_data.append(record)

    # 在每个sector_type_name内按综合分降序排名
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for item in insert_data:
        grouped.setdefault(str(item.get("sector_type_name", "")), []).append(item)

    for _, group_items in grouped.items():
        valid_items = [x for x in group_items if x.get("composite_score") is not None]
        valid_items.sort(key=lambda x: (-int(x["composite_score"]), str(x.get("index_full_code", ""))))
        for idx, item in enumerate(valid_items, start=1):
            item["relative_sector_ranking"] = idx

    # 入库前打印最终payload（只包含目标字段）
    print("即将入库的最终结果：")
    for item in insert_data:
        print(json.dumps(item, ensure_ascii=False, default=str))

    sql = """
    INSERT INTO ktrdata_sector_comprehensive_analysis (
        index_full_code, display_name, sector_type_name,
        technical_analysis_summary, technical_score,
        fundamental_analysis_summary, fundamental_score,
        capital_markets_outlook_summary, capital_markets_outlook_score,
        liquidity_summary, liquidity_score,
        news_policy_sentiment_summary, news_policy_sentiment_score,
        comprehensive_analysis, composite_score,
        relative_sector_ranking, dt
    ) VALUES (
        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
    )
    """

    params_list = []
    for record in insert_data:
        params_list.append(
            (
                record["index_full_code"],
                record["display_name"],
                record["sector_type_name"],
                record["technical_analysis_summary"],
                record["technical_score"],
                record["fundamental_analysis_summary"],
                record["fundamental_score"],
                record["capital_markets_outlook_summary"],
                record["capital_markets_outlook_score"],
                record["liquidity_summary"],
                record["liquidity_score"],
                record["news_policy_sentiment_summary"],
                record["news_policy_sentiment_score"],
                record["comprehensive_analysis"],
                record["composite_score"],
                record["relative_sector_ranking"],
                record["dt"],
            )
        )

    success = db.insert_ktr_db_batch(sql, params_list)
    if success:
        print(f"成功插入 {len(params_list)} 条记录到 ktrdata_sector_comprehensive_analysis 表")
    else:
        print("插入数据到 ktrdata_sector_comprehensive_analysis 表失败")
    return success

if __name__ == "__main__":
    ### 获取所有的板块数据
    all_sector_df = get_all_sector_info()
    all_sector_display_id = all_sector_df["sector_display_id"].tolist()
    all_sector_list = all_sector_df["index_full_code"].tolist()
    all_sector_name = all_sector_df["display_name"].tolist()
    all_sector_aliases = all_sector_df["sector_alias"].tolist()

    # 仅执行前3个板块（按你当前需求）
    run_limit = 36
    all_sector_display_id = all_sector_display_id[:run_limit]
    all_sector_list = all_sector_list[:run_limit]
    all_sector_name = all_sector_name[:run_limit]
    all_sector_aliases = all_sector_aliases[:run_limit]
    
    print(f"开始处理前 {len(all_sector_display_id)} 个板块...")
    print("=" * 60)
    
    # 收集板块评分（使用并发处理）
    sector_scores = collect_sector_scores(all_sector_display_id, all_sector_list, all_sector_name, all_sector_aliases, max_workers=3)

    
    # 计算统计信息
    statistics = calculate_score_statistics(sector_scores)
    
    # 打印统计信息
    print("\n" + "=" * 60)
    print("评分统计信息:")
    print(f"总板块数: {statistics['total_sectors']}")
    print(f"有效评分板块数: {statistics['valid_scores_count']}")
    if statistics['average_score'] is not None:
        print(f"平均评分: {statistics['average_score']}")
        print(f"最高评分: {statistics['max_score']}")
        print(f"最低评分: {statistics['min_score']}")
        print("评分分布:")
        for range_name, count in statistics['score_distribution'].items():
            print(f"  {range_name}: {count} 个板块")
    
    # 保存结果到文件
    save_scores_to_file(sector_scores, statistics)
    
    # 将结果插入到数据库
    insert_results_to_database(sector_scores, all_sector_df)
    
    # main()