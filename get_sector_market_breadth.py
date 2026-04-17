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
    # 查询日行情数据 - 基于实际的index_daily_quotation表结构
    mysql_sql = f"""select * from index_daily_quotation a left join sec_basic_info b 
    on a.sec_id = b.sec_id
    where b.thscode = '{index_full_code}' order by td_date desc
    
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
    df_mysql = db.query_ths_db(sql=mysql_sql)
    if df_mysql.empty:
        print(f"指数 {code} 未查询到数据")
        return None
        
    # 确保数据按日期升序排列（从旧到新）
    df_mysql = df_mysql.sort_values('td_date')
    
    # 选择重要字段并重命名以匹配大模型底层数据要求
    df_processed = df_mysql[['td_date', 'open_index', 'high_index', 'low_index', 'latest_index', 'vol', 'trans_amt']].copy()
    df_processed['td_date'] = pd.to_datetime(df_processed['td_date']).dt.strftime('%Y-%m-%d')
    df_processed = df_processed.rename(columns={
        'td_date': 'dt',
        'open_index': 'open',
        'high_index': 'high',
        'low_index': 'low',
        'latest_index': 'close',
        'vol': 'volume',
        'trans_amt': 'amount'
    })
    
    # 确保close列是float类型，避免类型导致计算异常
    df_processed['close'] = pd.to_numeric(df_processed['close'], errors='coerce')
    
    # 取最近一年（按250个交易日近似）数据，并去除空值
    one_year_close = df_processed['close'].tail(250).dropna()

    # 初始化指标（数据不足时保持0）
    days_high_1y = 0
    days_low_1y = 0
    consecutive_up_days = 0
    consecutive_down_days = 0

    if len(one_year_close) > 1:
        # 计算近一年创历史新高次数
        # 计算方法：在近一年窗口内，若“当日收盘价 > 之前所有交易日最高收盘价”记1次，最后求和
        prev_max = one_year_close.cummax().shift(1)
        days_high_1y = int((one_year_close > prev_max).fillna(False).sum())

        # 计算近一年创历史新低次数
        # 计算方法：在近一年窗口内，若“当日收盘价 < 之前所有交易日最低收盘价”记1次，最后求和
        prev_min = one_year_close.cummin().shift(1)
        days_low_1y = int((one_year_close < prev_min).fillna(False).sum())

        # 计算连涨天数
        # 计算方法：从最新交易日开始向前回溯，连续满足“当日收盘价 > 前一日收盘价”的天数
        close_values = one_year_close.to_list()
        for i in range(len(close_values) - 1, 0, -1):
            if close_values[i] > close_values[i - 1]:
                consecutive_up_days += 1
            else:
                break

        # 计算连跌天数
        # 计算方法：从最新交易日开始向前回溯，连续满足“当日收盘价 < 前一日收盘价”的天数
        for i in range(len(close_values) - 1, 0, -1):
            if close_values[i] < close_values[i - 1]:
                consecutive_down_days += 1
            else:
                break

    # 将指标写入最后一行，便于后续汇总
    last_day_idx = df_processed.index[-1]
    df_processed.loc[last_day_idx, 'days_high_1y'] = days_high_1y
    df_processed.loc[last_day_idx, 'days_low_1y'] = days_low_1y
    df_processed.loc[last_day_idx, 'consecutive_up_days'] = consecutive_up_days
    df_processed.loc[last_day_idx, 'consecutive_down_days'] = consecutive_down_days

    # 补充索引标识字段并仅返回最后一行
    df_processed['index_code'] = code
    df_processed['index_full_code'] = index_full_code
    last_day_data = df_processed.iloc[-1:].copy()

    ### 计算所有的数据
    # 查询成份股数据
        
    one_final_df = pd.DataFrame()
    constitutent_mysql = db.query_ths_db(sql=constitutent_sql)
    print(len(constitutent_mysql))
    if len(constitutent_mysql)<=0:
        print(f"指数 {code} 未查询到数据")
        return one_final_df

    combined_df = pd.merge(constitutent_mysql, sql_df, how='left', left_on='constituent_code', right_on='sec_code')
    # print(combined_df)
    # combined_df.to_excel(r'daily_constitutent_test.xlsx')
    # time.sleep(100)
    # onstituents_up_count	指数成份上涨数量
    # constituents_down_count	指数成份下跌数量
    # constituents_limit_up_count	指数成份涨停数量
    #c onstituents_limit_down_count	指数成份跌停数量
    stats = {
        'index_full_code': index_full_code,
        'constituents_up_count': len(combined_df[combined_df['chg_ratio'] > 0]),
        'constituents_down_count': len(combined_df[combined_df['chg_ratio'] < 0]),
        'constituents_limit_up_count': len(combined_df[combined_df['surgedlimit'] == 1]),
        'constituents_limit_down_count': len(combined_df[combined_df['declinelimit'] == 1]),
    }
    one_final_df = pd.DataFrame([stats])
    final_df = pd.merge(last_day_data,one_final_df,how='inner', left_on='index_full_code', right_on='index_full_code')
    return final_df

        
    # except Exception as e:
    #     print(f"处理指数 {code} 数据时发生错误: {e}")
    #     return None
    




def insert_daily_tech_trend(df):
    """将市场宽度指标数据插入到ktrdata_sector_market_breadth表"""
    
    try:
        # 加载市场宽度指标数据
        print(f"✅ 成功加载市场宽度指标数据，共 {len(df)} 条记录")
        
        # 使用db_query模块中的insert_ktr_db函数插入数据

        
        # 将NaN/NaT转换为MySQL可识别的NULL
        def to_db_value(v):
            if pd.isna(v):
                return None
            if isinstance(v, (np.floating, np.integer)):
                return v.item()
            return v

        # 插入数据
        inserted_count = 0

        for _, row in df.iterrows():
            # 构建SQL语句
            sql = """
            INSERT INTO ktrdata_sector_market_breadth
            (index_full_code, days_high_1y, days_low_1y, consecutive_up_days, consecutive_down_days,
             constituents_up_count, constituents_down_count, constituents_limit_up_count, constituents_limit_down_count, dt, status, delete_flag)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            days_high_1y = VALUES(days_high_1y),
            days_low_1y = VALUES(days_low_1y),
            consecutive_up_days = VALUES(consecutive_up_days),
            consecutive_down_days = VALUES(consecutive_down_days),
            constituents_up_count = VALUES(constituents_up_count),
            constituents_down_count = VALUES(constituents_down_count),
            constituents_limit_up_count = VALUES(constituents_limit_up_count),
            constituents_limit_down_count = VALUES(constituents_limit_down_count),
            status = VALUES(status),
            delete_flag = VALUES(delete_flag),
            modified_time = CURRENT_TIMESTAMP
            """
            
            # 准备参数
            params = (
                to_db_value(row.get('index_full_code')),
                to_db_value(row.get('days_high_1y')),
                to_db_value(row.get('days_low_1y')),
                to_db_value(row.get('consecutive_up_days')),
                to_db_value(row.get('consecutive_down_days')),
                to_db_value(row.get('constituents_up_count')),
                to_db_value(row.get('constituents_down_count')),
                to_db_value(row.get('constituents_limit_up_count')),
                to_db_value(row.get('constituents_limit_down_count')),
                to_db_value(row.get('dt')),
                1,  # status 默认为1
                0   # delete_flag 默认为0
            )
            
            # 执行SQL语句
            success = db.insert_ktr_db(sql, params)
            if success:
                inserted_count += 1
        
        print(f"✅ 成功插入 {inserted_count} 条市场宽度指标数据")
        return True
        
    except Exception as e:
        print(f"❌ 插入市场宽度指标数据失败: {e}")
        return False


def get_stock_daily():
    yesterday = date.today() - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")    
    # 首先获取总行数
    count_sql = f'''

        SELECT COUNT(*) AS total_count
    FROM dmc_ll.dmc_jdt_dmcll_ktrdata_stock_quotation_daily_s_det_d
    WHERE dt = (
        SELECT MAX(dt)
        FROM dmc_ll.dmc_jdt_dmcll_ktrdata_stock_quotation_daily_s_det_d
        WHERE dt < CURRENT_DATE
    )
    '''
    

    ###         SELECT COUNT(*) as total_count FROM dmc_ll.dmc_jdt_dmcll_ktrdata_stock_quotation_daily_s_det_d where dt = '{yesterday_str}'  
    
    count_df = db.query_dw(count_sql)
    total_count = count_df.iloc[0]['total_count'] if not count_df.empty else 0
    
    print(f"总记录数: {total_count}")
    
    # 分批获取数据
    batch_size = 5000
    offset = 0
    all_data = []
    
    while offset < total_count:
        print(f"正在获取第 {offset+1} 到 {min(offset+batch_size, total_count)} 条记录...")
        sql = f'''
            SELECT * FROM (
                SELECT
                    t.*,
                    ROW_NUMBER() OVER (ORDER BY t.sec_code) AS rn
                FROM dmc_ll.dmc_jdt_dmcll_ktrdata_stock_quotation_daily_s_det_d t
                WHERE t.dt = (
                                SELECT MAX(dt)
                                FROM dmc_ll.dmc_jdt_dmcll_ktrdata_stock_quotation_daily_s_det_d
                                WHERE dt < CURRENT_DATE
                            )
            ) x
            WHERE x.rn > {offset} AND x.rn <= {offset + batch_size}
        '''

        batch_df = db.query_dw(sql)
        
        if not batch_df.empty:
            all_data.append(batch_df)
            print(f"成功获取 {len(batch_df)} 条记录")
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
    print("开始获取风险指标数据并写入数据库...")
    ### 获取所有股票的日行情数据
    all_stock_df = get_stock_daily()
    # 获取所有指数
    all_index_df = get_all_index()
    all_index_code_list = all_index_df.index_code.tolist()  # 获取所有指数代码
    # index_code_list = index_code_list[:20]  # 测试用：限制处理的指数数量
    index_full_code_list = all_index_df.thscode.tolist()
    print(f"总共需要处理 {len(all_index_df)} 个指数的市场宽度指标数据")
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
    selected_columns = ['index_full_code','days_high_1y', 'days_low_1y', 'consecutive_up_days', 'consecutive_down_days', 'constituents_up_count', 'constituents_down_count',
     'constituents_limit_up_count','constituents_limit_down_count','dt']
    final_save_df = final_df[selected_columns]
    # print(final_save_df)
    # # time.sleep(100)
    
    

    final_save_df.to_pickle(r'final_sector_market_breadth_result.pkl')
    # print(final_save_df.head(2))
    
    # 将数据写入数据库
    insert_daily_tech_trend(final_save_df)
    
    print("风险指标数据获取和数据库写入完成！")
    

