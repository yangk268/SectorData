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
    
    


def process_daily_index_price(code,index_full_code):
    """
    处理指数日度价格数据，计算各种移动平均线和RSI指标
    使用pandas-ta库进行计算
    """
    # 查询日行情数据 - 基于实际的index_daily_quotation表结构
    mysql_sql = f'''
    
    select * from index_daily_quotation a left join sec_basic_info b 
    on a.sec_id = b.sec_id
    where b.thscode = '{index_full_code}' order by a.td_date desc limit 250
    
    '''
    # print(mysql_sql)
    try:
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
        
        # 确保close列是float类型，避免pandas-ta的numba错误
        df_processed['close'] = pd.to_numeric(df_processed['close'], errors='coerce')
        
        # 计算风险指标 - 使用empyrical库
        # 计算日收益率
        df_processed['daily_return'] = df_processed['close'].pct_change()
        
        # 获取最近一年的数据（假设250个交易日为一年）
        one_year_data = df_processed.tail(250)
        
        # 计算风险指标
        if len(one_year_data) > 1 and not one_year_data['daily_return'].isna().all():
            # 计算平均收益率
            avg_return = ep.annual_return(one_year_data['daily_return'], period='daily')
            print(avg_return)
            # 计算年化收益率
            annual_return = ep.annual_return(one_year_data['daily_return'], period='daily')
            
            # 计算年化波动率
            annual_volatility = ep.annual_volatility(one_year_data['daily_return'], period='daily')
            
            # 计算夏普比率（假设无风险利率为0）
            sharpe_ratio = ep.sharpe_ratio(one_year_data['daily_return'], risk_free=0, period='daily')
            
            # 计算最大回撤
            max_drawdown = ep.max_drawdown(one_year_data['daily_return'])
            
            # 计算卡玛比率（年化收益率/最大回撤）
            calmar_ratio = ep.calmar_ratio(one_year_data['daily_return'], period='daily')
            
            # 计算特雷诺比率（不同empyrical版本可能不存在该函数）
            if hasattr(ep, 'treynor_ratio'):
                treynor_ratio = ep.treynor_ratio(one_year_data['daily_return'], risk_free=0, period='daily')
            else:
                treynor_ratio = np.nan
                print(f"警告: empyrical 不支持 treynor_ratio，指数 {code} 的该指标置为空")
            
            # 将这些指标添加到最后一行数据中
            last_day_idx = df_processed.index[-1]
            df_processed.loc[last_day_idx, 'avg_return'] = avg_return
            df_processed.loc[last_day_idx, 'annual_return'] = annual_return
            df_processed.loc[last_day_idx, 'annual_volatility'] = annual_volatility
            df_processed.loc[last_day_idx, 'sharpe_ratio'] = sharpe_ratio
            df_processed.loc[last_day_idx, 'max_drawdown'] = max_drawdown
            df_processed.loc[last_day_idx, 'calmar_ratio'] = calmar_ratio
            df_processed.loc[last_day_idx, 'treynor_ratio'] = treynor_ratio
        
        # 添加指数代码列
        df_processed['index_code'] = code
        df_processed['index_full_code'] = index_full_code
        
        # 只返回最后一天的数据
        last_day_data = df_processed.iloc[-1:].copy()
        
        return last_day_data
        
        return last_day_data
        
    except Exception as e:
        print(f"处理指数 {code} 数据时发生错误: {e}")
        return None
    

def insert_daily_tech_trend():
    """将风险指标数据插入到ktrdata_sector_risk_indicators表"""
    
    try:
        # 加载风险指标数据
        df = pd.read_pickle(r'final_risk_indicators_result.pkl')
        print(f"✅ 成功加载风险指标数据，共 {len(df)} 条记录")
        
        # 连接到KTR数据库
        conn = pymysql.connect(
            host="10.24.58.46",
            port=3306,
            user="r_financial_data",
            password="Ao3Swlxi91g6",
            database="ktr_financial_data",
            charset="utf8mb4",
            connect_timeout=10,
            cursorclass=pymysql.cursors.DictCursor
        )
        
        cursor = conn.cursor()
        
        # 插入数据
        inserted_count = 0

        # 将NaN/NaT转换为MySQL可识别的NULL
        def to_db_value(v):
            if pd.isna(v):
                return None
            if isinstance(v, (np.floating, np.integer)):
                return v.item()
            return v

        for _, row in df.iterrows():
            # 构建SQL语句
            sql = """
            INSERT INTO ktrdata_sector_risk_indicators
            (index_full_code, cycle, avg_yield, avg_yield_yearly, volatility, sharpe, max_retrace, calmar_ratio, treynor, dt, status, delete_flag)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
            cycle = VALUES(cycle),
            avg_yield = VALUES(avg_yield),
            avg_yield_yearly = VALUES(avg_yield_yearly),
            volatility = VALUES(volatility),
            sharpe = VALUES(sharpe),
            max_retrace = VALUES(max_retrace),
            calmar_ratio = VALUES(calmar_ratio),
            treynor = VALUES(treynor),
            status = VALUES(status),
            delete_flag = VALUES(delete_flag),
            modified_time = CURRENT_TIMESTAMP
            """
            
            # 执行SQL语句
            cursor.execute(sql, (
                to_db_value(row.get('index_full_code')),
                'daily',  # cycle 默认为日周期
                to_db_value(row.get('avg_return')),
                to_db_value(row.get('annual_return')),
                to_db_value(row.get('annual_volatility')),
                to_db_value(row.get('sharpe_ratio')),
                to_db_value(row.get('max_drawdown')),
                to_db_value(row.get('calmar_ratio')),
                to_db_value(row.get('treynor_ratio')),
                to_db_value(row.get('dt')),
                1,  # status 默认为1
                0   # delete_flag 默认为0
            ))
            
            inserted_count += 1
        
        conn.commit()
        conn.close()
        print(f"✅ 成功插入 {inserted_count} 条风险指标数据")
        
    except Exception as e:
        print(f"❌ 插入风险指标数据失败: {e}")


def ge_all_stock_daily():

    
    return


if __name__ == "__main__":
    print("开始获取风险指标数据并写入数据库...")
    
    # 获取所有指数
    all_index_df = get_all_index()
    all_index_code_list = all_index_df.index_code.tolist()  # 获取所有指数代码
    # index_code_list = index_code_list[:20]  # 测试用：限制处理的指数数量
    index_full_code_list = all_index_df.thscode.tolist()

    print(f"总共需要处理 {len(all_index_df)} 个指数的风险指标数据")
    
    ##### 只选当前的1000多个赛道，扩容后删除
    import sector_1000
    index_code_list,index_full_code_list = sector_1000.get_1000_index()
    print(f"总共需要处理 {len(index_code_list)} 个指数的MA数据")

    final_df = pd.DataFrame()
    
    for code in tqdm(index_code_list):
    #   if code == '000010':
        try:
            result_df = process_daily_index_price(code,index_full_code_list[index_code_list.index(code)])
            final_df = pd.concat([final_df, result_df], ignore_index=True)
        except:
            print(f"Error processing code: {code}")

    

    yesterday = date.today() - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")
    final_df['dt'] = yesterday_str
    selected_columns = ['index_full_code','avg_return', 'annual_return', 'annual_volatility', 'sharpe_ratio', 'max_drawdown', 'calmar_ratio', 'treynor_ratio','dt']
    final_save_df = final_df[selected_columns]
    

    final_save_df.to_pickle(r'final_risk_indicators_result.pkl')
    print(final_save_df.head(2))
    
    # 将数据写入数据库
    insert_daily_tech_trend()
    
    print("风险指标数据获取和数据库写入完成！")