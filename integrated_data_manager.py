#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
集成数据管理器：每晚2点运行，获取指数基本信息并写入数据库，同时处理历史数据
"""

import pymysql
import pandas as pd
import os
import sys
from datetime import date, timedelta, datetime
import numpy as np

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

def clean_data(df):
    """
    清洗数据，处理空值和无效值，确保符合表结构要求
    
    参数:
        df: 要清洗的DataFrame
    """
    if df is None or df.empty:
        return df
    
    print("开始清洗数据...")
    
    # 创建副本避免修改原始数据
    df = df.copy()
    
    # 定义字段映射和默认值
    field_mapping = {
        'constituent_num': {'type': 'int', 'default': 0, 'not_null': True},
        'is_listing': {'type': 'tinyint', 'default': 1, 'not_null': True},
        'base_point': {'type': 'decimal', 'default': 0.0, 'precision': 4, 'not_null': False},
        'index_full_code': {'type': 'varchar', 'max_length': 64, 'default': 'UNKNOWN', 'not_null': True},
        'index_code': {'type': 'varchar', 'max_length': 32, 'default': 'UNKNOWN', 'not_null': True},
        'index_name': {'type': 'varchar', 'max_length': 128, 'default': 'UNKNOWN', 'not_null': True},
        'index_short_name': {'type': 'varchar', 'max_length': 64, 'default': 'UNKNOWN', 'not_null': True},
        'base_period': {'type': 'varchar', 'max_length': 32, 'default': '', 'not_null': False},
        'index_explain': {'type': 'varchar', 'max_length': 512, 'default': '', 'not_null': False},
        'weight_method': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'index_type_name': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'publish_organization_name': {'type': 'varchar', 'max_length': 128, 'default': '', 'not_null': False},
        'currency_name': {'type': 'varchar', 'max_length': 32, 'default': '', 'not_null': False},
        'dt': {'type': 'date', 'default': date.today().strftime('%Y-%m-%d'), 'not_null': True},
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
    not_null_fields = ['index_full_code', 'index_code', 'index_name', 'index_short_name', 'constituent_num', 'is_listing', 'dt']
    for field in not_null_fields:
        if field in df.columns and df[field].isnull().any():
            print(f"警告: 必需字段 {field} 仍有空值，已使用默认值处理")
    
    print(f"数据清洗完成，共 {len(df)} 条记录")
    
    # 显示数据类型和空值统计
    print("数据类型和空值统计:")
    for col in df.columns:
        null_count = df[col].isnull().sum()
        dtype = df[col].dtype
        sample_value = df[col].iloc[0] if len(df) > 0 else "N/A"
        print(f"  {col}: {dtype}, 空值数: {null_count}, 示例值: {sample_value}")
    
    return df

def get_index_basic_info():
    """
    获取指数基本信息数据，完全按照get_index_basic_info.py的逻辑
    使用分批查询避免大数据量内存溢出
    """
    try:
        if not DB_AVAILABLE:
            print("错误: db_query模块不可用，无法获取真实数据")
            return None
        
        print("从数据库获取指数基本信息...")
        
        # 首先获取总记录数，用于分批处理
        count_sql = "select count(*) as total_count from index_basic_info a left join sec_basic_info b on a.index_id = b.sec_issuer_id"
        count_result = db.query_ths_db(sql=count_sql)
        
        if count_result is None or count_result.empty:
            print("警告: 无法获取总记录数")
            return None
            
        total_count = count_result.iloc[0]['total_count']
        print(f"总共有 {total_count} 条记录需要获取")
        
        # 分批大小，可以根据内存情况调整
        batch_size = 10000
        
        if total_count <= batch_size:
            # 如果记录数小于批次大小，直接查询
            mysql_sql = "select a.*,b.is_listing,b.thscode from index_basic_info a left join sec_basic_info b on a.index_id = b.sec_issuer_id"
            df_mysql = db.query_ths_db(sql=mysql_sql)
            
            if df_mysql is None or df_mysql.empty:
                print("警告: 未从数据库获取到数据")
                return None
                
            all_data = df_mysql
        else:
            # 分批查询
            print(f"使用分批查询，每批 {batch_size} 条记录")
            
            all_data = None
            offset = 0
            batch_count = 0
            
            # 获取主键字段用于分批
            id_sql = "select distinct a.index_id from index_basic_info a left join sec_basic_info b on a.index_id = b.sec_issuer_id order by a.index_id"
            id_result = db.query_ths_db(sql=id_sql)
            
            if id_result is None or id_result.empty:
                print("警告: 无法获取ID列表")
                return None
            
            id_list = id_result['index_id'].tolist()
            total_ids = len(id_list)
            print(f"获取到 {total_ids} 个唯一ID")
            
            for i in range(0, total_ids, batch_size):
                batch_ids = id_list[i:i + batch_size]
                batch_count += 1
                
                # 构造ID列表字符串
                ids_str = ','.join([f"'{id_val}'" for id_val in batch_ids])
                
                # 分批查询SQL
                batch_sql = f"select a.*,b.is_listing,b.thscode from index_basic_info a left join sec_basic_info b on a.index_id = b.sec_issuer_id where a.index_id in ({ids_str})"
                
                print(f"正在获取第 {batch_count} 批数据...")
                batch_data = db.query_ths_db(sql=batch_sql)
                
                if batch_data is not None and not batch_data.empty:
                    print(f"第 {batch_count} 批获取到 {len(batch_data)} 条记录")
                    
                    if all_data is None:
                        all_data = batch_data
                    else:
                        all_data = pd.concat([all_data, batch_data], ignore_index=True)
                else:
                    print(f"第 {batch_count} 批未获取到数据")
                
                # 显示进度
                progress = min((i + batch_size) / total_ids * 100, 100)
                print(f"进度: {progress:.1f}% ({i + len(batch_ids)}/{total_ids})")
        
        if all_data is None or all_data.empty:
            print("警告: 未从数据库获取到任何数据")
            return None
        
        print(f"原始数据列名: {list(all_data.columns)}")
        print(f"总共获取到 {len(all_data)} 条记录")
        
        # 添加昨天的日期列（与原始脚本一致）
        yesterday = date.today() - timedelta(days=1)
        all_data['dt'] = yesterday.strftime("%Y-%m-%d")
        
        # 指定新的列顺序（与原始脚本一致）
        new_order = ['thscode','index_code','index_name','index_short_name','is_listing','constituent_num','base_period','base_point','index_explain','wgt_method','index_type_name','publish_org_name','currency_name','dt']
        all_data = all_data[new_order]
        
        # 重命名列（与原始脚本一致）
        final_df = all_data.rename(columns={
            "thscode": "index_full_code",
            "wgt_method": "weight_method",
            "publish_org_name": "publish_organization_name"
        })
        print("保存之前")
        # 保存为pickle文件（与原始脚本一致）
        # final_df.to_pickle("index_basic_info.pkl")
        # print("保存之 ")
        print("数据处理完成，开始清洗数据...")
        
        # 清洗数据
        final_df = clean_data(final_df)
        
        return final_df
        
    except Exception as e:
        print(f"获取指数基本信息失败: {e}")
        import traceback
        traceback.print_exc()
        return None

def write_to_database(df):
    """
    将数据写入数据库
    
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
            required_fields = ['index_full_code', 'index_code', 'index_name', 'index_short_name', 'constituent_num', 'is_listing', 'dt']
            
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
        
        print(f"准备写入 {len(valid_records)} 条有效记录")
        
        # 插入数据的SQL语句
        insert_sql = """
        INSERT INTO ktrdata_index_basic_info 
        (index_full_code, index_code, index_name, index_short_name, is_listing, 
         constituent_num, base_period, base_point, index_explain, weight_method, 
         index_type_name, publish_organization_name, currency_name, dt, status, delete_flag)
        VALUES (%(index_full_code)s, %(index_code)s, %(index_name)s, %(index_short_name)s, %(is_listing)s, 
                %(constituent_num)s, %(base_period)s, %(base_point)s, %(index_explain)s, %(weight_method)s, 
                %(index_type_name)s, %(publish_organization_name)s, %(currency_name)s, %(dt)s, 1, 0)
        """
        
        # 执行批量插入
        cursor.executemany(insert_sql, valid_records)
        conn.commit()
        
        inserted_rows = cursor.rowcount
        print(f"成功插入 {inserted_rows} 条记录到 ktrdata_index_basic_info 表")
        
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

def cleanup_old_records(days_to_keep=30):
    """
    清理指定天数之前的记录
    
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
        FROM ktrdata_index_basic_info 
        WHERE dt < %s
        """
        cursor.execute(count_sql, (cutoff_date,))
        count_result = cursor.fetchone()
        record_count = count_result['count']
        
        if record_count > 0:
            print(f"找到 {record_count} 条早于 {cutoff_date} 的记录，准备标记为已删除...")
            
            # 使用UPDATE方式将delete_flag标记为1（逻辑删除）
            update_sql = """
            UPDATE ktrdata_index_basic_info 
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
        
        return True
        
    except Exception as e:
        print(f"清理历史记录失败: {e}")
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

def main():
    """
    主函数：每晚2点运行
    """
    print(f"=== 数据管理任务开始于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===")
    
    # 1. 获取指数基本信息
    print("\n1. 获取指数基本信息...")
    df = get_index_basic_info()
    
    if df is not None and not df.empty:
        print(f"成功获取 {len(df)} 条指数基本信息记录")
        print("数据预览:")
        print(df.head())
        print("\n数据列:")
        print(df.columns.tolist())
        
        # 2. 将数据写入数据库
        print("\n2. 将数据写入数据库...")
        success = write_to_database(df)
        
        if success:
            print("数据写入成功")
        else:
            print("数据写入失败")
    else:
        print("无法获取指数基本信息")
    
    # 3. 清理历史记录（保留最近30天的数据）
    print("\n3. 清理历史记录...")
    cleanup_old_records(30)
    
    print(f"\n=== 数据管理任务结束于 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===")

if __name__ == "__main__":
    main()
    