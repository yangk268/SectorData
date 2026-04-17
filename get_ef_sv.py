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
    # mysql_sql = f"select a.*,b.thscode,b.sec_issuer_id from index_daily_quotation a left join sec_basic_info b on a.sec_id = b.sec_id where a.td_date = '2026-03-27 00:00:00' "
    df_mysql = db.query_ths_db(sql=mysql_sql)
    # 添加昨天的日期列

    df_mysql['dt'] = yesterday_str
    return df_mysql



# 获取所有有日线行情的指数代码
def get_all_index_code():
    sql = "select a.*,b.is_listing,b.thscode from index_basic_info a left join sec_basic_info b\
        on a.index_id = b.sec_issuer_id "
    df = db.query_ths_db(sql=sql)
    # print(df.head(10))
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
    one_final_df = pd.DataFrame()
    constitutent_mysql = db.query_ths_db(sql=constitutent_sql)
    constitutent_num = len(constitutent_mysql)
    if len(constitutent_mysql)<=0:
        print(f"指数 {code} 未查询到数据")
        return one_final_df
    combined_df = pd.merge(constitutent_mysql, sql_df, how='left', left_on='constituent_code', right_on='sec_code')
    having_data_num = len(combined_df[combined_df['annual'].notna()])
    def numeric_sum(df,col_name):
        if col_name not in df.columns:
            return 0
        series = pd.to_numeric(df[col_name], errors='coerce').fillna(0)
        return series.sum()

    def numeric_mean(df,col_name):
        if col_name not in df.columns:
            return 0
        series = pd.to_numeric(df[col_name], errors='coerce').fillna(0)
        return series.mean() 
    
    # 计算财务比率
    def calculate_ratio(numerator_func, denominator_func):
        """计算比率，处理除零情况"""
        denominator = denominator_func()
        if denominator == 0:
            return 0
        return numerator_func() / denominator
    
    new_roe_df = combined_df.dropna(subset=['mean_fore_owner_equity', 'mean_fore_np'])
    combined_df.to_excel(r'forcast_df.xlsx')
    # 定义获取字段值的函数
    def get_sum(field_name):
        return lambda: numeric_sum(field_name)
    yesterday = date.today() - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")
    year_str = yesterday_str[:4]
    stats = {
        'index_full_code': index_full_code,
        'constituent_num': constitutent_num,
        'forecast_num': having_data_num,
        'forecast_reporting_period':year_str+"-12-31",
        # 预测数据计算
        'forecast_eps_ttm': numeric_mean(combined_df,'mean_fore_eps'),
        'forecast_operating_revenue_ttm': numeric_sum(combined_df,'mean_fore_revenue'),
        'forecast_np_parent_company_ttm': numeric_sum(combined_df,'mean_fore_np'),
        'forecast_roe':numeric_sum(new_roe_df,'mean_fore_np')/numeric_sum(new_roe_df,'mean_fore_owner_equity') if len(new_roe_df)>0 else 0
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
        INSERT INTO ktrdata_sector_ef_sv
        (
            index_full_code, constituent_num, forecast_num,forecast_reporting_period,forecast_eps_ttm,forecast_operating_revenue_ttm,forecast_np_parent_company_ttm,
            forecast_roe,dt, status, delete_flag
        )
        VALUES
        (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
        """    
        params_list = []
        for row in df.itertuples(index=False):
            params_list.append((
                to_db_value(getattr(row, 'index_full_code', None)),
                to_db_value(getattr(row, 'constituent_num', None)),
                to_db_value(getattr(row, 'forecast_num', None)),
                to_db_value(getattr(row, 'forecast_reporting_period', None)),
                to_db_value(getattr(row, 'forecast_eps_ttm', None)),
                to_db_value(getattr(row, 'forecast_operating_revenue_ttm', None)),
                to_db_value(getattr(row, 'forecast_np_parent_company_ttm', None)),
                to_db_value(getattr(row, 'forecast_roe', None)),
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
    # yesterday_str = '2026-04-10'
    year_str = yesterday_str[:4]
    # 首先获取所有股票的资产负债表、利润表、现金流量表
    count_sql = f'''
        select count(*) as total_count from (
        select * from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_ef_sv_s_sum_d
        where dt = '{yesterday_str}'
        and annual = '{year_str}'
        )
    '''
    # print(count_sql)
    count_df = db.query_dw(count_sql)
    total_count = count_df.iloc[0]['total_count'] if not count_df.empty else 0
    print(f"总记录数: {total_count}")
    # time.sleep(100)
    # 分批获取数据
    batch_size = 3000
    offset = 0
    all_data = []
    
   
    while offset < total_count:
        print(f"正在获取第 {offset+1} 到 {min(offset+batch_size, total_count)} 条记录...")
        sql = f'''
            SELECT * FROM (
            select *,ROW_NUMBER() OVER (ORDER BY sec_code) AS rn from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_ef_sv_s_sum_d
            where dt = '{yesterday_str}'
            and annual = '{year_str}'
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
    # print(all_stock_df)
    # time.sleep(100)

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
    # print(final_df.head(2))
    # time.sleep(100)
    selected_columns = [
        'index_full_code', 'constituent_num', 'forecast_num',
        'forecast_reporting_period', 'forecast_eps_ttm', 'forecast_operating_revenue_ttm', 'forecast_np_parent_company_ttm',
        'forecast_roe', 'dt'
    ]
    final_save_df = final_df[selected_columns]
    
    # 将数据写入数据库
    insert_financial_analysis(final_save_df)
    
    print("财务分析数据获取和数据库写入完成！")
    
