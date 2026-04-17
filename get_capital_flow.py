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
    # print(mysql_sql)
    # try:        
    one_final_df = pd.DataFrame()
    constitutent_mysql = db.query_ths_db(sql=constitutent_sql)
    if len(constitutent_mysql)<=0:
        print(f"指数 {code} 未查询到数据")
        return one_final_df
    combined_df = pd.merge(constitutent_mysql, sql_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('_const', '_sql'))

    def numeric_sum(col_name):
        if col_name not in combined_df.columns:
            print(f"警告: 列 '{col_name}' 不存在于combined_df中")
            return 0
        try:
            series = pd.to_numeric(combined_df[col_name], errors='coerce').fillna(0)
            return series.sum()
        except Exception as e:
            print(f"计算列 '{col_name}' 的和时出错: {e}")
            print(f"列 '{col_name}' 的数据类型: {combined_df[col_name].dtype}")
            print(f"列 '{col_name}' 的前5个值: {combined_df[col_name].head()}")
            return 0

    # 计算财务比率
    def calculate_ratio(numerator_func, denominator_func):
        """计算比率，处理除零情况"""
        denominator = denominator_func()
        if denominator == 0:
            return 0
        return numerator_func() / denominator

    def get_sum(field_name):
        return lambda: numeric_sum(field_name)
    # print(combined_df)
    # combined_df.to_excel(r'fin_analyse_combined_df.xlsx')
    # time.sleep(1000)
    # time.sleep(100)
    
    # # 打印列名和数据类型，用于调试
    # print("constitutent_mysql列名:", constitutent_mysql.columns.tolist())
    # print("sql_df列名:", sql_df.columns.tolist())
    # print("合并后combined_df列名:", combined_df.columns.tolist())
    
    # # 检查所需字段是否存在，处理可能的列名后缀
    # required_fields = ['totalmv', 'negotiablemv', 'freefloatsmv', 'totalashare', 'afloats', 'total_equity_attributable_to_parent', 'net_profit_attributable_to_parent', 'operating_revenue', 'net_cash_flows_from_operating_activities1']
    # missing_fields = []
    # for field in required_fields:
    #     if field in combined_df.columns:
    #         print(f"字段 '{field}' 存在于combined_df中")
    #     elif f"{field}_sql" in combined_df.columns:
    #         print(f"字段 '{field}_sql' 存在于combined_df中，将重命名为 '{field}'")
    #         combined_df[field] = combined_df[f"{field}_sql"]
    #     else:
    #         missing_fields.append(field)
    
    # if missing_fields:
    #     print(f"警告: 以下字段在combined_df中不存在: {missing_fields}")
    #     # 尝试从sql_df中获取这些字段
    #     for field in missing_fields:
    #         if field in sql_df.columns:
    #             combined_df[field] = sql_df[field]
    #             print(f"已从sql_df中添加字段 '{field}'")
    
    # print("totalmv列的数据类型:", combined_df['totalmv'].dtype if 'totalmv' in combined_df.columns else "列不存在")
    # print("totalmv列的前5个值:", combined_df['totalmv'].head() if 'totalmv' in combined_df.columns else "列不存在")
    
    # 定义获取字段值的函数
    # print(combined_df['totalmv'].sum())
    # print(numeric_sum('totalmv'))
    # time.sleep(1000)
    # print(combined_df['freefloatsmv'].sum())
    # print(numeric_sum('totalmv'))
    # print(numeric_sum('negotiablemv'))
    # print(numeric_sum('freefloatsmv'))
    # print(numeric_sum('totalashare'))
    # print(numeric_sum('afloats'))
    # print(numeric_sum('totalmv')/numeric_sum('net_profit_attributable_to_parent') if numeric_sum('net_profit_attributable_to_parent') != 0 else 0)
    # print(numeric_sum('totalmv') / numeric_sum('total_equity_attributable_to_parent') if numeric_sum('total_equity_attributable_to_parent') != 0 else 0)
    # print(numeric_sum('totalmv') / numeric_sum('operating_revenue') if numeric_sum('operating_revenue') != 0 else 0)
    # print(numeric_sum('totalmv') / numeric_sum('net_cash_flows_from_operating_activities1') if numeric_sum('net_cash_flows_from_operating_activities1')!=0 else 0)
    # time.sleep(100)
# index_full_code	指数全码
# capital_inflow	资金流入
# capital_outflow	资金流出
# capital_net_inflow	资金净流入
# large_net_buy_amt	特大单净买入金额
# big_net_buy_amt	大单净买入金额
# middle_net_buy_amt	中单净买入金额
# small_net_buy_amt	小单净买入金额
# dt	日期

    stats = {
        'index_full_code': index_full_code,
        'capital_inflow': numeric_sum('capital_inflow'),
        'capital_outflow': numeric_sum('capital_outflow'),
        'capital_net_inflow': numeric_sum('capital_net_inflow'),
        'large_net_buy_amt': numeric_sum('large_net_buy_amt'),
        'big_net_buy_amt': numeric_sum('big_net_buy_amt'),
        'middle_net_buy_amt': numeric_sum('middle_net_buy_amt'),
        'small_net_buy_amt': numeric_sum('small_net_buy_amt')
    }
    # print(stats)
    yesterday = date.today() - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")
    # yesterday_str = '2026-04-10'    

    stats['dt'] = yesterday_str
    one_final_df = pd.DataFrame([stats])
    # print(one_final_df)

    return one_final_df

        
    # except Exception as e:
    #     print(f"处理指数 {code} 数据时发生错误: {e}")
    #     return None
    


def insert_sector_quotation_daily_ei(df):
    """批量插入板块日估值指标数据到ktrdata_sector_quotation_daily_ei表"""
    try:
        if df is None or df.empty:
            print("⚠️ 无可插入数据，跳过入库")
            return True

        print(f"✅ 待批量插入日估值指标数据：{len(df)} 条")

        def to_db_value(v):
            if pd.isna(v):
                return None
            if isinstance(v, (np.floating, np.integer)):
                return v.item()
            return v

        # 'index_full_code': index_full_code,
        # 'capital_inflow': numeric_sum('capital_inflow'),
        # 'capital_outflow': numeric_sum('capital_outflow'),
        # 'capital_net_inflow': numeric_sum('capital_net_inflow'),
        # 'large_net_buy_amt': numeric_sum('large_net_buy_amt'),
        # 'big_net_buy_amt': numeric_sum('big_net_buy_amt'),
        # 'middle_net_buy_amt': numeric_sum('middle_net_buy_amt'),
        # 'small_net_buy_amt': numeric_sum('small_net_buy_amt')


        sql = """
        INSERT INTO ktrdata_sector_capital_flow
        (
            index_full_code, 
            capital_inflow, 
            capital_outflow,
            capital_net_inflow,
            large_net_buy_amt,
            big_net_buy_amt,
            middle_net_buy_amt,
            small_net_buy_amt,
            dt, 
            status, 
            delete_flag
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
                to_db_value(getattr(row, 'capital_inflow', None)),
                to_db_value(getattr(row, 'capital_outflow', None)),
                to_db_value(getattr(row, 'capital_net_inflow', None)),
                to_db_value(getattr(row, 'large_net_buy_amt', None)),
                to_db_value(getattr(row, 'big_net_buy_amt', None)),
                to_db_value(getattr(row, 'middle_net_buy_amt', None)),
                to_db_value(getattr(row, 'small_net_buy_amt', None)),
                to_db_value(getattr(row, 'dt', None)),
                1,
                0
            ))

        success = db.insert_ktr_db_batch(sql, params_list)
        if success:
            print(f"✅ 批量插入日估值指标数据成功，共 {len(params_list)} 条")
        else:
            print("❌ 批量插入日估值指标数据失败")
        return success

    except Exception as e:
        print(f"❌ 批量插入日估值指标数据失败: {e}")
        return False

def get_stock_daily():
    yesterday = date.today() - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")    
    # yesterday_str = '2026-04-10'

    # 首先获取所有股票的资产负债表、利润表、现金流量表
    count_sql = f'''
        select count(*) as total_count from (
        select 
        sec_code,
        capital_inflow,
        capital_outflow,
        capital_net_inflow,
        large_net_buy_amt,
        big_net_buy_amt,
        middle_net_buy_amt,
        small_net_buy_amt from 
        dmc_ll.dmc_jdt_dmcll_ktrdata_stock_capital_flow_s_det_d 
        where dt = '{yesterday_str}'

        )
    '''

    # profit_sql = f'''
    #     SELECT COUNT(*) as total_count FROM select * from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_proincstatementnew_ttm_new_s_det_d where dt = '{yesterday_str}'
    # '''
    # cash_sql = f'''
    # SELECT COUNT(*) as total_count FROM select * from dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_procfstatementnew_ttm_s_det_d where dt = '{yesterday_str}'
    # '''
    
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


            select 
            sec_code,
            capital_inflow,
            capital_outflow,
            capital_net_inflow,
            large_net_buy_amt,
            big_net_buy_amt,
            middle_net_buy_amt,
            small_net_buy_amt,
            ROW_NUMBER() OVER (ORDER BY sec_code) AS rn from 
            dmc_ll.dmc_jdt_dmcll_ktrdata_stock_capital_flow_s_det_d 
            where dt = '{yesterday_str}'

            ) x
            WHERE x.rn > {offset} AND x.rn <= {offset + batch_size}
        '''
        # print(sql)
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
    ### 获取所有股票的日行情数据
    all_stock_df = get_stock_daily()
    # print(all_stock_df.head(2))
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

    # print(final_df.columns)
    # time.sleep(1000)
    # yesterday = date.today() - timedelta(days=1)
    # yesterday_str = yesterday.strftime("%Y-%m-%d")
    # final_df['dt'] = yesterday_str

    # print(final_df)


    selected_columns = [
        'index_full_code', 'capital_inflow', 'capital_outflow',
        'capital_net_inflow', 'large_net_buy_amt', 'big_net_buy_amt',
        'middle_net_buy_amt', 'small_net_buy_amt', 'dt'
    ]
    final_save_df = final_df[selected_columns]
    # print(final_save_df)
    # # time.sleep(100)
    
    

    final_save_df.to_pickle(r'final_sector_quotation_daily_ei_result.pkl')
    # print(final_save_df.head(2))
    
    # 将数据写入数据库
    insert_sector_quotation_daily_ei(final_save_df)
    
    print("日估值指标数据获取和数据库写入完成！")
    

