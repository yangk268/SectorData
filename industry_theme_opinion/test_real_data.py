#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""测试真实数据获取功能"""

import sys
import os

# 添加项目根目录到路径
if __name__ == "__main__":
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)

from industry_theme_opinion.main import generate_theme_opinion
from industry_theme_opinion.config import get_runtime_config


def test_mock_data():
    """测试mock数据"""
    print("=== 测试Mock数据 ===")
    result = generate_theme_opinion("新能源")
    print(f"主题: 新能源")
    print(f"成功: {result.get('success')}")
    print(f"阶段: {result.get('stage')}")
    print(f"消息: {result.get('message')}")
    print()


def test_real_data():
    """测试真实数据"""
    print("=== 测试真实数据 ===")
    
    # 板块映射
    sector_mapping = {
        "白酒": "012433.SH",
        "医药生物": "399989.SZ",
        "新能源": "399808.SZ",  # 新能源指数示例
    }
    
    for theme_name, sector_id in sector_mapping.items():
        print(f"测试主题: {theme_name}, 板块ID: {sector_id}")
        
        # 配置数据库连接（根据实际环境修改）
        runtime_config = get_runtime_config()
        runtime_config["database"] = {
            "host": "localhost",
            "port": 3306,
            "user": "your_username",
            "password": "your_password",
            "database": "ktrdata",
            "charset": "utf8mb4"
        }
        
        try:
            result = generate_theme_opinion(theme_name, sector_id=sector_id, runtime_config=runtime_config)
            print(f"  成功: {result.get('success')}")
            print(f"  阶段: {result.get('stage')}")
            print(f"  消息: {result.get('message')}")
            
            # 显示各维度数据获取情况
            dimension_opinions = result.get('dimension_opinions', {})
            for dimension, opinion in dimension_opinions.items():
                if opinion.get('success'):
                    print(f"  {dimension}: 成功")
                else:
                    print(f"  {dimension}: 失败 - {opinion.get('error_message', '未知错误')}")
            
        except Exception as e:
            print(f"  错误: {str(e)}")
        
        print()


if __name__ == "__main__":
    print("行业主题观点系统 - 数据获取测试")
    print("=" * 50)
    
    # 先测试mock数据
    test_mock_data()
    
    # 再测试真实数据
    test_real_data()
    
    print("测试完成！")
    print("\n使用说明:")
    print("1. 确保已安装pymysql和pandas: pip install pymysql pandas")
    print("2. 修改数据库配置为你的实际数据库连接信息")
    print("3. 运行: python test_real_data.py")