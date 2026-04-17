import numpy as np
import pandas as pd
import db_query as db
import time

pd.set_option('display.max_rows', 100)  # 限制显示行数
pd.set_option('display.max_columns', None)  # 显示所有列
pd.set_option('display.width', None)  # 不限制显示宽度
pd.set_option('display.max_colwidth', 50)  # 限制列宽

def get_index_constituents_weights(limit_indices=100):
    """
    获取指数成份股信息及权重，包括：
    - 成份股具体代码和名称
    - 成份股在指数中的权重
    - 上市日期等相关信息
    """
    
    print("开始获取指数成份股及权重信息...")
    
    # 1. 获取指数基本信息（限制数量）
    print("1. 获取指数基本信息...")
    index_sql = f"""
    SELECT 
        a.index_id, 
        a.index_code, 
        a.index_name, 
        a.index_short_name,
        b.thscode as index_thscode
    FROM index_basic_info a 
    LEFT JOIN sec_basic_info b ON a.index_id = b.sec_issuer_id
    LIMIT {limit_indices}
    """
    df_index = db.query_ths_db(sql=index_sql)
    print(f"获取到 {len(df_index)} 个指数")
    
    if len(df_index) == 0:
        print("❌ 未获取到任何指数数据")
        return None
    
    
def get_index():
    ##获取所有的指数
    index_sql = "select DISTINCT index_id from index_latest_stocks"
    df_index = db.query_ths_db(sql=index_sql)
    ##分批获取每一个指数的成份股
    index_id_list = df_index["index_id"].tolist()
    for index_id in index_id_list:
        print(index_id)
        constitutent_sql = f"""select e.*,f.wgt as constituent_weight from(
            select c.*,d.thscode as constituent_code,d.sec_short_name_cn as constituent_name from (
                select a.*,b.sec_issuer_id,b.thscode as index_full_code,b.sec_short_name_cn as index_short_name from index_latest_stocks a
                left join sec_basic_info b on a.index_id = b.sec_issuer_id
                where index_id = '{index_id}'
            )c
            left join sec_basic_info d on c.constituent_sec_id = d.sec_id
        ) e
        left join index_weight f on e.constituent_sec_id = f.constituent_sec_id
        where f.index_id = '{index_id}'
        AND f.td_date = (
            SELECT MAX(td_date)
            FROM index_weight
            WHERE index_id = '{index_id}'
        )"""
        constitutent_df = db.query_ths_db(sql=constitutent_sql)
        print(f"获取到指数 {index_id} 的 {len(constitutent_df)} 条成份股数据")
        
        if not constitutent_df.empty:
            # 准备插入ktrdata_sector_constituent_info表的数据
            insert_df = pd.DataFrame()
            
            # 映射字段
            insert_df['index_full_code'] = constitutent_df['index_full_code']
            insert_df['index_name'] = constitutent_df['index_short_name']
            insert_df['constituent_code'] = constitutent_df['constituent_code']
            insert_df['constituent_name'] = constitutent_df['constituent_name']
            insert_df['constituent_weight'] = constitutent_df.get('constituent_weight', None)  # 权重可能为空
            
            # 设置默认日期为当前日期
            insert_df['dt'] = pd.Timestamp.now().date()
            
            # 确保必需字段不为空
            insert_df['status'] = 1
            insert_df['delete_flag'] = 0
            
            # 插入数据到ktr数据库
            if not insert_df.empty:
                try:
                    # 先删除该指数的现有数据
                    # delete_sql = f"DELETE FROM ktrdata_sector_constituent_info WHERE index_full_code = '{constitutent_df.iloc[0]['index_full_code']}'"
                    # db.insert_ktr_db(delete_sql)
                    
                    # 批量插入数据
                    insert_data_to_ktr(insert_df)
                    print(f"成功插入 {len(insert_df)} 条数据到 ktrdata_sector_constituent_info 表")
                except Exception as e:
                    print(f"插入数据时出错: {e}")
        
        time.sleep(1)  # 减小等待时间

def insert_data_to_ktr(df):
    """将数据插入到ktr数据库的ktrdata_sector_constituent_info表"""
    if df.empty:
        return
    
    # 构建插入SQL
    insert_sql = """
    INSERT INTO ktrdata_sector_constituent_info
    (index_full_code, index_name, constituent_code, constituent_name, constituent_weight, dt, status, delete_flag)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    """
    
    # 准备参数列表
    params_list = []
    for _, row in df.iterrows():
        # 处理空值
        index_full_code = row['index_full_code'] if pd.notna(row['index_full_code']) else None
        index_name = row['index_name'] if pd.notna(row['index_name']) else None
        constituent_code = row['constituent_code'] if pd.notna(row['constituent_code']) else None
        constituent_name = row['constituent_name'] if pd.notna(row['constituent_name']) else None
        constituent_weight = row['constituent_weight'] if pd.notna(row['constituent_weight']) else None
        dt = row['dt'] if pd.notna(row['dt']) else pd.Timestamp.now().date()
        status = row['status'] if 'status' in row and pd.notna(row['status']) else 1
        delete_flag = row['delete_flag'] if 'delete_flag' in row and pd.notna(row['delete_flag']) else 0
        
        params = (index_full_code, index_name, constituent_code, constituent_name,
                 constituent_weight, dt, status, delete_flag)
        params_list.append(params)
    
    # 批量插入
    if params_list:
        success = db.insert_ktr_db_batch(insert_sql, params_list)
        if success:
            print(f"批量插入 {len(params_list)} 条数据成功")
        else:
            print("批量插入失败，尝试逐条插入...")
            # 如果批量插入失败，尝试逐条插入
            for params in params_list:
                success = db.insert_ktr_db(insert_sql, params)
                if not success:
                    print(f"单条插入失败: {params}")
        





if __name__ == "__main__":

    
    # 获取所有有最新成份股的指数
    get_index()

