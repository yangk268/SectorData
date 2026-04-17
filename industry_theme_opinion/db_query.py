import json
import time
import requests
import pymysql
import pandas as pd


# ──────────────────────────────────────────────
# 查询恒生聚源
# ──────────────────────────────────────────────

def query_hsjy_db(sql: str) -> pd.DataFrame:
    """
    连接远程 MySQL 执行 SQL，返回 DataFrame
    参数:
        sql       要执行的 SELECT 语句
        host      数据库地址
        port      端口
        user      用户名
        password  密码
        database  数据库名
    返回:
        pd.DataFrame  查询结果，失败时返回空 DataFrame
    """
    conn = None
    try:
        conn = pymysql.connect(
            host="100.98.58.89",
            # host = 'mydb-funddatahsjy-02.db.jdfin.local',
            port=3306,
            user="fund_data_hsjy_r",
            password="gKdhJ22n32yb",
            database="fund_data_hsjy",
            charset="utf8mb4",
            connect_timeout=10,
            cursorclass=pymysql.cursors.DictCursor,
        )
        with conn.cursor() as cursor:
            cursor.execute(sql)
            rows = cursor.fetchall()
        df = pd.DataFrame(rows)
        print(f"[MySQL] 查询完成，返回 {len(df)} 行")
        return df
    except Exception as e:
        print(f"[MySQL] 查询异常: {e}")
        return pd.DataFrame()
    finally:
        if conn:
            conn.close()

# ──────────────────────────────────────────────
# 查询恒生聚源
# ──────────────────────────────────────────────

def query_ths_db(sql: str) -> pd.DataFrame:
    """
    连接远程 MySQL 执行 SQL，返回 DataFrame
    参数:
        sql       要执行的 SELECT 语句
        host      数据库地址
        port      端口
        user      用户名
        password  密码
        database  数据库名
    返回:
        pd.DataFrame  查询结果，失败时返回空 DataFrame
    """
    conn = None
    try:
        conn = pymysql.connect(
            host="11.248.204.149",
            # host="mydb-thssam-02.db.jdfin.local",
            port=3306,
            user="ths_sam_r",
            password="L93liK8ea8jf",
            database="ths_sam",
            charset="utf8mb4",
            connect_timeout=10,
            cursorclass=pymysql.cursors.DictCursor,
        )
        with conn.cursor() as cursor:
            cursor.execute(sql)
            rows = cursor.fetchall()
        df = pd.DataFrame(rows)
        print(f"[MySQL] 查询完成，返回 {len(df)} 行")
        return df
    except Exception as e:
        print(f"[MySQL] 查询异常: {e}")
        return pd.DataFrame()
    finally:
        if conn:
            conn.close()

# ──────────────────────────────────────────────
# 查询恒生聚源
# ──────────────────────────────────────────────

def query_ktr_db(sql: str) -> pd.DataFrame:
    """
    连接远程 MySQL 执行 SQL，返回 DataFrame
    参数:
        sql       要执行的 SELECT 语句
        host      数据库地址
        port      端口
        user      用户名
        password  密码
        database  数据库名
    返回:
        pd.DataFrame  查询结果，失败时返回空 DataFrame
    """
    conn = None
    try:
        conn = pymysql.connect(
            host="10.24.58.46",
            # host="mydb-ktrfinancialdata-01.db.jdfin.local",
            port=3306,
            user="r_financial_data",
            password="Ao3Swlxi91g6",
            database="ktr_financial_data",
            charset="utf8mb4",
            connect_timeout=10,
            cursorclass=pymysql.cursors.DictCursor,
        )
        with conn.cursor() as cursor:
            cursor.execute(sql)
            rows = cursor.fetchall()
        df = pd.DataFrame(rows)
        print(f"[MySQL] 查询完成，返回 {len(df)} 行")
        return df
    except Exception as e:
        print(f"[MySQL] 查询异常: {e}")
        return pd.DataFrame()
    finally:
        if conn:
            conn.close()


# ──────────────────────────────────────────────
# 数仓（DW）HTTP 接口查询
# ──────────────────────────────────────────────

def query_dw(sql: str) -> pd.DataFrame:
    """
    通过 LEO HTTP 接口查询数仓，返回 DataFrame
    触发限流（429）时自动休眠 2 分钟后重试一次

    参数:
        sql  要执行的 SELECT 语句
    返回:
        pd.DataFrame  查询结果，失败时返回空 DataFrame
    """
    url = "http://leo.fds.jd.com/query/api-list"
    headers = {"Content-Type": "application/json"}
    payload = {
        "apiGroupName": "xjk_dashboard",
        "apiName": "query_dmc_ll_by_sql",
        "appToken": "b9008f5eb35e5ba9cb68969dff2be1b1",
        "requestId": "query_dmc_ll_by_sql",
        "stringSubs": {"sql": sql},
    }

    for attempt in range(2):
        try:
            resp = requests.post(url, headers=headers, data=json.dumps(payload), timeout=60)
        except Exception as e:
            print(f"[DW] HTTP 请求异常: {e}")
            return pd.DataFrame()

        if resp.status_code != 200:
            print(f"[DW] HTTP 状态码异常: {resp.status_code}，响应: {resp.text}")
            return pd.DataFrame()

        result = json.loads(resp.content.decode("utf-8"))
        status = result.get("status")

        if status == 200:
            rows = result.get("result") or []
            df = pd.DataFrame(rows)
            print(f"[DW] 查询完成，返回 {len(df)} 行")
            return df
        elif status == 429:
            print(f"[DW] 触发限流，2 分钟后重试（第 {attempt + 1} 次）... sql: {sql[:80]}")
            time.sleep(120)
        else:
            print(f"[DW] 查询异常，status={status}，响应: {resp.text}")
            return pd.DataFrame()

    print("[DW] 重试后仍失败，返回空 DataFrame")
    return pd.DataFrame()


# ──────────────────────────────────────────────
# 使用示例
# ──────────────────────────────────────────────

# ──────────────────────────────────────────────
# KTR数据库插入操作
# ──────────────────────────────────────────────

def insert_ktr_db(sql: str, params=None) -> bool:
    """
    连接KTR数据库执行INSERT/UPDATE/DELETE操作
    参数:
        sql     要执行的SQL语句
        params  SQL参数元组或列表
    返回:
        bool    操作是否成功
    """
    conn = None
    try:
        conn = pymysql.connect(
            host="10.24.58.46",
            # host="mydb-ktrfinancialdata-01.db.jdfin.local",
            port=3306,
            user="r_financial_data",
            password="Ao3Swlxi91g6",
            database="ktr_financial_data",
            charset="utf8mb4",
            connect_timeout=10,
            autocommit=False
        )
        with conn.cursor() as cursor:
            if params:
                cursor.execute(sql, params)
            else:
                cursor.execute(sql)
            conn.commit()
            print(f"[MySQL] 插入操作完成，影响 {cursor.rowcount} 行")
            return True
    except Exception as e:
        if conn:
            conn.rollback()
        print(f"[MySQL] 插入操作异常: {e}")
        return False
    finally:
        if conn:
            conn.close()

# ──────────────────────────────────────────────
# KTR数据库批量插入操作
# ──────────────────────────────────────────────

def insert_ktr_db_batch(sql: str, params_list: list) -> bool:
    """
    连接KTR数据库执行批量INSERT操作
    参数:
        sql         要执行的SQL语句模板
        params_list 参数列表，每个元素是一个参数元组
    返回:
        bool        操作是否成功
    """
    conn = None
    try:
        conn = pymysql.connect(
            host="10.24.58.46",
            # host="mydb-ktrfinancialdata-01.db.jdfin.local",
            port=3306,
            user="r_financial_data",
            password="Ao3Swlxi91g6",
            database="ktr_financial_data",
            charset="utf8mb4",
            connect_timeout=10,
            autocommit=False
        )
        with conn.cursor() as cursor:
            cursor.executemany(sql, params_list)
            conn.commit()
            print(f"[MySQL] 批量插入完成，影响 {cursor.rowcount} 行")
            return True
    except Exception as e:
        if conn:
            conn.rollback()
        print(f"[MySQL] 批量插入异常: {e}")
        return False
    finally:
        if conn:
            conn.close()

if __name__ == "__main__":

    # ① 查询 MySQL
    mysql_sql = "SELECT * FROM LC_ExgIndChange LIMIT 10"
    df_mysql = query_hsjy_db(sql=mysql_sql)
    print(
        "────────────────────恒生聚源──────────────────────────"
    )
    print(df_mysql.head())

    # ② 查询 MySQL
    mysql_sql = "SELECT * FROM fund_status LIMIT 10"
    df_mysql = query_ths_db(sql=mysql_sql)
    print(
        "────────────────────同花顺──────────────────────────"
    )
    print(df_mysql.head())

    # ③ 查询数仓
    dw_sql = """
        SELECT
            etl_dt, rec_id, fund_code, net_worth, nav_date,
            day_chg_rate, week_chg_rate, last_1mth_chg_rate,
            last_3mth_chg_rate, last_6mth_chg_rate, this_year_chg_rate,
            last_1year_chg_rate, last_2year_chg_rate, last_3year_chg_rate,
            last_5year_chg_rate, last_10year_chg_rate, setup_chg_rate,
            data_src_no, valid_flag, create_time, modify_time
        FROM idm.idm_f01_fin_fund_net_worth_ltst_prfm_s_d
        ORDER BY nav_date DESC
    """
    df_dw = query_dw(dw_sql)
    print(
        "────────────────────数仓──────────────────────────"
    )
    print(df_dw.head())