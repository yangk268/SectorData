#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
板块数据管理器：获取板块基本信息并写入数据库
"""

import pymysql
import pandas as pd
import os
import sys
from datetime import date, timedelta, datetime
import numpy as np
import time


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

def clean_sector_data(df):
    """
    清洗板块数据，处理空值和无效值，确保符合表结构要求
    
    参数:
        df: 要清洗的DataFrame
    """
    if df is None or df.empty:
        return df
    
    print("开始清洗板块数据...")
    
    # 创建副本避免修改原始数据
    df = df.copy()
    
    # 定义字段映射和默认值
    field_mapping = {
        'index_full_code': {'type': 'varchar', 'max_length': 64, 'default': 'UNKNOWN', 'not_null': True},
        'index_name': {'type': 'varchar', 'max_length': 128, 'default': 'UNKNOWN', 'not_null': True},
        'sector_display_id': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'sector_id': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'sector_name': {'type': 'varchar', 'max_length': 128, 'default': '', 'not_null': False},
        'parent_sector_name': {'type': 'varchar', 'max_length': 128, 'default': '', 'not_null': False},
        'parent_sector_id': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'sector_type_id': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'sector_type_name': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'display_name': {'type': 'varchar', 'max_length': 128, 'default': '', 'not_null': False},
        'sector_alias': {'type': 'varchar', 'max_length': 128, 'default': '', 'not_null': False},
        'sector_description': {'type': 'varchar', 'max_length': 512, 'default': '', 'not_null': False},
        'is_index_available': {'type': 'tinyint', 'default': 1, 'not_null': False},
        'is_customer_visible': {'type': 'tinyint', 'default': 1, 'not_null': False},
        'valuation_indicator': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'related_sector_id': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'related_index_code': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'yn': {'type': 'tinyint', 'default': 1, 'not_null': False},
        'second_sector_id': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
        'second_sector_name': {'type': 'varchar', 'max_length': 128, 'default': '', 'not_null': False},
        'cls_sector_id': {'type': 'varchar', 'max_length': 64, 'default': '', 'not_null': False},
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
    not_null_fields = ['index_full_code', 'index_name', 'dt']
    for field in not_null_fields:
        if field in df.columns and df[field].isnull().any():
            print(f"警告: 必需字段 {field} 仍有空值，已使用默认值处理")
    
    print(f"板块数据清洗完成，共 {len(df)} 条记录")
    
    # 显示数据类型和空值统计
    print("板块数据类型和空值统计:")
    for col in df.columns:
        null_count = df[col].isnull().sum()
        dtype = df[col].dtype
        sample_value = df[col].iloc[0] if len(df) > 0 else "N/A"
        print(f"  {col}: {dtype}, 空值数: {null_count}, 示例值: {sample_value}")
    
    return df

def get_sector_basic_info():
    """
    获取板块基本信息数据
    使用流式处理避免大数据量内存溢出
    """
    try:
        if not DB_AVAILABLE:
            print("错误: db_query模块不可用，无法获取真实数据")
            return None
        
        print("从数据库获取板块基本信息...")
        
        # 原始SQL查询
        dw_sql = "SELECT *FROM (SELECT*,ROW_NUMBER() OVER (PARTITION BY track_id ORDER BY dt DESC) as rn FROM odm.odm_jdt_fin_wealth_quantification_single_sd_track_info_i) t WHERE rn =1"



        # 首先获取总记录数，用于分批处理
        count_sql = f"SELECT COUNT(*) as total_count FROM ({dw_sql}) as count_query"
        count_result = db.query_dw(count_sql)



        if count_result is None or count_result.empty:
            print("警告: 无法获取总记录数，尝试直接查询")
            
            # 直接查询数据
            df_dw = db.query_dw(dw_sql)
                       
            if df_dw is None or df_dw.empty:
                print("警告: 未从数据库获取到数据")
                return None
            
            print(f"获取到 {len(df_dw)} 条记录")
            
            # 添加昨天的日期列
            yesterday = date.today() - timedelta(days=1)
            df_dw['dt'] = yesterday.strftime("%Y-%m-%d")
            



            # 检查实际存在的列，并处理缺失的列
            expected_columns = ['index_code', 'index_name', 'sector_display_id', 'track_id', 'track_name', 'parent_track_name', 'parent_track_id', 'track_level', 'track_type_id', 'track_type_name',
            'display_name', 'track_alias', 'track_description', 'is_index_available', 'is_customer_visible', 'valuation_indicator', 'related_track_id', 'related_index_code', 'yn', 'second_track_id', 'second_track_name', 'cls_sector_id', 'dt']
            
            
            
            


            # 获取实际存在的列
            actual_columns = list(df_dw.columns)
            print(f"实际返回的列: {actual_columns}")
            
           

            # 只选择存在的列
            available_columns = [col for col in expected_columns if col in actual_columns]
            missing_columns = [col for col in expected_columns if col not in actual_columns]
            
            if missing_columns:
                print(f"警告: 以下列在数据中不存在，将使用默认值: {missing_columns}")
            
            # 选择存在的列
            df_dw = df_dw[available_columns]
            
            # 为缺失的列添加默认值
            for col in missing_columns:
                if col == 'dt':
                    # dt列将在后面添加
                    continue
                elif col in ['is_index_available', 'is_customer_visible', 'yn']:
                    df_dw[col] = 1  # tinyint类型默认值
                else:
                    df_dw[col] = ''  # varchar类型默认值
            
            # 重命名列
            final_df = df_dw.rename(columns={ 
                "track_id": "sector_id",
                "track_name": "sector_name",
                "parent_track_name": "parent_sector_name",
                "parent_track_id": "parent_sector_id",
                "track_type_id": "sector_type_id",
                "track_type_name": "sector_type_name",
                "track_alias": "sector_alias",
                "track_description": "sector_description",
                "related_track_id": "related_sector_id",
                "index_code": "index_full_code"
            })
            
            # 保存为pickle文件
            final_df.to_pickle("sector_basic_info.pkl")
            
            # 清洗数据
            final_df = clean_sector_data(final_df)
            
            return final_df
        
        total_count = count_result.iloc[0]['total_count']
        print(f"总共有 {total_count} 条记录需要获取")
        
        # 使用较小的批次大小，避免内存溢出
        batch_size = 2000
        
        # 临时文件列表
        temp_files = []
        batch_count = 0
        processed_count = 0
        
        # 使用LIMIT和OFFSET进行分页查询
        offset = 0
        

        while offset < total_count:
            batch_count += 1
            
            # 使用LIMIT和OFFSET进行分批查询
            batch_sql = f"{dw_sql} ORDER BY track_id LIMIT {batch_size} OFFSET {offset}"
            
            print(f"正在获取第 {batch_count} 批数据 (偏移量: {offset})...")
            batch_data = db.query_dw(batch_sql)
            
            if batch_data is not None and not batch_data.empty:
                batch_size_actual = len(batch_data)
                print(f"第 {batch_count} 批获取到 {batch_size_actual} 条记录")
                
                # 立即处理当前批次的数据
                # 添加昨天的日期列
                yesterday = date.today() - timedelta(days=1)
                batch_data['dt'] = yesterday.strftime("%Y-%m-%d")

                
                


                # 重命名列
                batch_data = batch_data.rename(columns={ 
                    "index_code": "index_full_code",
                    "bk_id_dc":"sector_display_id",
                    "track_id": "sector_id",
                    "track_name": "sector_name",
                    "parent_track": "parent_sector_name",
                    "parent_track_id": "parent_sector_id",
                    "track_type": "sector_type_id",
                    "track_type_name": "sector_type_name",
                    "track_alias": "sector_alias",
                    "track_description": "sector_description",
                    "related_track_id": "related_sector_id",
                    "second_track_id":"second_sector_id",
                    "second_track_name":"second_sector_name",
                    "cls_bk_ids":"cls_sector_id"                    
                })



                # 立即清洗当前批次的数据
                batch_data = clean_sector_data(batch_data)
                
                if batch_data is not None and not batch_data.empty:
                    # 保存当前批次为临时pickle文件
                    temp_file = f"temp_sector_batch_{batch_count}.pkl"
                    batch_data.to_pickle(temp_file)
                    temp_files.append(temp_file)
                    processed_count += len(batch_data)
                    print(f"第 {batch_count} 批数据已保存到临时文件: {temp_file}")
                
                # 显式删除已处理的批次数据，释放内存
                del batch_data
                
            else:
                print(f"第 {batch_count} 批未获取到数据")
            
            offset += batch_size
            
            # 显示进度
            progress = min(offset / total_count * 100, 100)
            print(f"进度: {progress:.1f}% ({min(offset, total_count)}/{total_count})")
            
            # 强制垃圾回收，释放内存
            import gc
            gc.collect()
        
        if not temp_files:
            print("警告: 未从数据库获取到任何数据")
            return None
        
        print(f"所有批次处理完成，共 {len(temp_files)} 个临时文件，总记录数: {processed_count}")
        
        # 合并所有临时文件
        print("正在合并所有批次数据...")
        all_data = None
        
        for i, temp_file in enumerate(temp_files):
            print(f"正在加载第 {i+1} 个临时文件: {temp_file}")
            batch_data = pd.read_pickle(temp_file)
            
            if all_data is None:
                all_data = batch_data
            else:
                # 使用更节省内存的方式合并
                all_data = pd.concat([all_data, batch_data], ignore_index=True, copy=False)
            
            # 删除已加载的临时文件
            os.remove(temp_file)
            del batch_data
            gc.collect()
        
        if all_data is None or all_data.empty:
            print("警告: 合并后的数据为空")
            return None
        
        print(f"最终数据列名: {list(all_data.columns)}")
        print(f"最终合并后总记录数: {len(all_data)}")
        
        # 保存为最终的pickle文件
        print("正在保存最终数据到pickle文件...")
        all_data.to_pickle("sector_basic_info.pkl")
        print("pickle文件保存完成")
        
        return all_data
        
    except Exception as e:
        print(f"获取板块基本信息失败: {e}")
        import traceback
        traceback.print_exc()
        
        # 清理临时文件
        for temp_file in temp_files:
            if os.path.exists(temp_file):
                try:
                    os.remove(temp_file)
                except:
                    pass
        
        return None

def write_sector_to_database(df):
    """
    将板块数据写入数据库
    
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
            required_fields = ['index_full_code', 'index_name', 'dt']
            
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
        
        print(f"准备写入 {len(valid_records)} 条有效记录到 ktrdata_sector_basic_info 表")
        
        # 插入数据的SQL语句
        insert_sql = """
        INSERT INTO ktrdata_sector_basic_info 
        (index_full_code, index_name, sector_display_id, sector_id, sector_name, parent_sector_name,
         parent_sector_id, sector_type_id, sector_type_name, display_name, sector_alias, sector_description,
         is_index_available, is_customer_visible, valuation_indicator, related_sector_id, related_index_code,
         yn, second_sector_id, second_sector_name, cls_sector_id, dt, status, delete_flag)
        VALUES (%(index_full_code)s, %(index_name)s, %(sector_display_id)s, %(sector_id)s, %(sector_name)s, %(parent_sector_name)s,
                %(parent_sector_id)s, %(sector_type_id)s, %(sector_type_name)s, %(display_name)s, %(sector_alias)s, %(sector_description)s,
                %(is_index_available)s, %(is_customer_visible)s, %(valuation_indicator)s, %(related_sector_id)s, %(related_index_code)s,
                %(yn)s, %(second_sector_id)s, %(second_sector_name)s, %(cls_sector_id)s, %(dt)s, 1, 0)
        """
        
        # 执行批量插入
        cursor.executemany(insert_sql, valid_records)
        conn.commit()
        
        inserted_rows = cursor.rowcount
        print(f"成功插入 {inserted_rows} 条记录到 ktrdata_sector_basic_info 表")
        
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

def cleanup_old_sector_records(days_to_keep=30):
    """
    清理指定天数之前的板块记录
    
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
        FROM ktrdata_sector_basic_info 
        WHERE dt < %s
        """
        cursor.execute(count_sql, (cutoff_date,))
        count_result = cursor.fetchone()
        record_count = count_result['count']
        
        if record_count > 0:
            print(f"找到 {record_count} 条早于 {cutoff_date} 的记录，准备标记为已删除...")
            
            # 使用UPDATE方式将delete_flag标记为1（逻辑删除）
            update_sql = """
            UPDATE ktrdata_sector_basic_info 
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
    print("开始执行板块数据管理器...")
    
    # 获取板块基本信息
    sector_df = get_sector_basic_info()
    
    if sector_df is not None:
        # 将数据写入数据库
        write_sector_to_database(sector_df)
        
        # 清理历史记录（保留最近30天）
        cleanup_old_sector_records(days_to_keep=30)
        
        print("板块数据管理器执行完成")
    else:
        print("获取板块数据失败，跳过数据库写入")

if __name__ == "__main__":
    main()
    


