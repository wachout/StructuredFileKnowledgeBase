# -*- coding: utf-8 -*-
"""
统一配置模块
使用 python-dotenv 加载环境变量，提供项目所有配置项
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# 获取项目根目录（config.py 在 src/ 下，所以需要向上一级）
ROOT_DIR = Path(__file__).parent.parent
ENV_PATH = ROOT_DIR / '.env'

# 加载 .env 文件
load_dotenv(dotenv_path=ENV_PATH)


class Config:
    """统一配置类，包含所有数据库和模型配置项"""
    
    # ==================== 服务配置 ====================
    APP_HOST = os.environ.get('APP_HOST', '0.0.0.0')
    APP_PORT = int(os.environ.get('APP_PORT', 5000))
    
    # ==================== Neo4j 配置 ====================
    NEO4J_URI = os.environ.get('NEO4J_URI', 'bolt://localhost:7687')
    NEO4J_USERNAME = os.environ.get('NEO4J_USERNAME', 'neo4j')
    NEO4J_PASSWORD = os.environ.get('NEO4J_PASSWORD', 'password')
    NEO4J_FLAG = os.environ.get('NEO4J_FLAG', 'False').lower() == 'true'
    
    # ==================== Elasticsearch 配置 ====================
    ELASTICSEARCH_URL = os.environ.get('ELASTICSEARCH_URL', 'https://localhost:9200')
    ELASTICSEARCH_NAME = os.environ.get('ELASTICSEARCH_NAME', 'elastic')
    ELASTICSEARCH_PASSWORD = os.environ.get('ELASTICSEARCH_PASSWORD', '')
    ELASTICSEARCH_INDEX = os.environ.get('ELASTICSEARCH_INDEX', 'knowledge_base')
    
    # ==================== Milvus 配置 ====================
    MILVUS_URL = os.environ.get('MILVUS_URL', 'localhost')
    MILVUS_PORT = int(os.environ.get('MILVUS_PORT', '19530'))
    MILVUS_FLAG = os.environ.get('MILVUS_FLAG', 'False').lower() == 'true'
    
    # ==================== Qwen LLM 配置 ====================
    QWEN_API_KEY = os.environ.get('QWEN_API_KEY', '')
    QWEN_BASE_URL = os.environ.get('QWEN_BASE_URL', 'https://dashscope.aliyuncs.com/compatible-mode/v1')
    QWEN_MODEL_ID = os.environ.get('QWEN_MODEL_ID', 'qwen-turbo')
    QWEN_MODEL_NAME = os.environ.get('QWEN_MODEL_NAME', 'qwen-turbo')
    QWEN_MODEL_LONG = os.environ.get('QWEN_MODEL_LONG', 'qwen-plus')
    QWEN_BASE_URL_LONG = os.environ.get('QWEN_BASE_URL_LONG', 'https://dashscope.aliyuncs.com/compatible-mode/v1')
    QWEN_TYPE = os.environ.get('QWEN_TYPE', 'False').lower() == 'true'
    
    # ==================== Embedding 向量模型配置 ====================
    EMBEDDING_API_KEY = os.environ.get('EMBEDDING_API_KEY', '')
    EMBEDDING_BASE_URL = os.environ.get('EMBEDDING_BASE_URL', 'https://dashscope.aliyuncs.com/compatible-mode/v1')
    EMBEDDING_MODEL_ID = os.environ.get('EMBEDDING_MODEL_ID', 'text-embedding-v2')
    EMBEDDING_MODEL_NAME = os.environ.get('EMBEDDING_MODEL_NAME', 'text-embedding-v2')
    EMBEDDING_VECTOR_LENGTH = int(os.environ.get('EMBEDDING_VECTOR_LENGTH', '1536'))
    
    @classmethod
    def to_dict(cls) -> dict:
        """将配置转换为字典格式，便于调试"""
        return {
            key: getattr(cls, key)
            for key in dir(cls)
            if not key.startswith('_') and key.isupper()
        }
