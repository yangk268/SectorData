import numpy as np
import pandas as pd
import ta as ta
import db_query as db
from datetime import timedelta, date
import time
import empyrical as ep
from tqdm import tqdm
import pymysql
import empyrical as ep
pd.set_option('display.max_rows', None)  # 显示所有行
pd.set_option('display.max_columns', None)  # 显示所有列
pd.set_option('display.width', None)  # 不限制显示宽度
pd.set_option('display.max_colwidth', None)  # 不限制列宽


# 获取所有指数
def get_all_index():
    yesterday = date.today() - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")
    # yesterday_str = '2026-04-10'
    
    mysql_sql = f"select a.*,b.thscode,b.sec_issuer_id from index_daily_quotation a left join sec_basic_info b on a.sec_id = b.sec_id where a.td_date = '{yesterday_str} 00:00:00' "
    # mysql_sql = f"select a.*,b.thscode,b.sec_issuer_id from index_daily_quotation a left join sec_basic_info b on a.sec_id = b.sec_id where a.td_date = '2026-04-03 00:00:00' "
    df_mysql = db.query_ths_db(sql=mysql_sql)
    # 添加昨天的日期列

    df_mysql['dt'] = yesterday_str
    return df_mysql



# 获取所有有日线行情的指数代码
def get_all_index_code():
    sql = "select a.*,b.is_listing,b.thscode from index_basic_info a left join sec_basic_info b\
        on a.index_id = b.sec_issuer_id "
    df = db.query_ths_db(sql=sql)
    print(df.head(10))
    return db.query_ths_db(sql=sql)["sec_id"].tolist()
    
    


def process_daily_index_price(code,index_full_code,sql_df):
    """
    处理指数日度价格数据，计算各种移动平均线和RSI指标
    使用pandas-ta库进行计算
    """
    # 查询成份股数据
    constitutent_sql = f"""
        select c.*,d.sec_code as constituent_code,d.sec_short_name_cn as constituent_name from (
            select a.*,b.sec_issuer_id,b.thscode as index_full_code,b.sec_short_name_cn as index_short_name from index_latest_stocks a
            left join sec_basic_info b on a.index_id = b.sec_issuer_id
            where b.thscode = '{index_full_code}'
        )c
        left join sec_basic_info d on c.constituent_sec_id = d.sec_id
    
    """
    # print(mysql_sql)
    # try:        
    one_final_df = pd.DataFrame()
    constitutent_mysql = db.query_ths_db(sql=constitutent_sql)
    print(len(constitutent_mysql))
    if len(constitutent_mysql)<=0:
        print(f"指数 {code} 未查询到数据")
        return one_final_df
    combined_df = pd.merge(constitutent_mysql, sql_df, how='left', left_on='constituent_code', right_on='stock_code')
    # print(combined_df)
    # combined_df.to_excel(r'fin_analyse_combined_df.xlsx')
    # time.sleep(1000)
    # time.sleep(100)
    # onstituents_up_count	指数成份上涨数量
    # constituents_down_count	指数成份下跌数量
    # constituents_limit_up_count	指数成份涨停数量
    #c onstituents_limit_down_count	指数成份跌停数量
    def numeric_sum(col_name):
        if col_name not in combined_df.columns:
            return 0
        series = pd.to_numeric(combined_df[col_name], errors='coerce').fillna(0)
        return series.sum()

    # 计算财务比率
    def calculate_ratio(numerator_func, denominator_func):
        """计算比率，处理除零情况"""
        denominator = denominator_func()
        if denominator == 0:
            return 0
        return numerator_func() / denominator
    
    # 定义获取字段值的函数
    def get_sum(field_name):
        return lambda: numeric_sum(field_name)
    # Index(['total_assets', 'total_current_assets', 'last_year_inventories',
    #    'last_year_net_profit', 'last_year_total_assets',
    #    'net_profit_attributable_to_parent', 'last_year_operating_revenue',
    #    'inventories', 'last_year_total_profit', 'operating_costs',
    #    'last_year_total_equity_attributable_to_parent', 'stock_code',
    #    'total_equity_attributable_to_parent', 'total_liabilities',
    #    'last_year_total_liabilities', 'last_year_total_current_assets',
    #    'last_year_net_profit_attributable_to_parent',
    #    'last_year_total_operating_revenue', 'operating_revenue',
    #    'total_operating_revenue', 'last_year_operating_costs',
    #    'last_year_stock_code', 'last_year_total_current_liabilities',
    #    'net_profit', 'total_profit', 'total_current_liabilities', 'rn']



    stats = {
        'index_full_code': index_full_code,
        'report_type': 1,
        # 财务比率计算
        'roe': numeric_sum('net_profit_attributable_to_parent')/numeric_sum('total_equity_attributable_to_parent') if numeric_sum('total_equity_attributable_to_parent') != 0 else 0,
        'roa': numeric_sum('net_profit')/numeric_sum('total_assets') if numeric_sum('total_assets') != 0 else 0,
        'gross_profit_margin': (numeric_sum('operating_revenue')-numeric_sum('operating_costs'))/numeric_sum('operating_revenue') if numeric_sum('operating_revenue') != 0 else 0,
        'debt_to_asset_ratio': numeric_sum('total_liabilities')/numeric_sum('total_assets') if numeric_sum('total_assets') != 0 else 0,
        'current_ratio': numeric_sum('total_current_assets')/numeric_sum('total_current_liabilities') if numeric_sum('total_current_liabilities') != 0 else 0,
        'quick_ratio': (numeric_sum('total_current_assets')-numeric_sum('inventories'))/numeric_sum('total_current_liabilities') if numeric_sum('total_current_liabilities') != 0 else 0,
        'inventory_turnover_ratio': numeric_sum('operating_costs')/numeric_sum('inventories') if numeric_sum('inventories') != 0 else 0,
        'operating_revenue_growth_rate':numeric_sum('total_operating_revenue')/numeric_sum('last_year_total_operating_revenue')-1 if numeric_sum('last_year_total_operating_revenue') !=0 else 0,        
        'operating_income_growth_rate':numeric_sum('operating_revenue')/numeric_sum('last_year_operating_revenue')-1 if numeric_sum('last_year_operating_revenue') !=0 else 0,
        'total_profit_growth_rate':numeric_sum('total_profit')/numeric_sum('last_year_total_profit')-1 if numeric_sum('last_year_total_profit') != 0 else 0,
        'np_parent_company_growth_rate': numeric_sum('net_profit_attributable_to_parent')/numeric_sum('last_year_net_profit_attributable_to_parent')-1 if numeric_sum('last_year_net_profit_attributable_to_parent')!=0 else 0
    }
    yesterday = date.today() - timedelta(days=1)
    stats['dt'] = yesterday.strftime("%Y-%m-%d")
    one_final_df = pd.DataFrame([stats])
    return one_final_df

        
    # except Exception as e:
    #     print(f"处理指数 {code} 数据时发生错误: {e}")
    #     return None
    

def insert_financial_analysis(df):
    """批量插入板块财务分析数据到ktrdata_sector_financial_analysis表"""
    try:
        if df is None or df.empty:
            print("⚠️ 无可插入数据，跳过入库")
            return True

        print(f"✅ 待批量插入财务分析数据：{len(df)} 条")

        def to_db_value(v):
            if pd.isna(v):
                return None
            if isinstance(v, (np.floating, np.integer)):
                return v.item()
            return v

        sql = """
        INSERT INTO ktrdata_sector_financial_analysis
        (
            index_full_code, roe, roa, roic, gross_profit_margin,
            debt_to_asset_ratio, current_ratio, quick_ratio, inventory_turnover_ratio,
            accounts_receivable_turnover_ratio, current_assets_turnover_ratio, fixed_assets_turnover_ratio,
            total_assets_turnover_ratio, operating_cycle, dio, dso, operating_revenue_growth_rate,
            operating_income_growth_rate, total_profit_growth_rate, np_parent_company_growth_rate,
            np_excl_non_recurring_growth_rate, roe_growth_rate, dividend_payout_ratio,
            cash_dividend_payout_ratio, basic_earnings_per_share, diluted_earnings_per_share,
            net_assets_per_share, retained_earnings_per_share, capital_reserve_per_share,
            surplus_reserve_per_share, retained_earnings_per_share2, operating_revenue_per_share,
            total_operating_revenue_per_share, dt, status, delete_flag
        )
        VALUES
        (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
        """
        # 'roe': numeric_sum('net_profit_attributable_to_parent')/numeric_sum('total_equity_attributable_to_parent') if numeric_sum('total_equity_attributable_to_parent') != 0 else 0,
        # 'roa': numeric_sum('net_profit')/numeric_sum('total_assets') if numeric_sum('total_assets') != 0 else 0,
        # 'gross_profit_margin': (numeric_sum('operating_revenue')-numeric_sum('operating_costs'))/numeric_sum('operating_revenue') if numeric_sum('operating_revenue') != 0 else 0,
        # 'debt_to_asset_ratio': numeric_sum('total_liabilities')/numeric_sum('total_assets') if numeric_sum('total_assets') != 0 else 0,
        # 'current_ratio': numeric_sum('total_current_assets')/numeric_sum('total_current_liabilities') if numeric_sum('total_current_liabilities') != 0 else 0,
        # 'quick_ratio': (numeric_sum('total_current_assets')-numeric_sum('inventories'))/numeric_sum('total_current_liabilities') if numeric_sum('total_current_liabilities') != 0 else 0,
        # 'inventory_turnover_ratio': numeric_sum('operating_costs')/numeric_sum('inventories') if numeric_sum('inventories') != 0 else 0,
        # 'operating_revenue_growth_rate':numeric_sum('total_operating_revenue')/numeric_sum('last_year_total_operating_revenue')-1 if numeric_sum('last_year_total_operating_revenue') !=0 else 0,        
        # 'operating_income_growth_rate':numeric_sum('operating_revenue')/numeric_sum('last_year_operating_revenue')-1 if numeric_sum('last_year_operating_revenue') !=0 else 0,
        # 'total_profit_growth_rate':numeric_sum('total_profit')/numeric_sum('last_year_total_profit')-1 if numeric_sum('last_year_total_profit') != 0 else 0,
        # 'np_parent_company_growth_rate': numeric_sum('net_profit_attributable_to_parent')/numeric_sum('last_year_net_profit_attributable_to_parent')-1 if numeric_sum('last_year_net_profit_attributable_to_parent')!=0 else 0
            
        params_list = []
        for row in df.itertuples(index=False):
            params_list.append((
                to_db_value(getattr(row, 'index_full_code', None)),
                to_db_value(getattr(row, 'roe', None)),
                to_db_value(getattr(row, 'roa', None)),
                None,  # roic - 投入资本回报率，当前未计算
                to_db_value(getattr(row, 'gross_profit_margin', None)),
                to_db_value(getattr(row, 'debt_to_asset_ratio', None)),
                to_db_value(getattr(row, 'current_ratio', None)),
                to_db_value(getattr(row, 'quick_ratio', None)),
                to_db_value(getattr(row, 'inventory_turnover_ratio', None)),
                None,  # accounts_receivable_turnover_ratio - 应收账款周转率，当前未计算
                None,  # current_assets_turnover_ratio - 流动资产周转率，当前未计算
                None,  # fixed_assets_turnover_ratio - 固定资产周转率，当前未计算
                None,  # total_assets_turnover_ratio - 总资产周转率，当前未计算
                None,  # operating_cycle - 营业周期，当前未计算
                None,  # dio - 存货周转天数，当前未计算
                None,  # dso - 应收账款周转天数，当前未计算
                to_db_value(getattr(row, 'operating_revenue_growth_rate', None)),  # operating_revenue_growth_rate - 营业总收入同比增长率，当前未计算
                to_db_value(getattr(row, 'operating_income_growth_rate', None)),  # operating_income_growth_rate - 营业收入同比增长率，当前未计算
                to_db_value(getattr(row, 'total_profit_growth_rate', None)),  # total_profit_growth_rate - 利润总额同比增长率，当前未计算
                to_db_value(getattr(row, 'np_parent_company_growth_rate', None)),  # np_parent_company_growth_rate - 归属母公司股东的净利润同比增长率，当前未计算
                None,  # np_excl_non_recurring_growth_rate - 扣非净利润同比增长率，当前未计算
                None,  # roe_growth_rate - 净资产收益率同比增长率，当前未计算
                None,  # dividend_payout_ratio - 分红比例，当前未计算
                None,  # cash_dividend_payout_ratio - 现金分红比例，当前未计算
                None,  # basic_earnings_per_share - 基本每股收益，当前未计算
                None,  # diluted_earnings_per_share - 稀释每股收益，当前未计算
                None,  # net_assets_per_share - 每股净资产，当前未计算
                None,  # retained_earnings_per_share - 每股未分配利润，当前未计算
                None,  # capital_reserve_per_share - 每股资本公积金，当前未计算
                None,  # surplus_reserve_per_share - 每股盈余公积金，当前未计算
                None,  # retained_earnings_per_share2 - 每股留存收益，当前未计算
                None,  # operating_revenue_per_share - 每股营业收入，当前未计算
                None,  # total_operating_revenue_per_share - 每股营业总收入，当前未计算
                to_db_value(getattr(row, 'dt', None)),
                1,
                0
            ))

        success = db.insert_ktr_db_batch(sql, params_list)
        if success:
            print(f"✅ 批量插入财务分析数据成功，共 {len(params_list)} 条")
        else:
            print("❌ 批量插入财务分析数据失败")
        return success

    except Exception as e:
        print(f"❌ 批量插入财务分析数据失败: {e}")
        return False


def get_stock_last_year_day():
    last_year_day = date.today() - timedelta(days=365)
    last_year_str = last_year_day.strftime("%Y-%m-%d")
        
    # 首先获取所有股票的资产负债表、利润表、现金流量表去年的数据
    count_sql = f'''
        select count(*) as total_count from (
        select a.stock_code,total_assets,total_liabilities,total_equity_attributable_to_parent,total_current_assets,total_current_liabilities,inventories,b.net_profit,b.net_profit_attributable_to_parent,b.operating_revenue,b.total_operating_revenue,b.operating_costs,b.total_profit from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_probalsheetnew_mrq_s_det_d a
        left join dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_proincstatementnew_ttm_new_s_det_d b
        on a.stock_code = b.stock_code
        where a.dt = '{last_year_str}' and b.dt = '{last_year_str}'
        )
    '''
    

    count_df = db.query_dw(count_sql)
    total_count = count_df.iloc[0]['total_count'] if not count_df.empty else 0

    print(f"总记录数: {total_count}")
    
    # 分批获取数据
    batch_size = 3000
    offset = 0
    all_data = []
    
    while offset < total_count:
        print(f"正在获取第 {offset+1} 到 {min(offset+batch_size, total_count)} 条记录...")
        sql = f'''
            SELECT * FROM (
                select a.stock_code,total_assets,total_liabilities,total_equity_attributable_to_parent,total_current_assets,total_current_liabilities,inventories,b.net_profit,b.net_profit_attributable_to_parent,b.operating_revenue,b.total_operating_revenue,b.operating_costs,b.total_profit,
                ROW_NUMBER() OVER (ORDER BY a.stock_code) AS rn
                from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_probalsheetnew_mrq_s_det_d a
                left join dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_proincstatementnew_ttm_new_s_det_d b
                on a.stock_code = b.stock_code
                where a.dt = '{last_year_str}' and b.dt = '{last_year_str}'
            ) x
            WHERE x.rn > {offset} AND x.rn <= {offset + batch_size}
        '''
        batch_df = db.query_dw(sql)
        
        if not batch_df.empty:
            all_data.append(batch_df)
            print(f"成功获取 {len(batch_df)} 条记录")
            # time.sleep(10)
        else:
            print(f"警告: 第 {offset+1} 到 {min(offset+batch_size, total_count)} 条记录为空")
        
        offset += batch_size
        
        # 添加短暂延迟，避免触发限流
        if offset < total_count:
            time.sleep(1)
    
    # 合并所有批次的数据
    if all_data:
        df_sql = pd.concat(all_data, ignore_index=True)
        print(f"合并完成，共 {len(df_sql)} 条记录")
    else:
        print("所有批次查询结果都为空")
        df_sql = pd.DataFrame()
    return df_sql


def get_stock_daily():
    yesterday = date.today() - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")
    last_year_day = date.today() - timedelta(days=365)
    last_year_str = last_year_day.strftime("%Y-%m-%d")    

    # 首先获取所有股票的资产负债表、利润表、现金流量表
    count_sql = f'''
        select count(*) as total_count from (
        select * from(
        select a.stock_code,total_assets,total_liabilities,total_equity_attributable_to_parent,total_current_assets,total_current_assets,total_current_liabilities,inventories,b.net_profit,b.net_profit_attributable_to_parent,b.operating_revenue,b.total_operating_revenue,b.operating_costs,b.total_profit from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_probalsheetnew_mrq_s_det_d a
        left join dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_proincstatementnew_ttm_new_s_det_d b
        on a.stock_code = b.stock_code
        where a.dt = '{yesterday_str}' and b.dt = '{yesterday_str}'
        )e 
        left join 
        (
        select 
            c.stock_code as last_year_stock_code,
            c.total_assets as last_year_total_assets,
            c.total_liabilities as last_year_total_liabilities,
            c.total_equity_attributable_to_parent as last_year_total_equity_attributable_to_parent,
            c.total_current_assets as last_year_total_current_assets,
            c.total_current_liabilities as last_year_total_current_liabilities,
            c.inventories as last_year_inventories,
            d.net_profit as last_year_net_profit,
            d.net_profit_attributable_to_parent as last_year_net_profit_attributable_to_parent,
            d.operating_revenue as last_year_operating_revenue,
            d.total_operating_revenue as last_year_total_operating_revenue,
            d.operating_costs as last_year_operating_costs,
            d.total_profit as last_year_total_profit 
        from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_probalsheetnew_mrq_s_det_d c
        left join dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_proincstatementnew_ttm_new_s_det_d d
        on c.stock_code = d.stock_code
        where c.dt = '{last_year_str}' and d.dt = '{last_year_str}'
        )f
        on e.stock_code = f.last_year_stock_code
        )
    '''

    count_df = db.query_dw(count_sql)
    total_count = count_df.iloc[0]['total_count'] if not count_df.empty else 0

    print(f"总记录数: {total_count}")
    
    # 分批获取数据
    batch_size = 3000
    offset = 0
    all_data = []
    
   
    while offset < total_count:
        print(f"正在获取第 {offset+1} 到 {min(offset+batch_size, total_count)} 条记录...")
        sql = f'''
            SELECT * FROM (
            select *,ROW_NUMBER() OVER (ORDER BY e.stock_code) AS rn from(
            select a.stock_code,total_assets,total_liabilities,total_equity_attributable_to_parent,total_current_assets,total_current_assets,total_current_liabilities,inventories,b.net_profit,b.net_profit_attributable_to_parent,b.operating_revenue,b.total_operating_revenue,b.operating_costs,b.total_profit from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_probalsheetnew_mrq_s_det_d a
            left join dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_proincstatementnew_ttm_new_s_det_d b
            on a.stock_code = b.stock_code
            where a.dt = '{yesterday_str}' and b.dt = '{yesterday_str}'
            )e 
            left join 
            (
            select 
                c.stock_code as last_year_stock_code,
                c.total_assets as last_year_total_assets,
                c.total_liabilities as last_year_total_liabilities,
                c.total_equity_attributable_to_parent as last_year_total_equity_attributable_to_parent,
                c.total_current_assets as last_year_total_current_assets,
                c.total_current_liabilities as last_year_total_current_liabilities,
                c.inventories as last_year_inventories,
                d.net_profit as last_year_net_profit,
                d.net_profit_attributable_to_parent as last_year_net_profit_attributable_to_parent,
                d.operating_revenue as last_year_operating_revenue,
                d.total_operating_revenue as last_year_total_operating_revenue,
                d.operating_costs as last_year_operating_costs,
                d.total_profit as last_year_total_profit 
            from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_probalsheetnew_mrq_s_det_d c
            left join dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_proincstatementnew_ttm_new_s_det_d d
            on c.stock_code = d.stock_code
            where c.dt = '{last_year_str}' and d.dt = '{last_year_str}'
            )f
            on e.stock_code = f.last_year_stock_code
            ) x
            WHERE x.rn > {offset} AND x.rn <= {offset + batch_size}
        '''
        batch_df = db.query_dw(sql)
        
        if not batch_df.empty:
            all_data.append(batch_df)
            print(f"成功获取 {len(batch_df)} 条记录")
            # time.sleep(10)
        else:
            print(f"警告: 第 {offset+1} 到 {min(offset+batch_size, total_count)} 条记录为空")
        
        offset += batch_size
        
        # 添加短暂延迟，避免触发限流
        if offset < total_count:
            time.sleep(1)
    
    # 合并所有批次的数据
    if all_data:
        df_sql = pd.concat(all_data, ignore_index=True)
        print(f"合并完成，共 {len(df_sql)} 条记录")
    else:
        print("所有批次查询结果都为空")
        df_sql = pd.DataFrame()
    return df_sql


if __name__ == "__main__":
    print("开始获取财务分析数据并写入数据库...")
    ### 获取所有股票的昨日数据和去年同期数据
    all_stock_df = get_stock_daily()
    # print(all_stock_df.head(2))

    # Index(['total_assets', 'total_current_assets', 'last_year_inventories',
    #    'last_year_net_profit', 'last_year_total_assets',
    #    'net_profit_attributable_to_parent', 'last_year_operating_revenue',
    #    'inventories', 'last_year_total_profit', 'operating_costs',
    #    'last_year_total_equity_attributable_to_parent', 'stock_code',
    #    'total_equity_attributable_to_parent', 'total_liabilities',
    #    'last_year_total_liabilities', 'last_year_total_current_assets',
    #    'last_year_net_profit_attributable_to_parent',
    #    'last_year_total_operating_revenue', 'operating_revenue',
    #    'total_operating_revenue', 'last_year_operating_costs',
    #    'last_year_stock_code', 'last_year_total_current_liabilities',
    #    'net_profit', 'total_profit', 'total_current_liabilities', 'rn']

    # 获取所有指数
    all_index_df = get_all_index()
    all_index_code_list = all_index_df.index_code.tolist()  # 获取所有指数代码
    # index_code_list = index_code_list[:20]  # 测试用：限制处理的指数数量
    index_full_code_list = all_index_df.thscode.tolist()
    print(f"总共需要处理 {len(all_index_df)} 个指数的财务分析数据")
        ##### 只选当前的1000多个赛道，扩容后删除
    import sector_1000
    index_code_list,index_full_code_list = sector_1000.get_1000_index()
    print(f"总共需要处理 {len(index_code_list)} 个指数的MA数据")

    final_df = pd.DataFrame()
    
    for code in tqdm(index_code_list):
    #   if code == '000010':
        try:
            result_df = process_daily_index_price(code,index_full_code_list[index_code_list.index(code)],all_stock_df)
            final_df = pd.concat([final_df, result_df], ignore_index=True)
        except:
            print(f"Error processing code: {code}")
   
    selected_columns = [
        'index_full_code', 'roe', 'roa',
        'gross_profit_margin', 'debt_to_asset_ratio', 'current_ratio', 'quick_ratio',
        'inventory_turnover_ratio', 'dt','operating_revenue_growth_rate','operating_income_growth_rate','total_profit_growth_rate','np_parent_company_growth_rate'
    ]
    final_save_df = final_df[selected_columns]
    # print(final_save_df)
    # # time.sleep(100)
    
    

    final_save_df.to_pickle(r'final_sector_fin_probalsheetnew_result.pkl')
    # print(final_save_df.head(2))
    
    # 将数据写入数据库
    insert_financial_analysis(final_save_df)
    
    print("财务分析数据获取和数据库写入完成！")
    

