#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
批量执行金融数据获取脚本
此脚本按顺序执行以下脚本：
1. integrated_data_manager.py
2. sector_data_manager.py
3. get_sector_constituents.py
4. sector_daily_quotation_manager.py
5. sector_weekly_quotation_manager.py
6. sector_monthly_quotation_manager.py
7. get_daily_tech_trend_and_insert.py
8. get_sector_risk_indicators.py
9. get_sector_market_breadth.py
10. get_fin_probalsheetnew.py
11. get_fin_proincstatementnew.py
12. get_fin_procfstatementnew.py
13. et_financial_analysis.py
14. get_daily_ei.py
15. get_ef_sv.py
16. get_capital_flow.py
17. get_org_holding_derivative.py
"""

import os
import sys
import subprocess
import time
from datetime import datetime,date,timedelta
import db_query as db

# 脚本列表，按执行顺序排列
SCRIPTS = [
    "scripts/integrated_data_manager.py",
    "scripts/sector_data_manager.py",
    "scripts/sector_daily_quotation_manager.py",
    "scripts/sector_weekly_quotation_manager.py",
    "scripts/sector_monthly_quotation_manager.py",
    "scripts/get_daily_tech_trend_and_insert.py",
    "scripts/get_sector_risk_indicators.py",
    "scripts/get_sector_market_breadth.py",
    "scripts/get_fin_probalsheetnew.py",
    "scripts/get_fin_proincstatementnew.py",
    "scripts/get_fin_procfstatementnew.py",
    "scripts/get_financial_analysis.py",
    "scripts/get_daily_ei.py",
    "scripts/get_ef_sv.py",
    "scripts/get_capital_flow.py",
    "scripts/get_org_holding_derivative.py",
    "scripts/get_index_tags.py",
    "industry_theme_opinion/main.py",
    "scripts/get_fund_sector_analyse.py",
    "scripts/get_sector_constituents_1000.py",
]

def run_script(script_path):
    """执行单个脚本"""
    print(f"\n{'='*60}")
    print(f"正在执行: {script_path}")
    print(f"开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}")
    
    try:
        # 将相对路径转换为基于当前文件目录的绝对路径，避免出现 scripts/scripts 的路径错误
        base_dir = os.path.dirname(os.path.abspath(__file__))
        abs_script_path = os.path.abspath(os.path.join(base_dir, script_path))
        
        # 执行脚本（实时输出子脚本日志）
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        result = subprocess.run(
            [sys.executable, abs_script_path],
            text=True,
            timeout=36000,  # 设置超时时间为10小时
            env=env
        )
        
        if result.returncode == 0:
            print(f"\n✅ {script_path} 执行成功")
            return True
        else:
            print(f"\n❌ {script_path} 执行失败，返回码: {result.returncode}")
            return False
    
    except subprocess.TimeoutExpired:
        print(f"\n⏰ {script_path} 执行超时")
        return False
    except Exception as e:
        print(f"\n💥 执行 {script_path} 时发生异常: {str(e)}")
        return False
    finally:
        print(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

def main():
    """主函数，按顺序执行所有脚本"""
    print("开始批量执行金融数据获取脚本")
    print(f"总脚本数量: {len(SCRIPTS)}")
    print(f"开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # 记录成功和失败的脚本
    success_scripts = []
    failed_scripts = []
    
    # 逐个执行脚本
    for i, script in enumerate(SCRIPTS, 1):
        print(f"\n📋 进度: {i}/{len(SCRIPTS)}")
        
        # 检查脚本是否存在
        if not os.path.exists(script):
            print(f"⚠️ 脚本文件不存在: {script}")
            failed_scripts.append(script)
            continue
        
        # 执行脚本
        success = run_script(script)
        if success:
            success_scripts.append(script)
        else:
            failed_scripts.append(script)
        
        # 每个脚本执行后暂停2秒，避免系统过载
        time.sleep(2)
    
    # 输出执行结果摘要
    print(f"\n{'='*60}")
    print("执行结果摘要")
    print(f"{'='*60}")
    print(f"总脚本数: {len(SCRIPTS)}")
    print(f"成功: {len(success_scripts)}")
    print(f"失败: {len(failed_scripts)}")
    print(f"结束时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    if success_scripts:
        print("\n✅ 成功执行的脚本:")
        for script in success_scripts:
            print(f"  - {script}")
    
    if failed_scripts:
        print("\n❌ 执行失败的脚本:")
        for script in failed_scripts:
            print(f"  - {script}")
    
    # 如果所有脚本都执行成功，返回0，否则返回1
    return 0 if len(failed_scripts) == 0 else 1


def get_trade_date():
    yesterday = date.today() - timedelta(days=1)
    today_str = date.today().strftime("%Y-%m-%d")
    yesterday_str = yesterday.strftime("%Y-%m-%d")    
    trade_sql = f"""     
    select * from 
    odm.odm_jdt_com_tlsj_wc_hermes_datasync_md_trade_cal_i
    where exchange_cd = 'XSHE'
    and calendar_date = '{today_str}'
    order by dt desc
    LIMIT 1
    """
    
    df = db.query_dw(trade_sql)
    if df.empty:
        print("未获取到交易日信息")
        return False
    else:
        print(("上一个交易日:", df.iloc[0]["prev_trade_date"]))
        if df.iloc[0]["prev_trade_date"] == yesterday_str:
            print("昨天是交易日")
            return True
        else:
            print("昨天不是交易日")
            return False



if __name__ == "__main__":
    
    ##### 如果昨天不是交易日，则退出
    last_trade_date = get_trade_date()
    if not last_trade_date:
        print("昨天不是交易日，程序退出。")
        sys.exit(0)

    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n\n⚠️ 用户中断执行")
        sys.exit(1)
    except Exception as e:
        print(f"\n💥 运行过程中发生异常: {str(e)}")
        sys.exit(1)