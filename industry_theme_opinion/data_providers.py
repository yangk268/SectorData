#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""结构化数据提供层：四类维度Mock数据 + KTR真实数据（query_ktr_db）"""

from typing import Any, Dict, Optional

import pandas as pd

from industry_theme_opinion.db_query import query_ktr_db


def get_fundamental_data(
    theme_name: str,
    sector_id: Optional[str] = None,
    use_mock: bool = True,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """获取基本面数据。"""
    if use_mock:
        return {
            "theme_name": theme_name,
            "sector_id": sector_id or "",
            "dimension": "fundamental",
            "valuation_percentile": 62,
            "revenue_growth_yoy": 18.5,
            "profit_growth_yoy": 12.1,
            "inventory_cycle_days": 37,
            "note": "mock: 基本面整体稳中向好",
        }
    if not sector_id:
        return _build_error_result("fundamental", theme_name, "", "未提供sector_id")
    return fetch_fundamental_data_from_source(theme_name, sector_id, source_config)


def get_technical_data(
    theme_name: str,
    sector_id: Optional[str] = None,
    use_mock: bool = True,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """获取技术面数据。"""
    if use_mock:
        return {
            "theme_name": theme_name,
            "sector_id": sector_id or "",
            "dimension": "technical",
            "price_trend": "up",
            "ma20_vs_ma60": "golden_cross",
            "rsi": 58.3,
            "volatility_20d": 0.19,
            "note": "mock: 技术形态偏多但波动仍在",
        }
    if not sector_id:
        return _build_error_result("technical", theme_name, "", "未提供sector_id")
    return fetch_technical_data_from_source(theme_name, sector_id, source_config)


def get_capital_market_data(
    theme_name: str,
    sector_id: Optional[str] = None,
    use_mock: bool = True,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """获取资本市场观点数据。"""
    if use_mock:
        return {
            "theme_name": theme_name,
            "sector_id": sector_id or "",
            "dimension": "capital_market",
            "analyst_upgrade_ratio": 0.63,
            "target_price_implied_return": 15.2,
            "earnings_revision_direction": "up",
            "consensus_sentiment": "positive",
            "note": "mock: 卖方一致预期偏乐观",
        }
    if not sector_id:
        return _build_error_result("capital_market", theme_name, "", "未提供sector_id")
    return fetch_capital_market_data_from_source(theme_name, sector_id, source_config)


def get_fund_flow_data(
    theme_name: str,
    sector_id: Optional[str] = None,
    use_mock: bool = True,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """获取资金面数据。"""
    if use_mock:
        return {
            "theme_name": theme_name,
            "sector_id": sector_id or "",
            "dimension": "fund_flow",
            "northbound_net_inflow_5d": 12.7,
            "etf_net_inflow_5d": 8.3,
            "main_fund_strength": "medium_high",
            "turnover_change_pct": 9.8,
            "note": "mock: 增量资金延续流入",
        }
    if not sector_id:
        return _build_error_result("fund_flow", theme_name, "", "未提供sector_id")
    return fetch_fund_flow_data_from_source(theme_name, sector_id, source_config)


def get_all_structured_data(
    theme_name: str,
    sector_id: Optional[str] = None,
    use_mock: bool = True,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Dict[str, Any]]:
    """一次性获取四类结构化数据。"""
    return {
        "fundamental": get_fundamental_data(theme_name, sector_id, use_mock, source_config),
        "technical": get_technical_data(theme_name, sector_id, use_mock, source_config),
        "capital_market": get_capital_market_data(theme_name, sector_id, use_mock, source_config),
        "fund_flow": get_fund_flow_data(theme_name, sector_id, use_mock, source_config),
    }


def fetch_fundamental_data_from_source(
    theme_name: str,
    sector_id: str,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """基本面：ktrdata_sector_financial_analysis。"""
    
    df, data_scope = _query_by_date_strategy("ktrdata_sector_financial_analysis", sector_id, source_config)
    if df.empty:
        return _build_error_result("fundamental", theme_name, sector_id, "ktrdata_sector_financial_analysis在当前日期策略下无数据")
    row = _row_to_dict(df.iloc[0])
    return {
        "theme_name": theme_name,
        "sector_id": sector_id,
        "dimension": "fundamental",
        "valuation_percentile": None,
        "revenue_growth_yoy": row.get("operating_revenue_growth_rate"),
        "profit_growth_yoy": row.get("np_parent_company_growth_rate"),
        "inventory_cycle_days": row.get("dio"),
        "raw_data": row,
        "note": f"query_ktr_db -> ktrdata_sector_financial_analysis ({data_scope})",
    }


def fetch_technical_data_from_source(
    theme_name: str,
    sector_id: str,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """技术面：ktrdata_sector_daily_tech_trend。"""
    
    df, data_scope = _query_by_date_strategy("ktrdata_sector_daily_tech_trend", sector_id, source_config)
    if df.empty:
        return _build_error_result("technical", theme_name, sector_id, "ktrdata_sector_daily_tech_trend在当前日期策略下无数据")
    row = _row_to_dict(df.iloc[0])
    ma20 = row.get("ma_20")
    ma60 = row.get("ma_60")
    if ma20 is None or ma60 is None:
        ma20_vs_ma60 = "unknown"
    elif ma20 > ma60:
        ma20_vs_ma60 = "golden_cross"
    elif ma20 < ma60:
        ma20_vs_ma60 = "death_cross"
    else:
        ma20_vs_ma60 = "flat"
    return {
        "theme_name": theme_name,
        "sector_id": sector_id,
        "dimension": "technical",
        "price_trend": "up" if ma20_vs_ma60 == "golden_cross" else "down" if ma20_vs_ma60 == "death_cross" else "flat",
        "ma20_vs_ma60": ma20_vs_ma60,
        "rsi": row.get("rsi_6"),
        "volatility_20d": None,
        "raw_data": row,
        "note": f"query_ktr_db -> ktrdata_sector_daily_tech_trend ({data_scope})",
    }


def fetch_capital_market_data_from_source(
    theme_name: str,
    sector_id: str,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """资本市场：ktrdata_sector_ef_sv。"""
    
    df, data_scope = _query_by_date_strategy("ktrdata_sector_ef_sv", sector_id, source_config)
    if df.empty:
        return _build_error_result("capital_market", theme_name, sector_id, "ktrdata_sector_ef_sv在当前日期策略下无数据")
    row = _row_to_dict(df.iloc[0])
    constituent_num = row.get("constituent_num")
    forecast_num = row.get("forecast_num")
    ratio = None
    if constituent_num not in (None, 0) and forecast_num is not None:
        ratio = float(forecast_num) / float(constituent_num)
    return {
        "theme_name": theme_name,
        "sector_id": sector_id,
        "dimension": "capital_market",
        "analyst_upgrade_ratio": ratio,
        "target_price_implied_return": None,
        "earnings_revision_direction": "up" if (row.get("forecast_np_parent_company_ttm") or 0) > 0 else "down",
        "consensus_sentiment": "positive" if (row.get("forecast_roe") or 0) >= 10 else "neutral",
        "raw_data": row,
        "note": f"query_ktr_db -> ktrdata_sector_ef_sv ({data_scope})",
    }


def fetch_fund_flow_data_from_source(
    theme_name: str,
    sector_id: str,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """资金面：ktrdata_sector_capital_flow。"""
    
    df, data_scope = _query_by_date_strategy("ktrdata_sector_capital_flow", sector_id, source_config)
    if df.empty:
        return _build_error_result("fund_flow", theme_name, sector_id, "ktrdata_sector_capital_flow在当前日期策略下无数据")
    row = _row_to_dict(df.iloc[0])
    main_strength = ((row.get("large_net_buy_amt") or 0) + (row.get("big_net_buy_amt") or 0))
    return {
        "theme_name": theme_name,
        "sector_id": sector_id,
        "dimension": "fund_flow",
        "northbound_net_inflow_5d": row.get("capital_net_inflow"),
        "etf_net_inflow_5d": row.get("big_net_buy_amt"),
        "main_fund_strength": "medium_high" if main_strength > 0 else "medium_low" if main_strength < 0 else "neutral",
        "turnover_change_pct": None,
        "raw_data": row,
        "note": f"query_ktr_db -> ktrdata_sector_capital_flow ({data_scope})",
    }


def _query_by_date_strategy(
    table_name: str,
    sector_id: str,
    source_config: Optional[Dict[str, Any]] = None
):
    """
    日期策略：
    - strict_yesterday: 仅查昨天
    - fallback_yesterday_latest: 先查昨天，空则回退到昨天之前的任意最新历史日
    """
    safe_sector_id = _escape_sql_value(sector_id)
    safe_table_name = _escape_table_name(table_name)

    mode = _resolve_date_fetch_mode(source_config)

    sql_yesterday = f"""
    SELECT *
    FROM {safe_table_name}
    WHERE index_full_code = '{safe_sector_id}'
      AND dt = DATE_SUB(CURDATE(), INTERVAL 1 DAY)
      AND status = 1
      AND delete_flag = 0
    ORDER BY dt DESC
    LIMIT 1
    """
    df_yesterday = query_ktr_db(sql_yesterday)
    if not df_yesterday.empty:
        return df_yesterday, "yesterday"

    if mode == "strict_yesterday":
        return df_yesterday, "empty"

    sql_latest_history = f"""
    SELECT *
    FROM {safe_table_name}
    WHERE index_full_code = '{safe_sector_id}'
      AND dt < DATE_SUB(CURDATE(), INTERVAL 1 DAY)
      AND status = 1
      AND delete_flag = 0
    ORDER BY dt DESC
    LIMIT 1
    """
    df_latest_history = query_ktr_db(sql_latest_history)
    if not df_latest_history.empty:
        return df_latest_history, "latest_history"

    return df_latest_history, "empty"


def _row_to_dict(row: pd.Series) -> Dict[str, Any]:
    import datetime as dt
    from decimal import Decimal

    result: Dict[str, Any] = {}
    for key, value in row.items():
        if pd.isna(value):
            result[key] = None
            continue

        normalized = value
        if hasattr(normalized, "item"):
            try:
                normalized = normalized.item()
            except Exception:
                normalized = value

        if isinstance(normalized, Decimal):
            normalized = float(normalized)
        elif isinstance(normalized, (dt.datetime, dt.date)):
            normalized = normalized.isoformat()

        result[key] = normalized
    return result


def _escape_sql_value(value: str) -> str:
    return str(value).replace("'", "''")


def _resolve_date_fetch_mode(source_config: Optional[Dict[str, Any]] = None) -> str:
    cfg = source_config or {}
    mode = str(cfg.get("date_fetch_mode", "fallback_yesterday_latest")).strip().lower()
    if mode not in {"strict_yesterday", "fallback_yesterday_latest"}:
        return "fallback_yesterday_latest"
    return mode


def _escape_table_name(table_name: str) -> str:
    allow_tables = {
        "ktrdata_sector_financial_analysis",
        "ktrdata_sector_daily_tech_trend",
        "ktrdata_sector_ef_sv",
        "ktrdata_sector_capital_flow",
    }
    if table_name not in allow_tables:
        raise ValueError(f"不允许访问的表名: {table_name}")
    return table_name


def _build_error_result(dimension: str, theme_name: str, sector_id: str, error_msg: str) -> Dict[str, Any]:
    return {
        "theme_name": theme_name,
        "sector_id": sector_id,
        "dimension": dimension,
        "success": False,
        "error": True,
        "error_message": error_msg,
        "note": f"数据获取失败: {error_msg}",
    }