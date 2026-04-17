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
    
   


def process_daily_index_price(code,index_full_code,sql_df,mv_df):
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
    # print(f"constitutent_mysql列名: {constitutent_mysql.columns.tolist()}")
    # print(f"sql_df列名: {sql_df.columns.tolist()}")
    # print(len(constitutent_mysql))
    if len(constitutent_mysql)<=0:
        print(f"指数 {code} 未查询到数据")
        return one_final_df

    ### 分别计算机构、基金、券商、保险公司、社保基金、银行的数据
    # institution_df：按 sec_code 分组汇总所有机构类型，hold_num 和 to_float_shares_ratio 加总
    institution_df = (
        sql_df.assign(
            hold_num=pd.to_numeric(sql_df['hold_num'], errors='coerce').fillna(0),
            to_float_shares_ratio=pd.to_numeric(sql_df['to_float_shares_ratio'], errors='coerce').fillna(0)
        )
        .groupby('sec_code', as_index=False)[['to_float_shares_ratio', 'hold_num']]
        .sum()
    )
    institution_df['org_type_code'] = '机构'
    institution_df['rn'] = 1
    institution_df = institution_df[['to_float_shares_ratio', 'hold_num', 'org_type_code', 'rn', 'sec_code']]
    fund_df = sql_df[sql_df['org_type_code'] == '基金']
    security_df = sql_df[sql_df['org_type_code'] == '券商']
    insurance_df = sql_df[sql_df['org_type_code'] == '保险公司']
    social_security_df = sql_df[sql_df['org_type_code'] == '社保基金']
    bank_df = sql_df[sql_df['org_type_code'] == '银行']
    
    institution_combined_df = (
        constitutent_mysql
        .merge(institution_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('_const', '_inst'))
        .merge(mv_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('', '_mv'))
    )

    # print(institution_combined_df.columns)



    fund_combined_df = (
        constitutent_mysql
        .merge(fund_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('_con', '_fun'))
        .merge(mv_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('', '_mv'))
    )
    security_combined_df = (
        constitutent_mysql
        .merge(security_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('_con', '_sec'))
        .merge(mv_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('', '_mv'))
    )
    insurance_combined_df = (
        constitutent_mysql
        .merge(insurance_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('_con', '_ins'))
        .merge(mv_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('', '_mv'))
    )
    social_security_combined_df = (
        constitutent_mysql
        .merge(social_security_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('_con', '_ins'))
        .merge(mv_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('', '_mv'))
    )
    bank_combined_df = (
        constitutent_mysql
        .merge(bank_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('_con', '_ban'))
        .merge(mv_df, how='left', left_on='constituent_code', right_on='sec_code', suffixes=('', '_mv'))
    )
    # print(institution_combined_df.head(2))
    # time.sleep(100)


    def numeric_sum(df,col_name):
        if col_name not in df.columns:
            print(f"警告: 列 '{col_name}' 不存在于combined_df中")
            return 0
        try:
            series = pd.to_numeric(df[col_name], errors='coerce').fillna(0)
            return series.sum()
        except Exception as e:
            print(f"计算列 '{col_name}' 的和时出错: {e}")
            print(f"列 '{col_name}' 的数据类型: {df[col_name].dtype}")
            print(f"列 '{col_name}' 的前5个值: {df[col_name].head()}")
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
    # institution_df = institution_df[['to_float_shares_ratio', 'hold_num', 'org_type_code', 'rn', 'sec_code']]
    # fund_df = sql_df[sql_df['org_type_code'] == '基金']
    # security_df = sql_df[sql_df['org_type_code'] == '券商']
    # insurance_df = sql_df[sql_df['org_type_code'] == '保险公司']
    # social_security_df = sql_df[sql_df['org_type_code'] == '社保基金']
    # bank_df = sql_df[sql_df['org_type_code'] == '银行']
    ################
    # institutional_holdings_quantity	机构持股数量
    # institutional_holdings_ratio	机构持股比例
    # fund_holdings_quantity	基金持股数量
    # fund_holdings_ratio	基金持股比例
    # broker_holdings_quantity	券商持股数量
    # broker_holdings_ratio	券商持股比例
    # insurance_company_holdings_quantity	保险公司持股数量
    # insurance_company_holdings_ratio	保险公司持股比例
    # social_security_fund_holdings_quantity	社保基金持股数量
    # social_security_fund_holdings_ratio	社保基金持股比例
    # bank_holdings_quantity	银行持股数量
    # bank_holdings_ratio	银行持股比例


    stats = {
        'index_full_code': index_full_code,
        'institutional_holdings_quantity': numeric_sum(institution_combined_df,'hold_num'),
        'institutional_holdings_ratio': numeric_sum(institution_combined_df,'hold_num')/numeric_sum(institution_combined_df,'totalashare') if numeric_sum(institution_combined_df,'totalashare') != 0 else 0,
        'fund_holdings_quantity': numeric_sum(fund_combined_df,'hold_num'),
        'fund_holdings_ratio': numeric_sum(fund_combined_df,'hold_num')/numeric_sum(fund_combined_df,'totalashare') if numeric_sum(fund_combined_df,'totalashare') != 0 else 0,
        'broker_holdings_quantity': numeric_sum(security_combined_df,'hold_num'),
        'broker_holdings_ratio': numeric_sum(security_combined_df,'hold_num')/numeric_sum(security_combined_df,'totalashare') if numeric_sum(security_combined_df,'totalashare') != 0 else 0,
        'insurance_company_holdings_quantity': numeric_sum(insurance_combined_df,'hold_num'),
        'insurance_company_holdings_ratio': numeric_sum(insurance_combined_df,'hold_num')/numeric_sum(insurance_combined_df,'totalashare') if numeric_sum(insurance_combined_df,'totalashare') != 0 else 0,
        'social_security_fund_holdings_quantity': numeric_sum(social_security_combined_df,'hold_num'),
        'social_security_fund_holdings_ratio': numeric_sum(social_security_combined_df,'hold_num')/numeric_sum(social_security_combined_df,'totalashare') if numeric_sum(social_security_combined_df,'totalashare') != 0 else 0,
        'bank_holdings_quantity': numeric_sum(bank_combined_df,'hold_num'),
        'bank_holdings_ratio': numeric_sum(bank_combined_df,'hold_num')/numeric_sum(bank_combined_df,'totalashare') if numeric_sum(bank_combined_df,'totalashare') != 0 else 0
    }

    yesterday = date.today() - timedelta(days=1)
    stats['dt'] = yesterday.strftime("%Y-%m-%d")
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

        sql = """
        INSERT INTO ktrdata_sector_org_holding_derivative_data
        (
            index_full_code, institutional_holdings_quantity, institutional_holdings_ratio,
            fund_holdings_quantity, fund_holdings_ratio, broker_holdings_quantity,
            broker_holdings_ratio, insurance_company_holdings_quantity, insurance_company_holdings_ratio, social_security_fund_holdings_quantity,
            social_security_fund_holdings_ratio,bank_holdings_quantity,bank_holdings_ratio,dt, status, delete_flag
        )
        VALUES
        (
            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,%s
        )
        """

        params_list = []
        for row in df.itertuples(index=False):
            params_list.append((
                to_db_value(getattr(row, 'index_full_code', None)),
                to_db_value(getattr(row, 'institutional_holdings_quantity', None)),
                to_db_value(getattr(row, 'institutional_holdings_ratio', None)),
                to_db_value(getattr(row, 'fund_holdings_quantity', None)),
                to_db_value(getattr(row, 'fund_holdings_ratio', None)),
                to_db_value(getattr(row, 'broker_holdings_quantity', None)),
                to_db_value(getattr(row, 'broker_holdings_ratio', None)),
                to_db_value(getattr(row, 'insurance_company_holdings_quantity', None)),
                to_db_value(getattr(row, 'insurance_company_holdings_ratio', None)),
                to_db_value(getattr(row, 'social_security_fund_holdings_quantity', None)),
                to_db_value(getattr(row, 'social_security_fund_holdings_ratio', None)),
                to_db_value(getattr(row, 'bank_holdings_quantity', None)),
                to_db_value(getattr(row, 'bank_holdings_ratio', None)),                            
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


def get_stock_mv():
    yesterday = date.today() - timedelta(days=1)
    yesterday_str = yesterday.strftime("%Y-%m-%d")   
    # yesterday_str = '2026-04-10' 
    # 首先获取所有股票的资产负债表、利润表、现金流量表
    count_sql = f'''
        select count(*) as total_count from (
        select sec_code,sec_short_name_cn,totalashare from 
        dmc_ll.dmc_jdt_dmcll_ktrdata_stock_risk_indicator_daily_s_det_d
        where dt = '{yesterday_str}'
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
            select sec_code,sec_short_name_cn,totalashare,ROW_NUMBER() OVER (ORDER BY sec_code) as rn from 
            dmc_ll.dmc_jdt_dmcll_ktrdata_stock_risk_indicator_daily_s_det_d
            where dt = '{yesterday_str}'
            ) x
            WHERE x.rn > {offset} AND x.rn <= {offset + batch_size}
        '''
        # print(sql)
        # time.sleep(100)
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
    # 首先获取所有股票的资产负债表、利润表、现金流量表
    count_sql = f'''
        select count(*) as total_count from (
        select sec_code,org_type_code,sum(held_num) as hold_num,sum(to_float_shares_ratio) as to_float_shares_ratio from 
        dmc_ll.dmc_jdt_dmcll_ktrdata_org_holding_derivative_data_s_det_d
        where dt = '{yesterday_str}'
        group by sec_code,org_type_code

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
            
            select sec_code,org_type_code,sum(held_num) as hold_num,sum(to_float_shares_ratio) as to_float_shares_ratio,ROW_NUMBER() OVER (ORDER BY sec_code) as rn from 
            dmc_ll.dmc_jdt_dmcll_ktrdata_org_holding_derivative_data_s_det_d 
            where dt = '{yesterday_str}'
            group by sec_code,org_type_code

            ) x
            WHERE x.rn > {offset} AND x.rn <= {offset + batch_size}
        '''
        # print(sql)
        # time.sleep(100)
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
    all_mv_df = get_stock_mv()
    print(all_mv_df.head(100))
    # print(all_stock_df.head(2))
    # time.sleep(1000)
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
            result_df = process_daily_index_price(code,index_full_code_list[index_code_list.index(code)],all_stock_df,all_mv_df)
            final_df = pd.concat([final_df, result_df], ignore_index=True)
        except:
            print(f"Error processing code: {code}")
    # yesterday = date.today() - timedelta(days=1)
    # yesterday_str = yesterday.strftime("%Y-%m-%d")
    # final_df['dt'] = yesterday_str


    selected_columns = [
        'index_full_code', 'institutional_holdings_quantity', 'institutional_holdings_ratio',
        'fund_holdings_quantity', 'fund_holdings_ratio', 'broker_holdings_quantity', 'broker_holdings_ratio','insurance_company_holdings_quantity',
        'insurance_company_holdings_ratio', 'social_security_fund_holdings_quantity', 'social_security_fund_holdings_ratio','bank_holdings_quantity','bank_holdings_ratio','dt'
    ]
    final_save_df = final_df[selected_columns]
    # print(final_save_df)
    # # time.sleep(100)
    
    

    final_save_df.to_pickle(r'final_sector_quotation_daily_ei_result.pkl')
    # print(final_save_df.head(2))
    
    # 将数据写入数据库
    insert_sector_quotation_daily_ei(final_save_df)
    
    print("日估值指标数据获取和数据库写入完成！")
    

