# -*- coding: utf-8 -*-
"""
工具函数模块
提供通用的辅助功能
"""

import os
import re
from pathlib import Path

# 获取项目根目录
ROOT_DIR = Path(__file__).parent.parent.parent


def ensure_dir(path: str) -> str:
    """
    确保目录存在，不存在则创建
    
    Args:
        path: 目录路径
        
    Returns:
        创建后的目录路径
    """
    os.makedirs(path, exist_ok=True)
    return path


def get_data_dir(knowledge_id: str) -> str:
    """
    获取知识库数据目录: data/{id}/
    
    Args:
        knowledge_id: 知识库唯一标识
        
    Returns:
        数据目录的绝对路径
    """
    data_dir = ROOT_DIR / "data" / knowledge_id
    return str(data_dir)


def get_csv_dir(knowledge_id: str) -> str:
    """
    获取 CSV 文件目录: data/{id}/csv_files/
    
    Args:
        knowledge_id: 知识库唯一标识
        
    Returns:
        CSV 目录的绝对路径
    """
    csv_dir = ROOT_DIR / "data" / knowledge_id / "csv_files"
    return str(csv_dir)


def validate_knowledge_id(knowledge_id: str) -> bool:
    """
    校验知识库 ID 合法性
    
    规则:
        - 不能为空
        - 长度在 1-128 之间
        - 只能包含字母、数字、下划线、短横线
        - 不能以点号开头（避免隐藏目录）
    
    Args:
        knowledge_id: 知识库 ID
        
    Returns:
        True 表示合法，False 表示不合法
    """
    if not knowledge_id:
        return False
    
    if not isinstance(knowledge_id, str):
        return False
    
    # 长度检查
    if len(knowledge_id) < 1 or len(knowledge_id) > 128:
        return False
    
    # 不能以点号开头
    if knowledge_id.startswith('.'):
        return False
    
    # 只允许字母、数字、下划线、短横线
    pattern = r'^[a-zA-Z0-9_\-]+$'
    if not re.match(pattern, knowledge_id):
        return False
    
    return True
