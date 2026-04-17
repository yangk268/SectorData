import numpy as np
import pandas as pd
import ta as ta
import db_query as db
from datetime import timedelta, date
import time
import empyrical as ep
from tqdm import tqdm
import pymysql
import sector_1000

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
    df_mysql = db.query_ths_db(sql=mysql_sql)
    print(df_mysql.head(1))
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
    mysql_sql = f"""
    
    select * from index_daily_quotation a left join sec_basic_info b 
    on a.sec_id = b.sec_id
    where b.thscode = '{index_full_code}' order by a.td_date desc limit 250


    """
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
        
        # 计算各种移动平均线 - 使用ta库
        # 注意：由于我们只有250天的数据，MA250只能计算最后一天的一个值
        df_processed['ma_5'] = ta.trend.sma_indicator(df_processed['close'], window=5)
        df_processed['ma_10'] = ta.trend.sma_indicator(df_processed['close'], window=10)
        df_processed['ma_20'] = ta.trend.sma_indicator(df_processed['close'], window=20)
        df_processed['ma_30'] = ta.trend.sma_indicator(df_processed['close'], window=30)
        df_processed['ma_60'] = ta.trend.sma_indicator(df_processed['close'], window=60)
        df_processed['ma_120'] = ta.trend.sma_indicator(df_processed['close'], window=120)
        df_processed['ma_250'] = ta.trend.sma_indicator(df_processed['close'], window=250)
        
        # 计算RSI指标 (6, 12, 24天) - 使用ta库
        df_processed['rsi_6'] = ta.momentum.rsi(df_processed['close'], window=6)
        df_processed['rsi_12'] = ta.momentum.rsi(df_processed['close'], window=12)
        df_processed['rsi_24'] = ta.momentum.rsi(df_processed['close'], window=24)
        
        # 计算MACD指标 - 使用ta库
        df_processed['macd_dea'] = ta.trend.macd(df_processed['close'])
        df_processed['macd_diff'] = ta.trend.macd_signal(df_processed['close'])
        df_processed['macd_macd'] = ta.trend.macd_diff(df_processed['close'])
        
        # 计算KDJ指标 - 使用ta库
        # 计算%K和%D
        stoch = ta.momentum.StochasticOscillator(df_processed['high'], df_processed['low'], df_processed['close'])
        df_processed['kdj_k'] = stoch.stoch()
        df_processed['kdj_d'] = stoch.stoch_signal()
        
        # 计算J线: J = 3*K - 2*D
        df_processed['kdj_j'] = 3 * df_processed['kdj_k'] - 2 * df_processed['kdj_d']
        
        # 计算BOLL指标 - 使用ta库
        bb_indicator = ta.volatility.BollingerBands(df_processed['close'])
        df_processed['boll_upper'] = bb_indicator.bollinger_hband()
        df_processed['boll_mid'] = bb_indicator.bollinger_mavg()
        df_processed['boll_lower'] = bb_indicator.bollinger_lband()
        
        # 计算乖离率(BIAS) - 使用ta库
        df_processed['bias'] = ta.trend.sma_indicator(df_processed['close'], window=20)
        df_processed['bias'] = (df_processed['close'] - df_processed['bias']) / df_processed['bias'] * 100
        
        # 添加指数代码列
        df_processed['index_code'] = code
        df_processed['index_fulll_code'] = index_full_code
        
        
        # 只返回最后一天的数据
        last_day_data = df_processed.iloc[-1:].copy()
        
        return last_day_data
        
    except Exception as e:
        print(f"处理指数 {code} 数据时发生错误: {e}")
        return None
    

def insert_daily_tech_trend():
    """将技术指标数据插入到ktrdata_sector_daily_tech_trend表"""

    def to_mysql_value(v):
        """将NaN/NaT/Inf及字符串nan转换为MySQL可接受的None"""
        if v is None:
            return None

        # 兼容 Decimal('NaN') 等对象
        try:
            if hasattr(v, 'is_nan') and v.is_nan():
                return None
        except Exception:
            pass

        # 兼容字符串形式的空值
        if isinstance(v, str):
            if v.strip().lower() in ('nan', 'nat', 'none', 'null', ''):
                return None
            return v

        try:
            if pd.isna(v):
                return None
        except Exception:
            pass

        if isinstance(v, (float, np.floating)) and np.isinf(v):
            return None

        if isinstance(v, pd.Timestamp):
            return None if pd.isna(v) else v.to_pydatetime()

        return v

    conn = None
    try:
        # 加载技术指标数据
        df = pd.read_pickle(r'final_ma_result.pkl')
        print(f"✅ 成功加载技术指标数据，共 {len(df)} 条记录")

        # 先把无穷值转成NaN，再把所有缺失值统一转为None（避免传入MySQL的nan）
        df = df.replace([np.inf, -np.inf], np.nan)
        df = df.astype(object).where(pd.notna(df), None)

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

        # 构建SQL语句
        sql = """
        INSERT INTO ktrdata_sector_daily_tech_trend 
        (index_full_code, ma_5, ma_10, ma_20, ma_30, ma_60, ma_120, ma_250, 
         rsi_6, rsi_12, rsi_24, macd_diff, macd_dea, macd_macd, 
         kdj_k, kdj_d, kdj_j, bias, boll_mid, boll_upper, boll_lower, dt, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
        ma_5 = VALUES(ma_5),
        ma_10 = VALUES(ma_10),
        ma_20 = VALUES(ma_20),
        ma_30 = VALUES(ma_30),
        ma_60 = VALUES(ma_60),
        ma_120 = VALUES(ma_120),
        ma_250 = VALUES(ma_250),
        rsi_6 = VALUES(rsi_6),
        rsi_12 = VALUES(rsi_12),
        rsi_24 = VALUES(rsi_24),
        macd_diff = VALUES(macd_diff),
        macd_dea = VALUES(macd_dea),
        macd_macd = VALUES(macd_macd),
        kdj_k = VALUES(kdj_k),
        kdj_d = VALUES(kdj_d),
        kdj_j = VALUES(kdj_j),
        bias = VALUES(bias),
        boll_mid = VALUES(boll_mid),
        boll_upper = VALUES(boll_upper),
        boll_lower = VALUES(boll_lower),
        modified_time = CURRENT_TIMESTAMP
        """

        value_fields = [
            'index_fulll_code', 'ma_5', 'ma_10', 'ma_20', 'ma_30', 'ma_60', 'ma_120', 'ma_250',
            'rsi_6', 'rsi_12', 'rsi_24', 'macd_diff', 'macd_dea', 'macd_macd',
            'kdj_k', 'kdj_d', 'kdj_j', 'bias', 'boll_mid', 'boll_upper', 'boll_lower', 'dt'
        ]

        # 插入数据
        inserted_count = 0
        for row_idx, row in df.iterrows():
            params = tuple(to_mysql_value(row.get(col)) for col in value_fields) + (1,)

            try:
                cursor.execute(sql, params)
                inserted_count += 1
            except Exception as row_err:
                print(f"❌ 行插入失败 row_idx={row_idx}, index_full_code={row.get('index_fulll_code')}, 错误={row_err}")
                print(f"失败参数预览: {params}")
                raise

        conn.commit()
        print(f"✅ 成功插入 {inserted_count} 条技术指标数据")

    except Exception as e:
        if conn:
            conn.rollback()
        print(f"❌ 插入技术指标数据失败: {e}")
    finally:
        if conn:
            conn.close()




if __name__ == "__main__":
    print("开始获取技术指标数据并写入数据库...")
    

    # 获取所有指数
    all_index_df = get_all_index()
    all_index_code_list = all_index_df.index_code.tolist()  # 获取所有指数代码
    # index_code_list = index_code_list[:20]  # 测试用：限制处理的指数数量
    index_full_code_list = all_index_df.thscode.tolist()

    print(f"总共需要处理 {len(all_index_df)} 个指数的MA数据")
     
    final_df = pd.DataFrame()
    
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
    # yesterday_str = '2026-04-10'

    final_df['dt'] = yesterday_str
    selected_columns = ['index_fulll_code','ma_5', 'ma_10', 'ma_20', 'ma_30', 'ma_60', 'ma_120', 'ma_250', 
    'rsi_6','rsi_12','rsi_24','macd_diff','macd_dea','macd_macd','kdj_k','kdj_d','kdj_j','bias',
    'boll_mid','boll_upper','boll_lower','dt']
    final_save_df = final_df[selected_columns]

    final_save_df.to_pickle(r'final_ma_result.pkl')
    print(final_save_df.head(2))
    
    # 将数据写入数据库
    insert_daily_tech_trend()
    
    print("技术指标数据获取和数据库写入完成！")