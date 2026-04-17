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
    # combined_df.to_excel(r'fin_combined_df.xlsx')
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

    stats = {
        'index_full_code': index_full_code,
        'report_type': 1,
        'subtotal_cash_inflows_from_operating_activities': numeric_sum('subtotal_cash_inflows_from_operating_activities'),
        'subtotal_cash_outflows_from_operating_activities': numeric_sum('subtotal_cash_outflows_from_operating_activities'),
        'subtotal_cash_inflows_from_investing_activities': numeric_sum('subtotal_cash_inflows_from_investing_activities'),
        'subtotal_cash_outflows_from_investing_activities': numeric_sum('subtotal_cash_outflows_from_investing_activities'),
        'subtotal_cash_inflows_from_financing_activities': numeric_sum('subtotal_cash_inflows_from_financing_activities'),
        'subtotal_cash_outflows_from_financing_activities': numeric_sum('subtotal_cash_outflows_from_financing_activities'),
    }
    yesterday = date.today() - timedelta(days=1)
    stats['dt'] = yesterday.strftime("%Y-%m-%d")
    one_final_df = pd.DataFrame([stats])
    return one_final_df

        
    # except Exception as e:
    #     print(f"处理指数 {code} 数据时发生错误: {e}")
    #     return None
    




def insert_fin_probalsheetnew(df):
    """批量插入板块现金流量表数据到ktrdata_sector_fin_procfstatementnew表"""
    try:
        if df is None or df.empty:
            print("⚠️ 无可插入数据，跳过入库")
            return True

        print(f"✅ 待批量插入资产负债表数据：{len(df)} 条")
        
        def to_db_value(v):
            if pd.isna(v):
                return None
            if isinstance(v, (np.floating, np.integer)):
                return v.item()
            return v

        sql = """
        INSERT INTO ktrdata_sector_fin_procfstatementnew
        (
            index_full_code, subtotal_cash_inflows_from_operating_activities,
            subtotal_cash_outflows_from_operating_activities, subtotal_cash_inflows_from_investing_activities,
            subtotal_cash_outflows_from_investing_activities, subtotal_cash_inflows_from_financing_activities,
            subtotal_cash_outflows_from_financing_activities, dt, status, delete_flag
        )
        VALUES
        (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
        )
        """

        params_list = []
        for row in df.itertuples(index=False):
            params_list.append((
                to_db_value(getattr(row, 'index_full_code', None)),
                to_db_value(getattr(row, 'subtotal_cash_inflows_from_operating_activities', None)),
                to_db_value(getattr(row, 'subtotal_cash_outflows_from_operating_activities', None)),
                to_db_value(getattr(row, 'subtotal_cash_inflows_from_investing_activities', None)),
                to_db_value(getattr(row, 'subtotal_cash_outflows_from_investing_activities', None)),
                to_db_value(getattr(row, 'subtotal_cash_inflows_from_financing_activities', None)),
                to_db_value(getattr(row, 'subtotal_cash_outflows_from_financing_activities', None)),
                to_db_value(getattr(row, 'dt', None)),
                1,
                0
            ))

        success = db.insert_ktr_db_batch(sql, params_list)
        if success:
            print(f"✅ 批量插入成功，共 {len(params_list)} 条")
        else:
            print("❌ 批量插入失败")
        return success

    except Exception as e:
        print(f"❌ 批量插入资产负债表数据失败: {e}")
        return False


    

def get_stock_daily():
    yesterday = date.today() - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")    
    # 首先获取所有股票的资产负债表、利润表、现金流量表
    count_sql = f'''
        SELECT COUNT(*) as total_count
        FROM dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_procfstatementnew_ttm_s_det_d
        WHERE dt = '{yesterday_str}'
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
                SELECT
                    t.*,
                    ROW_NUMBER() OVER (ORDER BY t.stock_code) AS rn
                FROM dmc_ll.dmc_jdt_dmcll_ktrdata_stock_fin_procfstatementnew_ttm_s_det_d t
                WHERE t.dt = '{yesterday_str}'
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
    print("开始获取资产负债表数据并写入数据库...")
    ### 获取所有股票的日行情数据
    all_stock_df = get_stock_daily()

    # 获取所有指数
    all_index_df = get_all_index()
    all_index_code_list = all_index_df.index_code.tolist()  # 获取所有指数代码
    # index_code_list = index_code_list[:20]  # 测试用：限制处理的指数数量
    index_full_code_list = all_index_df.thscode.tolist()
    print(f"总共需要处理 {len(all_index_df)} 个指数的市场负债表数据")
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

    
    
    # yesterday = date.today() - timedelta(days=1)
    # yesterday_str = yesterday.strftime("%Y-%m-%d")
    # final_df['dt'] = yesterday_str
    selected_columns = [
        'index_full_code', 'report_type', 'subtotal_cash_inflows_from_operating_activities',
        'subtotal_cash_outflows_from_operating_activities', 'subtotal_cash_inflows_from_investing_activities',
        'subtotal_cash_outflows_from_investing_activities', 'subtotal_cash_inflows_from_financing_activities',
        'subtotal_cash_outflows_from_financing_activities', 'dt'
    ]
    final_save_df = final_df[selected_columns]
    # print(final_save_df)
    # # time.sleep(100)
    
    

    final_save_df.to_pickle(r'final_sector_fin_probalsheetnew_result.pkl')
    # print(final_save_df.head(2))
    
    # 将数据写入数据库
    insert_fin_probalsheetnew(final_save_df)
    
    print("资产负债表数据获取和数据库写入完成！")
    
