#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按板块结果拉取基金与指数重合度Top20%数据"""

import argparse
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any, List, Optional
import time
import pandas as pd
from tqdm import tqdm

if __package__ is None or __package__ == "":
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

from scripts.db_query import insert_ktr_db_batch, query_dw, query_ktr_db, query_ths_db
from industry_theme_opinion.agent_runner import run_agent


def get_prev_date_str(offset_days: int = 1) -> str:
    return (datetime.now() - timedelta(days=offset_days)).strftime("%Y-%m-%d")


def get_index_codes_from_sector_analysis(dt: str) -> List[str]:
    sql = f"""
    SELECT DISTINCT index_full_code
    FROM ktrdata_sector_comprehensive_analysis
    WHERE dt = '{dt}'
      AND index_full_code IS NOT NULL
      AND index_full_code <> ''
      AND display_name not like '%申万%'
    ORDER BY index_full_code
    """
    df = query_ktr_db(sql)
    if df.empty or "index_full_code" not in df.columns:
        return []
    return sorted({str(x).strip() for x in df["index_full_code"].dropna().tolist() if str(x).strip()})


def build_dw_sql(dt: str, index_code: str, select_mode: str = "top5") -> str:
    safe_code = index_code.replace("'", "''")
    mode = (select_mode or "top5").strip().lower()
    if mode == "top5":
        top_filter = "rn <= 5"
    elif mode == "top20pct":
        top_filter = "rn <= CEIL(total_count * 0.2)"
    else:
        raise ValueError("select_mode 仅支持 top20pct 或 top5")

    return f"""
    WITH latest_dt AS (
        -- 步骤1：获取该表在当前条件下的最大日期
        SELECT MAX(dt) AS max_dt
        FROM dmc_ll.dmc_jdt_dmcll_all_fund_index_overlap_analysis_with_white_list_a_det_d
        WHERE index_code = '{safe_code}'
        AND is_exchange = 0
    ),
    ranked_data AS (
        SELECT
            a.*,
            ROW_NUMBER() OVER (PARTITION BY index_code ORDER BY similarity DESC) AS rn,
            COUNT(*) OVER (PARTITION BY index_code) AS total_count
        FROM dmc_ll.dmc_jdt_dmcll_all_fund_index_overlap_analysis_with_white_list_a_det_d a
        -- 步骤2：关联获取最大日期的子查询
        CROSS JOIN latest_dt ld
        WHERE a.dt = ld.max_dt  -- 使用动态获取的最大日期
        AND a.index_code = '{safe_code}'
        AND a.is_exchange = 0
    )
    SELECT
        *,
        ROUND(rn * 100.0 / total_count, 2) AS percentile_rank
    FROM ranked_data
    WHERE {top_filter}
    ORDER BY index_code, similarity DESC
    """


def _chunk_list(values: List[str], chunk_size: int) -> List[List[str]]:
    if chunk_size <= 0:
        chunk_size = 5000
    return [values[i:i + chunk_size] for i in range(0, len(values), chunk_size)]


def _build_fund_basic_info_sql(dt: str, fund_codes: List[str]) -> str:
    escaped_codes = ["'" + code.replace("'", "''") + "'" for code in fund_codes]
    code_list = ",".join(escaped_codes)
    return f"""
    SELECT
        fund_code,
        fund_sht_name,
        fund_status_code,
        fund_type_code,
        purch_min_amt,
        purch_max_amt
    FROM idm.idm_f01_fin_fund_basic_info_s_d
    WHERE dt = '{dt}'
      AND fund_code IN ({code_list})
    """


def _query_fund_basic_info_by_chunk(dt: str, fund_codes: List[str], chunk_size: int = 5000) -> pd.DataFrame:
    unique_codes = sorted({str(x).strip() for x in fund_codes if str(x).strip()})
    if not unique_codes:
        return pd.DataFrame()

    all_parts: List[pd.DataFrame] = []
    code_chunks = _chunk_list(unique_codes, chunk_size)
    
    # 使用tqdm显示进度
    for idx, chunk in enumerate(tqdm(code_chunks, desc="查询基金基础信息", unit="批次"), start=1):
        part = query_dw(_build_fund_basic_info_sql(dt, chunk))
        if part.empty:
            continue
        all_parts.append(part)

    if not all_parts:
        return pd.DataFrame()

    merged = pd.concat(all_parts, ignore_index=True)
    if "fund_code" in merged.columns:
        merged = merged.drop_duplicates(subset=["fund_code"], keep="first")
    return merged


def _build_fund_sec_cls_sql(dt: str, fund_codes: List[str]) -> str:
    escaped_codes = ["'" + code.replace("'", "''") + "'" for code in fund_codes]
    code_list = ",".join(escaped_codes)
    return f"""
    SELECT
        fund_code,
        sec_cls_name
    FROM idm_tmp.idm_f01_fin_fund_multi_lvl_cls_s_d_20240108
    WHERE dt = '{dt}'
      AND fund_code IN ({code_list})
    """


def _query_fund_sec_cls_by_chunk(dt: str, fund_codes: List[str], chunk_size: int = 5000) -> pd.DataFrame:
    unique_codes = sorted({str(x).strip() for x in fund_codes if str(x).strip()})
    if not unique_codes:
        return pd.DataFrame()

    all_parts: List[pd.DataFrame] = []
    code_chunks = _chunk_list(unique_codes, chunk_size)
    
    # 使用tqdm显示进度
    for idx, chunk in enumerate(tqdm(code_chunks, desc="查询基金二级分类", unit="批次"), start=1):
        part = query_dw(_build_fund_sec_cls_sql(dt, chunk))
        if part.empty:
            continue
        all_parts.append(part)

    if not all_parts:
        return pd.DataFrame()

    merged = pd.concat(all_parts, ignore_index=True)
    if "fund_code" in merged.columns:
        merged = merged.drop_duplicates(subset=["fund_code"], keep="first")
    return merged


def _build_ths_in_clause(codes: List[str]) -> str:
    escaped_codes = ["'" + code.replace("'", "''") + "'" for code in codes]
    return ",".join(escaped_codes)


def _query_fund_nav_history_by_thscode(codes: List[str], end_dt: pd.Timestamp, lookback_days: int = 140) -> pd.DataFrame:
    if not codes:
        return pd.DataFrame()
    start_dt = (end_dt - timedelta(days=lookback_days)).strftime("%Y-%m-%d 00:00:00")
    end_dt_str = end_dt.strftime("%Y-%m-%d 00:00:00")
    sql = f"""
    SELECT
        b.thscode,
        a.ed,
        a.accum_nv,
        a.unit_nv,
        a.fund_adjust_nv,
        a.adjust_nv
    FROM fund_net_value a
    LEFT JOIN sec_basic_info b
      ON a.fund_code = b.sec_issuer_id
    WHERE b.thscode IN ({_build_ths_in_clause(codes)})
      AND a.ed >= '{start_dt}'
      AND a.ed <= '{end_dt_str}'
    ORDER BY b.thscode, a.ed
    """
    return query_ths_db(sql)


def _query_index_quote_history_by_thscode(codes: List[str], end_dt: pd.Timestamp, lookback_days: int = 140) -> pd.DataFrame:
    if not codes:
        return pd.DataFrame()
    start_dt = (end_dt - timedelta(days=lookback_days)).strftime("%Y-%m-%d 00:00:00")
    end_dt_str = end_dt.strftime("%Y-%m-%d 00:00:00")
    sql = f"""
    SELECT
        b.thscode,
        a.td_date,
        a.latest_index,
        a.last_close
    FROM index_daily_quotation a
    LEFT JOIN sec_basic_info b
      ON a.sec_id = b.sec_id
    WHERE b.thscode IN ({_build_ths_in_clause(codes)})
      AND a.td_date >= '{start_dt}'
      AND a.td_date <= '{end_dt_str}'
    ORDER BY b.thscode, a.td_date
    """
    return query_ths_db(sql)


def _pick_value_column(df: pd.DataFrame, candidates: List[str]) -> Optional[str]:
    for col in candidates:
        if col in df.columns:
            return col
    return None


def _calc_3m_change_map(
    hist_df: pd.DataFrame,
    code_col: str,
    date_col: str,
    value_col: str,
    end_dt: pd.Timestamp,
) -> dict:
    if hist_df.empty:
        return {}
    work_df = hist_df.copy()
    work_df[date_col] = pd.to_datetime(work_df[date_col], errors="coerce")
    work_df[value_col] = pd.to_numeric(work_df[value_col], errors="coerce")
    work_df = work_df.dropna(subset=[code_col, date_col, value_col])
    if work_df.empty:
        return {}

    work_df = work_df.sort_values([code_col, date_col]).drop_duplicates([code_col, date_col], keep="last")
    start_target = end_dt - pd.DateOffset(months=3)
    result = {}

    for code, part in work_df.groupby(code_col):
        part = part.sort_values(date_col)
        end_part = part[part[date_col] <= end_dt]
        if end_part.empty:
            continue
        end_row = end_part.iloc[-1]

        start_part = part[part[date_col] <= start_target]
        if not start_part.empty:
            start_row = start_part.iloc[-1]
        else:
            after_part = part[part[date_col] >= start_target]
            if after_part.empty:
                continue
            start_row = after_part.iloc[0]

        start_val = start_row[value_col]
        end_val = end_row[value_col]
        if pd.isna(start_val) or pd.isna(end_val) or float(start_val) == 0:
            continue

        result[str(code).strip()] = float(end_val) / float(start_val) - 1.0

    return result


def _query_fund_returns_chunk(chunk: List[str], end_dt: pd.Timestamp) -> dict:
    """查询基金收益率数据"""
    hist_df = _query_fund_nav_history_by_thscode(chunk, end_dt=end_dt)
    if hist_df.empty:
        return {}
    
    value_col = _pick_value_column(hist_df, ["accum_nv", "unit_nv", "fund_adjust_nv", "adjust_nv"])
    if not value_col:
        return {}
    
    return _calc_3m_change_map(hist_df, "thscode", "ed", value_col, end_dt)


def _query_index_returns_chunk(chunk: List[str], end_dt: pd.Timestamp) -> dict:
    """查询指数收益率数据"""
    hist_df = _query_index_quote_history_by_thscode(chunk, end_dt=end_dt)
    if hist_df.empty:
        return {}
    
    value_col = _pick_value_column(hist_df, ["latest_index", "last_close"])
    if not value_col:
        return {}
    
    return _calc_3m_change_map(hist_df, "thscode", "td_date", value_col, end_dt)


def _enrich_recent_3m_change(overlap_df: pd.DataFrame, target_dt: str, max_workers: int = 5) -> pd.DataFrame:
    if overlap_df.empty:
        return overlap_df

    end_dt = pd.to_datetime(target_dt, errors="coerce")
    if pd.isna(end_dt):
        return overlap_df

    fund_code_col = "fund_full_code" if "fund_full_code" in overlap_df.columns else (
        "full_fund_code" if "full_fund_code" in overlap_df.columns else None
    )
    index_code_col = "index_full_code" if "index_full_code" in overlap_df.columns else (
        "index_code" if "index_code" in overlap_df.columns else None
    )

    fund_returns = {}
    if fund_code_col:
        fund_codes = sorted({str(x).strip() for x in overlap_df[fund_code_col].dropna().tolist() if str(x).strip()})
        
        # 并发查询基金收益率（增加并发数）
        with ThreadPoolExecutor(max_workers=max_workers * 2) as executor:
            chunks = list(_chunk_list(fund_codes, 300))  # 减小批次大小，增加并发度
            future_to_chunk = {}
            for chunk in chunks:
                future = executor.submit(_query_fund_returns_chunk, chunk, end_dt)
                future_to_chunk[future] = chunk
            
            # 使用tqdm显示进度
            with tqdm(total=len(chunks), desc="查询基金收益率", unit="批次") as pbar:
                for future in as_completed(future_to_chunk):
                    try:
                        chunk_returns = future.result()
                        fund_returns.update(chunk_returns)
                    except Exception as e:
                        chunk = future_to_chunk[future]
                        print(f"[ERROR] 查询基金收益率失败，chunk大小={len(chunk)}: {e}")
                    finally:
                        pbar.update(1)

    index_returns = {}
    if index_code_col:
        index_codes = sorted({str(x).strip() for x in overlap_df[index_code_col].dropna().tolist() if str(x).strip()})
        
        # 并发查询指数收益率（增加并发数）
        with ThreadPoolExecutor(max_workers=max_workers * 2) as executor:
            chunks = list(_chunk_list(index_codes, 300))  # 减小批次大小，增加并发度
            future_to_chunk = {}
            for chunk in chunks:
                future = executor.submit(_query_index_returns_chunk, chunk, end_dt)
                future_to_chunk[future] = chunk
            
            # 使用tqdm显示进度
            with tqdm(total=len(chunks), desc="查询指数收益率", unit="批次") as pbar:
                for future in as_completed(future_to_chunk):
                    try:
                        chunk_returns = future.result()
                        index_returns.update(chunk_returns)
                    except Exception as e:
                        chunk = future_to_chunk[future]
                        print(f"[ERROR] 查询指数收益率失败，chunk大小={len(chunk)}: {e}")
                    finally:
                        pbar.update(1)

    out_df = overlap_df.copy()
    out_df["fund_3m_change_ratio"] = (
        out_df[fund_code_col].astype(str).str.strip().map(fund_returns) if fund_code_col else pd.NA
    )
    out_df["index_3m_change_ratio"] = (
        out_df[index_code_col].astype(str).str.strip().map(index_returns) if index_code_col else pd.NA
    )

    out_df["excess_3m_change_ratio"] = pd.to_numeric(out_df["fund_3m_change_ratio"], errors="coerce") - pd.to_numeric(
        out_df["index_3m_change_ratio"], errors="coerce"
    )

    if index_code_col:
        rank_series = out_df.groupby(index_code_col)["excess_3m_change_ratio"].rank(method="dense", ascending=False)
        out_df["excess_3m_rank_in_index"] = rank_series.astype("Int64")
    else:
        out_df["excess_3m_rank_in_index"] = pd.Series([pd.NA] * len(out_df), dtype="Int64")

    return out_df


def _format_ratio_text(value: Any) -> str:
    v = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.isna(v):
        return "未知"
    return f"{float(v) * 100:.2f}%"


def _clip_text_50(text: str) -> str:
    clean = " ".join(str(text or "").replace("\n", " ").replace("\r", " ").split())
    if len(clean) <= 50:
        return clean
    return clean[:50]


def _extract_single_cn_sentence(text: str) -> str:
    raw = str(text or "")
    if not raw:
        return ""

    if re.search(r"thinking process|思考过程|chain of thought", raw, flags=re.IGNORECASE):
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        cn_lines = [
            ln for ln in lines
            if re.search(r"[\u4e00-\u9fff]", ln)
            and not re.search(r"thinking process|思考过程|chain of thought", ln, flags=re.IGNORECASE)
        ]
        raw = cn_lines[-1] if cn_lines else ""

    raw = re.sub(r"(?is)thinking process[\s:：\-\*]*.*", "", raw).strip()
    raw = " ".join(raw.replace("\r", " ").replace("\n", " ").split())

    parts = re.split(r"[。！？；;.!?]", raw)
    parts = [p.strip(" ，,、:：-") for p in parts if p.strip(" ，,、:：-")]
    if not parts:
        return ""

    best = ""
    for p in parts:
        if re.search(r"[\u4e00-\u9fff]", p):
            best = p
            break
    if not best:
        best = parts[0]

    return _clip_text_50(best)


def _build_reco_prompt_user(row: pd.Series, fund_code_col: str, index_code_col: str) -> str:
    fund_name = str(row.get("fund_sht_name") or row.get("fund_code") or row.get(fund_code_col) or "该基金")
    fund_code = str(row.get(fund_code_col) or row.get("fund_code") or "")
    index_code = str(row.get(index_code_col) or "")
    sec_cls_name = str(row.get("sec_cls_name") or "")
    fund_ret = _format_ratio_text(row.get("fund_3m_change_ratio"))
    index_ret = _format_ratio_text(row.get("index_3m_change_ratio"))
    excess_ret = _format_ratio_text(row.get("excess_3m_change_ratio"))
    rank_v = row.get("excess_3m_rank_in_index")
    rank_txt = str(int(rank_v)) if pd.notna(rank_v) else "未知"

    return (
        "请基于以下基金与指数数据，输出一句推荐语：\n"
        f"- 基金名称: {fund_name}\n"
        f"- 基金代码: {fund_code}\n"
        f"- 指数代码: {index_code}\n"
        f"- 基金分类: {sec_cls_name}\n"
        f"- 基金近三个月涨跌幅: {fund_ret}\n"
        f"- 指数近三个月涨跌幅: {index_ret}\n"
        f"- 超额收益率: {excess_ret}\n"
        f"- 同指数超额收益排名: {rank_txt}\n\n"
        "要求：\n"
        "1) 仅输出一句中文推荐语；\n"
        "2) 不超过100个字；\n"
        "3) 不要输出任何解释、标点外文本或分点。"
        "4) 即使没有相关数据，也要输出观点，不允许出现没有相关数据等描述！"
    )


def _process_single_recommendation(row: pd.Series, fund_code_col: str, index_code_col: str, cache: dict) -> str:
    """处理单条基金的推荐文本"""
    key = (
        str(row.get(fund_code_col) or ""),
        str(row.get(index_code_col) or ""),
        str(row.get("fund_3m_change_ratio")),
        str(row.get("index_3m_change_ratio")),
        str(row.get("excess_3m_change_ratio")),
        str(row.get("excess_3m_rank_in_index")),
    )
    if key in cache:
        return cache[key]

    system_prompt = (
        "你是专业基金投顾助手。"
        "根据输入的基金与指数三个月表现，生成谨慎、合规、简洁的推荐语。"
        "禁止承诺收益，禁止绝对化表达。"
        "生成格式如下：对应板块表现较好，近期业绩走势优秀，配置策略有效规避了弱势个股，紧跟景气度上行周期，持续贡献了稳定且较高的超额回报。"
    )
    
    user_prompt = _build_reco_prompt_user(row, fund_code_col, index_code_col)
    
    # 添加重试机制
    max_retries = 3
    for attempt in range(max_retries):
        try:
            agent_result = run_agent(
                agent_name="fund_reco_agent",
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model_params={"temperature": 0.2},
            )
            
            if agent_result.get("success", False):
                text = _extract_single_cn_sentence(agent_result.get("output_text", ""))
                if text:
                    cache[key] = text
                    return text
            break  # 如果成功但text为空，跳出重试循环
        except Exception as e:
            if attempt < max_retries - 1:
                print(f"[WARNING] LLM调用失败，第{attempt + 1}次重试: {e}")
                time.sleep(2 ** attempt)  # 指数退避
            else:
                print(f"[ERROR] LLM调用最终失败: {e}")
    
    # 失败时返回默认文本
    text = "近三月相对指数有表现，建议结合风险承受力关注"
    cache[key] = text
    return text


def _enrich_fund_recommendation_by_llm(overlap_df: pd.DataFrame, max_workers: int = 5) -> pd.DataFrame:
    if overlap_df.empty:
        return overlap_df

    fund_code_col = "fund_full_code" if "fund_full_code" in overlap_df.columns else (
        "full_fund_code" if "full_fund_code" in overlap_df.columns else None
    )
    index_code_col = "index_full_code" if "index_full_code" in overlap_df.columns else (
        "index_code" if "index_code" in overlap_df.columns else None
    )
    if not fund_code_col or not index_code_col:
        out_df = overlap_df.copy()
        out_df["fund_reco_text"] = pd.NA
        return out_df

    out_df = overlap_df.copy()
    reco_texts: List[str] = []
    cache: dict = {}

    # 使用线程池并发处理LLM调用（大幅增加并发数）
    llm_max_workers = min(max_workers * 3, 50)  # LLM调用使用更多线程，但不超过50
    
    # 添加延迟机制避免API过载
    import time
    import random
    
    def _process_single_recommendation_with_delay(*args, **kwargs):
        # 添加随机延迟避免API过载
        time.sleep(random.uniform(0.1, 0.5))
        return _process_single_recommendation(*args, **kwargs)
    
    with ThreadPoolExecutor(max_workers=llm_max_workers) as executor:
        # 提交所有任务
        future_to_index = {}
        rows = list(out_df.iterrows())
        
        # 分批提交任务，避免一次性提交过多
        batch_size = 50  # 减小批次大小
        for i in range(0, len(rows), batch_size):
            batch_rows = rows[i:i + batch_size]
            for idx, (_, row) in enumerate(batch_rows, start=i):
                future = executor.submit(_process_single_recommendation_with_delay, row, fund_code_col, index_code_col, cache)
                future_to_index[future] = idx
            
            # 每批之间添加延迟
            if i + batch_size < len(rows):
                time.sleep(1)
        
        # 使用tqdm显示进度
        results = [None] * len(out_df)
        with tqdm(total=len(rows), desc="生成基金推荐文本", unit="基金") as pbar:
            # 限制并发数量以避免API限制
            completed_count = 0
            for future in as_completed(future_to_index):
                try:
                    row_index = future_to_index[future]
                    text = future.result()
                    results[row_index] = text
                    completed_count += 1
                    
                    # 每完成20个任务打印一次进度
                    if completed_count % 20 == 0:
                        print(f"[INFO] LLM推荐生成进度: {completed_count}/{len(rows)}")
                except Exception as e:
                    print(f"[ERROR] LLM推荐处理失败: {e}")
                    row_index = future_to_index[future]
                    results[row_index] = "近三月相对指数有表现，建议结合风险承受力关注"
                finally:
                    pbar.update(1)

    # 处理结果
    reco_texts = results

    out_df["fund_reco_text"] = reco_texts
    return out_df


def get_fund_sector_analyse(
    dt: Optional[str] = None,
    fund_chunk_size: int = 5000,
    enable_llm_reco: bool = True,
    select_mode: str = "top5",
    max_workers: int = 20
) -> pd.DataFrame:
    target_dt = dt or get_prev_date_str(1)

    mode = (select_mode or "top5").strip().lower()
    if mode not in {"top20pct", "top5"}:
        raise ValueError("select_mode 仅支持 top20pct 或 top5")

    index_codes = get_index_codes_from_sector_analysis(target_dt)
    print(f"[INFO] dt={target_dt}, 选基模式={mode}, 待查询 index_code 数量={len(index_codes)}")

    # 串行查询指数重叠数据（不使用并发）
    overlap_parts: List[pd.DataFrame] = []
    
    # 使用tqdm显示进度
    for index_code in tqdm(index_codes, desc="查询指数重叠数据", unit="指数"):
        print(f"[INFO] 查询 index_code={index_code}")
        part = query_dw(build_dw_sql(target_dt, index_code, select_mode=mode))
        if not part.empty:
            overlap_parts.append(part)

    if not overlap_parts:
        return pd.DataFrame()

    overlap_df = pd.concat(overlap_parts, ignore_index=True)
    if "fund_code" not in overlap_df.columns:
        return overlap_df

    fund_codes = [str(x).strip() for x in overlap_df["fund_code"].dropna().tolist() if str(x).strip()]

    # 基金基础信息查询
    fund_basic_df = _query_fund_basic_info_by_chunk(target_dt, fund_codes, fund_chunk_size)
    if not fund_basic_df.empty:
        overlap_df = overlap_df.merge(fund_basic_df, on="fund_code", how="left")

    # 基金分类查询
    fund_sec_cls_df = _query_fund_sec_cls_by_chunk(target_dt, fund_codes, fund_chunk_size)
    if not fund_sec_cls_df.empty:
        overlap_df = overlap_df.merge(fund_sec_cls_df, on="fund_code", how="left")

    # 计算3个月涨跌幅
    overlap_df = _enrich_recent_3m_change(overlap_df, target_dt)

    # LLM推荐（如果启用）
    if enable_llm_reco:
        overlap_df = _enrich_fund_recommendation_by_llm(overlap_df)

    return overlap_df


def _first_non_null_from_row(row: pd.Series, candidates: List[str], default: Any = None) -> Any:
    for col in candidates:
        if col not in row.index:
            continue
        value = row.get(col)
        if pd.isna(value):
            continue
        if isinstance(value, str) and not value.strip():
            continue
        return value
    return default


def _to_str_or_none(value: Any) -> Optional[str]:
    if value is None:
        return None
    if pd.isna(value):
        return None
    text = str(value).strip()
    return text if text else None


def _to_float_or_none(value: Any) -> Optional[float]:
    num = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.isna(num):
        return None
    return float(num)


def _to_int_or_none(value: Any) -> Optional[int]:
    num = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.isna(num):
        return None
    return int(num)


def _build_insert_params_list(result_df: pd.DataFrame, target_dt: str) -> List[tuple]:
    if result_df.empty:
        return []

    params_list: List[tuple] = []
    for _, row in result_df.iterrows():
        full_fund_code = _to_str_or_none(_first_non_null_from_row(row, ["full_fund_code", "fund_full_code", "fund_code"]))
        index_full_code = _to_str_or_none(_first_non_null_from_row(row, ["index_code", "index_full_code"]))

        if not full_fund_code or not index_full_code:
            continue

        fund_type = _to_str_or_none(_first_non_null_from_row(row, ["sec_cls_name", "fund_type"]))
        sector_type_name = _to_str_or_none(_first_non_null_from_row(row, ["track_type_name", "sector_type_name"]))
        display_name = _to_str_or_none(_first_non_null_from_row(row, ["display_name"]))
        relative_sector_excess_return = _to_float_or_none(_first_non_null_from_row(row, ["excess_3m_change_ratio"]))
        relative_sector_ranking = _to_int_or_none(_first_non_null_from_row(row, ["excess_3m_rank_in_index"]))
        relative_sector_performance_analysis = _to_str_or_none(
            _first_non_null_from_row(row, ["fund_reco_text", "relative_sector_performance_analysis"])
        )
        dt_value = _to_str_or_none(_first_non_null_from_row(row, ["dt"])) or target_dt
        fund_type_code = _to_str_or_none(_first_non_null_from_row(row, ["fund_type_code"]))
        fund_short_name = _to_str_or_none(_first_non_null_from_row(row, ["fund_sht_name_x", "fund_sht_name", "fund_short_name"]))
        purch_min_amt = _to_float_or_none(_first_non_null_from_row(row, ["purch_min_amt"]))
        purch_max_amt = _to_float_or_none(_first_non_null_from_row(row, ["purch_max_amt"]))
        fund_status_code = _to_str_or_none(_first_non_null_from_row(row, ["fund_status_code"]))

        params_list.append(
            (
                full_fund_code,
                fund_type,
                index_full_code,
                sector_type_name,
                display_name,
                relative_sector_excess_return,
                relative_sector_ranking,
                relative_sector_performance_analysis,
                dt_value,
                fund_type_code,
                fund_short_name,
                purch_min_amt,
                purch_max_amt,
                fund_status_code,
            )
        )

    return params_list


def insert_fund_sector_analysis_to_ktr(result_df: pd.DataFrame, target_dt: str, batch_size: int = 1000) -> bool:
    params_list = _build_insert_params_list(result_df, target_dt)
    if not params_list:
        print("[INFO] 无可入库数据，跳过写入 ktrdata_fund_sector_performance_analysis")
        return True

    if batch_size <= 0:
        batch_size = 1000

    insert_sql = """
    INSERT INTO ktrdata_fund_sector_performance_analysis (
        full_fund_code,
        fund_type,
        index_full_code,
        sector_type_name,
        display_name,
        relative_sector_excess_return,
        relative_sector_ranking,
        relative_sector_performance_analysis,
        dt,
        fund_type_code,
        fund_short_name,
        purch_min_amt,
        purch_max_amt,
        fund_status_code
    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """

    total = len(params_list)
    total_batches = (total + batch_size - 1) // batch_size
    
    # 使用tqdm显示入库进度
    with tqdm(total=total_batches, desc="数据入库", unit="批次") as pbar:
        for idx in range(total_batches):
            start = idx * batch_size
            end = min(start + batch_size, total)
            batch_params = params_list[start:end]
            ok = insert_ktr_db_batch(insert_sql, batch_params)
            if not ok:
                print(f"[ERROR] 第 {idx + 1} 批入库失败")
                return False
            pbar.update(1)

    print(f"[INFO] 入库完成，总计写入 {total} 行")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="按板块综合分析结果批量拉取基金-指数重合度（前20%或前5只）")
    parser.add_argument("--dt", type=str, help="查询日期，格式YYYY-MM-DD，默认前一日")
    parser.add_argument(
        "--output",
        type=str,
        default="fund_sector_anylyse.xlsx",
        help="结果输出Excel路径，默认fund_sector_anylyse.xlsx",
    )
    parser.add_argument("--chunk-size", type=int, default=5000, help="fund_code分段查询大小，默认5000")
    parser.add_argument(
        "--select-mode",
        type=str,
        default="top5",
        choices=["top20pct", "top5"],
        help="选基模式：top20pct=每个板块前20%，top5=每个板块前5只",
    )
    parser.add_argument("--insert-batch-size", type=int, default=1000, help="入库批次大小，默认1000")
    parser.add_argument("--max-workers", type=int, default=20, help="并发线程数，默认20")
    parser.add_argument("--no-llm", action="store_true", help="禁用LLM推荐生成")
    args = parser.parse_args()

    target_dt = args.dt or get_prev_date_str(1)
    enable_llm = not args.no_llm
    
    print(f"[INFO] 开始执行，日期={target_dt}, 并发线程数={args.max_workers}, LLM推荐={'启用' if enable_llm else '禁用'}")

    
    result_df = get_fund_sector_analyse(
        target_dt, 
        fund_chunk_size=args.chunk_size, 
        select_mode=args.select_mode,
        max_workers=args.max_workers,
        enable_llm_reco=enable_llm
    )
    
    print(f"[INFO] 查询完成，返回 {len(result_df)} 行")
    if not result_df.empty:
        print(result_df.head(2))

    print("[INFO] 开始数据入库...")
    insert_ok = insert_fund_sector_analysis_to_ktr(
        result_df=result_df,
        target_dt=target_dt,
        batch_size=args.insert_batch_size,
    )
    if not insert_ok:
        raise RuntimeError("写入表 ktrdata_fund_sector_performance_analysis 失败")

    if args.output:
        print(f"[INFO] 保存结果到Excel...")
        result_df.to_excel(args.output, index=False)
        print(f"[INFO] 结果已保存到: {args.output}")


if __name__ == "__main__":
    main()