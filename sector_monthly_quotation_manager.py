#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
板块月行情数据管理器：获取指数月度价格数据并写入数据库
"""

import pymysql
import pandas as pd
import os
import sys
from datetime import date, timedelta, datetime
import numpy as np
import time

pd.set_option('display.max_rows', None)  # 显示所有行
pd.set_option('display.max_columns', None)  # 显示所有列
pd.set_option('display.width', None)  # 不限制显示宽度
pd.set_option('display.max_colwidth', None)  # 不限制列宽

# 添加脚本所在目录到Python路径，以便导入db_query
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# 尝试导入db_query模块
try:
    import db_query as db
    DB_AVAILABLE = True
except ImportError:
    print("警告: 无法导入db_query模块")
    DB_AVAILABLE = False

# 数据库配置
DB_CONFIG = {
    'host': os.environ.get('DB_HOST', '10.24.58.46'),
    'port': int(os.environ.get('DB_PORT', 3306)),
    'user': os.environ.get('DB_USER', 'r_financial_data'),
    'password': os.environ.get('DB_PASSWORD', 'Ao3Swlxi91g6'),
    'database': os.environ.get('DB_NAME', 'ktr_financial_data'),
    'charset': 'utf8mb4',
    'connect_timeout': 10,
    'cursorclass': pymysql.cursors.DictCursor,
}

def get_monthly_index_price():
    """
    获取指数月度价格数据，选择重要字段并重命名以匹配ktrdata_sector_monthly_quotation表结构
    """
    try:
        if not DB_AVAILABLE:
            print("错误: db_query模块不可用，无法获取真实数据")
            return None
        
        yesterday = date.today() - timedelta(days=1)
        yesterday_str = yesterday.strftime("%Y-%m-%d 00:00:00")
        # yesterday_str = '2026-04-10'        
        # 查询数据
        dw_sql = f"select a.*,b.thscode from index_monthly_quotation a left join sec_basic_info b on a.sec_id = b.sec_id where ed = '{yesterday_str}'"
        print(dw_sql)
        df_mysql = db.query_ths_db(sql=dw_sql)
        
        df_mysql['dt'] = yesterday.strftime("%Y-%m-%d")
        print("原始列名:")
        print(df_mysql.columns.tolist())
        print("\n数据形状:", df_mysql.shape)
        
        # 选择和重命名字段
        # 以指数ID为开始，选择重要的业务字段
        selected_columns = [
            'thscode',           # 指数代码（以指数ID为开始）
            'index_code',        # 指数内部代码
            'index_name',        # 指数简称
            'sd',                # 开始日期
            'ed',                # 结束日期
            'td_month',          # 交易月份
            'exchg',             # 交易所
            'open_index',        # 开盘价
            'high_index',        # 最高价
            'low_index',         # 最低价
            'latest_index',      # 收盘价
            'last_month_closing_bell',  # 上月收盘价
            'vol',               # 成交量
            'trans_amt',         # 成交金额
            'td_days',            # 交易天数
            'dt'
        ]
        
        # 确保所有选择的列都存在
        available_columns = [col for col in selected_columns if col in df_mysql.columns]
        df_selected = df_mysql[available_columns].copy()
        
        # 重命名字段以匹配ktrdata_sector_monthly_quotation表结构
        rename_dict = {
            'thscode': 'index_full_code',                    # 指数ID（主键）
            'index_code': 'index_code',              # 内部指数代码
            'index_name': 'index_short_name',          # 指数全称
            'sd': 'start_date',                      # 开始日期
            'ed': 'end_date',                        # 结束日期
            'td_month': 'trading_month',             # 交易月份
            'exchg': 'exchange_name',                # 交易所名称
            'open_index': 'open_price',               # 开盘价
            'high_index': 'high_price',               # 最高价
            'low_index': 'low_price',                 # 最低价
            'latest_index': 'close_price',            # 收盘价
            'last_month_closing_bell': 'prev_close_price',  # 前收盘价（上月收盘价）
            'vol': 'volume',                          # 成交量
            'trans_amt': 'turnover_amount',           # 成交金额
            'td_days': 'trading_days',                # 交易天数
            'dt': 'dt' 
        }
        
        # 只重命名存在的列
        available_rename = {k: v for k, v in rename_dict.items() if k in df_selected.columns}
        df_processed = df_selected.rename(columns=available_rename)
        
        print("\n处理后的列名:")
        print(df_processed.columns.tolist())
        print("\n重命名映射:")
        for old_name, new_name in available_rename.items():
            print(f"  {old_name} -> {new_name}")
        
        print("\n前5行处理后的数据:")
        print(df_processed.head())
        
        # 保存处理后的数据
        df_processed.to_pickle("KTRData_Basic_Quotes_Monthly.pkl")
        print("\n数据已保存到 KTRData_Basic_Quotes_Monthly.pkl")
        df_processed.to_excel("KTRData_Basic_Quotes_Monthly.xlsx", index=False)
        
        return df_processed
        
    except Exception as e:
        print(f"获取月行情数据失败: {e}")
        import traceback
        traceback.print_exc()
        return None

def clean_monthly_quotation_data(df):
    """
    清洗月行情数据，处理空值和无效值，确保符合表结构要求
    
    参数:
        df: 要清洗的DataFrame
    """
    if df is None or df.empty:
        return df
    
    print("开始清洗月行情数据...")
    
    # 创建副本避免修改原始数据
    df = df.copy()
    
    # 删除index_full_code为空的行
    original_count = len(df)
    df = df.dropna(subset=['index_full_code'])
    df = df[df['index_full_code'] != '']
    cleaned_count = len(df)
    
    if original_count != cleaned_count:
        print(f"删除了 {original_count - cleaned_count} 条 index_full_code 为空的记录")
    
    # 定义字段映射和默认值
    field_mapping = {
        'index_full_code': {'type': 'varchar', 'max_length': 64, 'default': 'UNKNOWN', 'not_null': True},
        'index_code': {'type': 'varchar', 'max_length': 32, 'default': 'UNKNOWN', 'not_null': True},
        'index_name': {'type': 'varchar', 'max_length': 128, 'default': 'UNKNOWN', 'not_null': True},
        'index_short_name': {'type': 'varchar', 'max_length': 64, 'default': 'UNKNOWN', 'not_null': True},
        'start_date': {'type': 'date', 'default': date.today().strftime('%Y-%m-%d'), 'not_null': False},
        'end_date': {'type': 'date', 'default': date.today().strftime('%Y-%m-%d'), 'not_null': False},
        'trading_month': {'type': 'varchar', 'max_length': 32, 'default': '', 'not_null': False},
        'exchange_name': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'open_price': {'type': 'decimal', 'precision': 4, 'default': 0.0, 'not_null': False},
        'high_price': {'type': 'decimal', 'precision': 4, 'default': 0.0, 'not_null': False},
        'low_price': {'type': 'decimal', 'precision': 4, 'default': 0.0, 'not_null': False},
        'close_price': {'type': 'decimal', 'precision': 4, 'default': 0.0, 'not_null': False},
        'prev_close_price': {'type': 'decimal', 'precision': 4, 'default': 0.0, 'not_null': False},
        'volume': {'type': 'bigint', 'default': 0, 'not_null': False},
        'turnover_amount': {'type': 'decimal', 'precision': 4, 'default': 0.0, 'not_null': False},
        'trading_days': {'type': 'int', 'default': 0, 'not_null': False},
        'dt': {'type': 'date', 'default': date.today().strftime('%Y-%m-%d'), 'not_null': False},
    }
    
    # 处理每个字段
    for field, config in field_mapping.items():
        if field not in df.columns:
            print(f"添加缺失字段: {field}")
            df[field] = config['default']
            continue
        
        # 处理空值
        if config['not_null']:
            if df[field].isnull().any():
                print(f"字段 {field} 存在空值，使用默认值: {config['default']}")
                df[field] = df[field].fillna(config['default'])
        
        # 根据类型处理数据
        if config['type'] == 'int':
            df[field] = pd.to_numeric(df[field], errors='coerce').fillna(config['default']).astype(int)
        elif config['type'] == 'bigint':
            df[field] = pd.to_numeric(df[field], errors='coerce').fillna(config['default']).astype('int64')
        elif config['type'] == 'tinyint':
            df[field] = pd.to_numeric(df[field], errors='coerce').fillna(config['default']).astype(int)
            # 确保值在合理范围内
            df[field] = df[field].clip(0, 1)
        elif config['type'] == 'decimal':
            df[field] = pd.to_numeric(df[field], errors='coerce')
            df[field] = df[field].fillna(config['default'])
            if 'precision' in config:
                df[field] = df[field].round(config['precision'])
        elif config['type'] == 'varchar':
            df[field] = df[field].astype(str)
            if config['default'] != '':
                df[field] = df[field].replace('', config['default'])
            if 'max_length' in config:
                df[field] = df[field].str[:config['max_length']]
        elif config['type'] == 'date':
            df[field] = pd.to_datetime(df[field], errors='coerce').dt.strftime('%Y-%m-%d')
            df[field] = df[field].fillna(config['default'])
    
    # 确保所有必需字段都不为空
    not_null_fields = ['index_full_code', 'index_code', 'index_name', 'index_short_name']
    for field in not_null_fields:
        if field in df.columns and df[field].isnull().any():
            print(f"警告: 必需字段 {field} 仍有空值，已使用默认值处理")
    
    print(f"月行情数据清洗完成，共 {len(df)} 条记录")
    
    # 显示数据类型和空值统计
    print("月行情数据类型和空值统计:")
    for col in df.columns:
        null_count = df[col].isnull().sum()
        dtype = df[col].dtype
        sample_value = df[col].iloc[0] if len(df) > 0 else "N/A"
        print(f"  {col}: {dtype}, 空值数: {null_count}, 示例值: {sample_value}")
    
    return df

def write_monthly_quotation_to_database(df):
    """
    将月行情数据写入数据库
    
    参数:
        df: 要写入的DataFrame
    """
    if df is None or df.empty:
        print("数据为空，无法写入数据库")
        return False
    
    try:
        conn = pymysql.connect(**DB_CONFIG)
        cursor = conn.cursor()
        
        # 将DataFrame转换为字典列表
        records = df.to_dict('records')
        
        # 验证所有记录，确保必需字段不为空
        valid_records = []
        for i, record in enumerate(records):
            # 检查必需字段是否为空或None
            required_fields = ['index_full_code', 'index_code', 'index_name', 'index_short_name']
            
            is_valid = True
            for field in required_fields:
                value = record.get(field)
                if value is None or (isinstance(value, str) and value.strip() == '') or (isinstance(value, (int, float)) and pd.isna(value)):
                    print(f"警告: 记录 {i+1} 的字段 {field} 为空或无效: {value}")
                    is_valid = False
                    break
            
            if is_valid:
                valid_records.append(record)
            else:
                print(f"跳过无效记录 {i+1}")
        
        if not valid_records:
            print("没有有效记录可以写入数据库")
            return False
        
        print(f"准备写入 {len(valid_records)} 条有效记录到 ktrdata_sector_monthly_quotation 表")
        
        # 插入数据的SQL语句
        insert_sql = """
        INSERT INTO ktrdata_sector_monthly_quotation 
        (index_full_code, index_code, index_name, index_short_name, start_date, end_date, trading_month,
         exchange_name, open_price, high_price, low_price, close_price, prev_close_price,
         volume, turnover_amount, trading_days, dt, status, delete_flag)
        VALUES (%(index_full_code)s, %(index_code)s, %(index_name)s, %(index_short_name)s, %(start_date)s, %(end_date)s, %(trading_month)s,
                %(exchange_name)s, %(open_price)s, %(high_price)s, %(low_price)s, %(close_price)s, %(prev_close_price)s,
                %(volume)s, %(turnover_amount)s, %(trading_days)s, %(dt)s, 1, 0)
        """
        
        # 执行批量插入
        cursor.executemany(insert_sql, valid_records)
        conn.commit()
        
        inserted_rows = cursor.rowcount
        print(f"成功插入 {inserted_rows} 条记录到 ktrdata_sector_monthly_quotation 表")
        
        return True
        
    except Exception as e:
        print(f"写入数据库失败: {e}")
        import traceback
        traceback.print_exc()
        if conn:
            conn.rollback()
        return False
        
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def cleanup_old_monthly_quotation_records(days_to_keep=30):
    """
    清理指定天数之前的月行情记录
    
    参数:
        days_to_keep: 保留最近多少天的记录，默认为30天
    """
    try:
        conn = pymysql.connect(**DB_CONFIG)
        cursor = conn.cursor()
        
        # 计算要删除的日期
        cutoff_date = date.today() - timedelta(days=days_to_keep)
        
        # 查询将要删除的记录数量
        count_sql = """
        SELECT COUNT(*) as count 
        FROM ktrdata_sector_monthly_quotation 
        WHERE dt < %s
        """
        cursor.execute(count_sql, (cutoff_date,))
        count_result = cursor.fetchone()
        record_count = count_result['count']
        
        if record_count > 0:
            print(f"找到 {record_count} 条早于 {cutoff_date} 的记录，准备标记为已删除...")
            
            # 使用UPDATE方式将delete_flag标记为1（逻辑删除）
            update_sql = """
            UPDATE ktrdata_sector_monthly_quotation 
            SET delete_flag = 1 
            WHERE dt < %s
            """
            
            # 执行更新
            cursor.execute(update_sql, (cutoff_date,))
            conn.commit()
            
            # 获取更新的行数
            updated_rows = cursor.rowcount
            
            print(f"成功标记 {updated_rows} 条记录为已删除（逻辑删除）")
            
        else:
            print(f"未找到早于 {cutoff_date} 的记录，无需清理")
        
    except Exception as e:
        print(f"清理历史记录失败: {e}")
        import traceback
        traceback.print_exc()
        if conn:
            conn.rollback()
    
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

def main():
    """
    主函数
    """
    print("开始执行板块月行情数据管理器...")
    
    # 获取月行情数据（包含get_KTRData_Basic_Quotes_Monthly.py的逻辑）
    quotation_df = get_monthly_index_price()
    
    if quotation_df is not None:
        # 清洗数据
        quotation_df = clean_monthly_quotation_data(quotation_df)

        # 将数据写入数据库
        write_monthly_quotation_to_database(quotation_df)
        
        # 清理历史记录（保留最近30天）
        cleanup_old_monthly_quotation_records(days_to_keep=30)
        
        print("板块月行情数据管理器执行完成")
    else:
        print("获取月行情数据失败，跳过数据库写入")

if __name__ == "__main__":
    main()