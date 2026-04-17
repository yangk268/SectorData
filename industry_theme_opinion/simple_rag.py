#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RAG搜索 - 简化版，只返回content和title"""

import json
import requests
import datetime
from typing import Optional, List, Dict, Any

RAG_SEARCH_URL = "http://jk-rag-search.jd.local/api/search"
TENANT_ID = "caifu"
KB_IDS = ["jr_news"]

# 默认过滤的来源列表（低质量评论区文章通常来自这些来源）
DEFAULT_EXCLUDE_SOURCES = ["COMMUNITY"]

# 来源字段名映射（支持多种可能的字段名）
SOURCE_FIELDS = ["publish_media"]


def _get_source(chunk: Dict[str, Any]) -> str:
    """从chunk中提取来源信息"""
    for field in SOURCE_FIELDS:
        if field in chunk:
            value = chunk[field]
            if isinstance(value, str):
                return value
            elif isinstance(value, dict) and "name" in value:
                return value["name"]
    return ""


def rag_search(
    query: str,
    keywords: Optional[List[str]] = None,
    kb_ids: List[str] = None,
    tenant_id: str = TENANT_ID,
    start_time: str = None,
    end_time: str = None,
    max_size: int = 10,
    is_gen: bool = True,
    model_name: str = "qwen3-30b-a3b-instruct-2507",
    exclude_sources: List[str] = None
) -> Dict[str, Any]:
    """RAG搜索核心函数 - 简化版返回值"""
    if start_time is None or end_time is None:
        now = datetime.datetime.now()
        end_time = now.strftime('%Y-%m-%d %H:%M:%S')
        start_time = (now - datetime.timedelta(days=30)).strftime('%Y-%m-%d %H:%M:%S')
    
    if kb_ids is None:
        kb_ids = KB_IDS
    
    # 使用默认排除列表，除非显式传入空列表
    if exclude_sources is None:
        exclude_sources = DEFAULT_EXCLUDE_SOURCES.copy()
    
    args = {
        "tenantId": tenant_id,
        "kbIds": kb_ids,
        "query": query,
        "startTime": start_time,
        "endTime": end_time,
        "maxSize": max_size,
        "stream": True,
        "keyword": keywords if keywords else [],
        "isGen": is_gen,
        "modelName": model_name
    }
    
    try:
        response = requests.post(url=RAG_SEARCH_URL, json=args, timeout=60)
        result = json.loads(response.text)
        
        if "data" in result:
            data = result["data"]
            
            # 提取chunk_docs中的content和title
            chunk_docs = data.get("chunk_docs", [])
            source_chunks = chunk_docs
            
            # 提取每个chunk的content和title，同时过滤指定来源
            simplified_chunks = []
            filtered_count = 0
            
            for chunk in source_chunks:
                # 获取来源信息并进行过滤
                chunk_source = ""
                if isinstance(chunk, dict):
                    chunk_source = _get_source(chunk)
                elif isinstance(chunk, str):
                    # 如果是字符串，尝试解析为JSON
                    try:
                        chunk_dict = json.loads(chunk)
                        chunk_source = _get_source(chunk_dict)
                    except:
                        pass
                
                # 如果来源在排除列表中，跳过
                if exclude_sources and any(
                    chunk_source.upper() == src.upper()
                    for src in exclude_sources
                ):
                    filtered_count += 1
                    continue
                
                if isinstance(chunk, dict):
                    chunk_info = {
                        "content": chunk.get("content", ""),
                        "title": chunk.get("title", ""),
                        "publish_time": chunk.get("publish_time", ""),
                        "source": chunk_source
                    }
                    simplified_chunks.append(chunk_info)
                elif isinstance(chunk, str):
                    # 如果是字符串，尝试解析为JSON
                    try:
                        chunk_dict = json.loads(chunk)
                        chunk_info = {
                            "content": chunk_dict.get("content", ""),
                            "title": chunk_dict.get("title", ""),
                            "publish_time": chunk_dict.get("publish_time", ""),
                            "source": chunk_source
                        }
                        simplified_chunks.append(chunk_info)
                    except:
                        simplified_chunks.append({
                            "content": chunk,
                            "title": "",
                            "publish_time": "",
                            "source": chunk_source
                        })
            
            # 按publish_time倒序排列
            simplified_chunks.sort(key=lambda x: x.get("publish_time", ""), reverse=True)
            
            return {
                "success": True,
                "chunks": simplified_chunks,
                "filtered_count": filtered_count
            }
        return {"success": False, "error": "no data"}
        
    except Exception as e:
        return {"success": False, "error": str(e)}


if __name__ == "__main__":
    import sys
    
    now = datetime.datetime.now()
    
    # 可配置参数
    query = "白银"
    keywords = ['']
    start_time = (now - datetime.timedelta(days=5)).strftime('%Y-%m-%d %H:%M:%S')
    end_time = now.strftime('%Y-%m-%d %H:%M:%S')
    max_size = 50
    is_gen = False
    model_name = "qwen3-30b-a3b-instruct-2507"
    
    print("RAG搜索 - 简化版")
    print(f"query: {query}")
    print(f"keywords: {keywords}")
    print(f"start_time: {start_time}")
    print(f"end_time: {end_time}")
    print(f"max_size: {max_size}")
    print("-" * 50)
    
    result = rag_search(
        query=query,
        keywords=keywords,
        start_time=start_time,
        end_time=end_time,
        max_size=max_size,
        is_gen=is_gen,
        model_name=model_name
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))