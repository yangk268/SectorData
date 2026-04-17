#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
最简单的LLM调用示例 - 从llm_consumer_demo.py提取的核心功能
作者: JoyCode Assistant
日期: 2024
功能: 演示如何简单调用大模型进行文本生成
"""

import json
import time
from openai import OpenAI

# LLM配置
LLM_URL = "https://modelservice.jdcloud.com/v1/"
APP_KEY = "pk-74a3b592-c9bc-49c6-928b-770c39acd3bd"

def _is_rate_limit_error(error_text: str) -> bool:
    """识别429/限流类错误。"""
    txt = (error_text or "").lower()
    return (
        ("429" in txt)
        or ("rate_limit" in txt)
        or ("tokens limit for minute" in txt)
        or ("访问限制" in txt)
    )


def simple_llm_call(prompt_sys: str, prompt_usr: str, model: str = "Gemini-2.5-pro"):
    """
    最简单的LLM调用函数
    
    Args:
        prompt_sys: 系统提示词 - 定义AI角色和行为规范
        prompt_usr: 用户提示词 - 具体的查询内容
        model: 模型名称，默认为"Gemini-2.5-pro"
        
    Returns:
        tuple: (完整响应对象, 文本内容)
        
    示例:
        >>> response, text = simple_llm_call("你是一个 helpful assistant", "介绍一下人工智能")
        >>> print(text)
    """
    # 初始化OpenAI客户端
    client = OpenAI(
        api_key=APP_KEY,
        base_url=LLM_URL,
    )

    # 构建消息
    messages = [
        {"role": "system", "content": prompt_sys},
        {"role": "user", "content": prompt_usr}
    ]

    max_attempts = 4
    backoff_seconds = [2, 5, 10]

    for attempt in range(1, max_attempts + 1):
        try:
            # 发送请求并统计回复耗时
            request_start = time.perf_counter()
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.7,  # 适中的温度值
                stream=False
            )
            elapsed_seconds = time.perf_counter() - request_start
            print(f"LLM回复耗时: {elapsed_seconds:.3f} 秒")

            # 提取文本内容
            content = response.choices[0].message.content
            # 如果content是字典且包含text字段，则提取纯文本
            if isinstance(content, dict) and 'text' in content:
                text = content['text']
            else:
                text = content

            # 返回完整响应对象和文本内容
            return response, text

        except Exception as e:
            err = str(e)
            is_rate_limited = _is_rate_limit_error(err)
            is_last_attempt = attempt >= max_attempts
            print(f"LLM调用失败(第{attempt}/{max_attempts}次): {err}")

            if is_rate_limited and not is_last_attempt:
                sleep_seconds = backoff_seconds[min(attempt - 1, len(backoff_seconds) - 1)]
                print(f"检测到限流，等待 {sleep_seconds} 秒后重试...")
                time.sleep(sleep_seconds)
                continue

            return None, f"调用失败: {err}"

def demo_simple_call():
    """演示简单的LLM调用"""
    print("=== 最简单的LLM调用演示 ===")
    
    # 系统提示词
    prompt_sys = ""
    
    # 用户问题
    prompt_usr = "请简要介绍新能源行业的发展前景，用200字以内回答。"
    
    print(f"系统提示词: {prompt_sys}")
    print(f"用户问题: {prompt_usr}")
    print("正在调用LLM...")
    
    # 调用LLM，获取完整响应对象和文本内容
    response, text = simple_llm_call(prompt_sys, prompt_usr, model="DeepSeek-R1-0528")
    
    print("\n=== 完整响应对象 ===")
    print(response)
    
    print("\n=== 提取的文本内容 ===")
    print(text)
    
    return response, text

if __name__ == "__main__":
    # 运行演示
    demo_simple_call()