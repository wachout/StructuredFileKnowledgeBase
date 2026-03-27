# -*- coding: utf-8 -*-
"""
Elasticsearch 存储服务
用于存储和检索知识库的表结构文本信息
"""

import re
import logging
from datetime import datetime
from typing import Optional

from elasticsearch import Elasticsearch
from elasticsearch.exceptions import NotFoundError, ConnectionError as ESConnectionError

from config import Config

logger = logging.getLogger(__name__)


class ElasticsearchService:
    """Elasticsearch 服务：存储和检索知识库的表结构文本"""
    
    INDEX_PREFIX = "kb_"  # 索引名称前缀
    
    def __init__(self):
        """初始化 ES 服务，使用懒加载方式初始化客户端"""
        self._client: Optional[Elasticsearch] = None
    
    def _get_client(self) -> Elasticsearch:
        """
        获取 ES 客户端（懒初始化）
        使用 HTTPS + 基本认证连接 Elasticsearch
        """
        if self._client is None:
            logger.info(f"初始化 Elasticsearch 客户端，连接地址: {Config.ELASTICSEARCH_URL}")
            self._client = Elasticsearch(
                hosts=[Config.ELASTICSEARCH_URL],
                basic_auth=(Config.ELASTICSEARCH_NAME, Config.ELASTICSEARCH_PASSWORD),
                verify_certs=False,  # 本地自签名证书，不验证
                ssl_show_warn=False  # 不显示 SSL 警告
            )
            logger.info("Elasticsearch 客户端初始化成功")
        return self._client
    
    def _get_index_name(self, knowledge_id: str) -> str:
        """
        生成索引名称: kb_{knowledge_id}
        确保名称合法（小写，只含字母数字下划线短横线）
        
        Args:
            knowledge_id: 知识库唯一标识
            
        Returns:
            合法的 ES 索引名称
        """
        # 转换为小写
        name = f"{self.INDEX_PREFIX}{knowledge_id}".lower()
        # 只保留字母、数字、下划线和短横线
        name = re.sub(r'[^a-z0-9_\-]', '_', name)
        return name
    
    def init_index(self, knowledge_id: str) -> None:
        """
        创建知识库对应的 ES 索引（如果不存在）
        索引创建是幂等的，如果已存在则跳过
        
        Args:
            knowledge_id: 知识库唯一标识
        """
        client = self._get_client()
        index_name = self._get_index_name(knowledge_id)
        
        # 检查索引是否已存在
        if client.indices.exists(index=index_name):
            logger.info(f"索引 {index_name} 已存在，跳过创建")
            return
        
        # 定义索引映射
        mapping = {
            "mappings": {
                "properties": {
                    "knowledge_id": {"type": "keyword"},
                    "table_name": {"type": "keyword"},
                    "table_description": {"type": "text", "analyzer": "standard"},
                    "columns_text": {"type": "text", "analyzer": "standard"},
                    "combined_text": {"type": "text", "analyzer": "standard"},
                    "schema_json": {"type": "text", "index": False},
                    "created_at": {"type": "date"}
                }
            },
            "settings": {
                "number_of_shards": 1,
                "number_of_replicas": 0
            }
        }
        
        try:
            client.indices.create(index=index_name, body=mapping)
            logger.info(f"成功创建索引: {index_name}")
        except Exception as e:
            logger.error(f"创建索引 {index_name} 失败: {str(e)}")
            raise
    
    def index_table_info(self, knowledge_id: str, table_name: str,
                         table_description: str, columns_text: str,
                         combined_text: str, schema_json: str) -> str:
        """
        索引表信息到 ES
        
        Args:
            knowledge_id: 知识库唯一标识
            table_name: 表名
            table_description: 表描述
            columns_text: 列信息文本
            combined_text: 组合文本（用于全文检索）
            schema_json: 原始 schema JSON 字符串
            
        Returns:
            文档 ID
        """
        client = self._get_client()
        index_name = self._get_index_name(knowledge_id)
        
        # 构建文档
        doc = {
            "knowledge_id": knowledge_id,
            "table_name": table_name,
            "table_description": table_description,
            "columns_text": columns_text,
            "combined_text": combined_text,
            "schema_json": schema_json,
            "created_at": datetime.utcnow().isoformat()
        }
        
        try:
            # 使用 table_name 作为文档 ID，便于更新和去重
            doc_id = f"{knowledge_id}_{table_name}"
            response = client.index(index=index_name, id=doc_id, document=doc)
            logger.info(f"成功索引表信息: {table_name} -> 文档ID: {response['_id']}")
            return response['_id']
        except Exception as e:
            logger.error(f"索引表信息失败 [{table_name}]: {str(e)}")
            raise
    
    def search_text(self, knowledge_id: str, query: str, top_k: int = 5) -> list[dict]:
        """
        全文检索
        在 combined_text, table_description, columns_text 字段中搜索
        
        Args:
            knowledge_id: 知识库唯一标识
            query: 搜索查询文本
            top_k: 返回结果数量，默认 5
            
        Returns:
            搜索结果列表，每个元素包含:
            - table_name: 表名
            - table_description: 表描述
            - combined_text: 组合文本
            - score: 相关性分数
        """
        client = self._get_client()
        index_name = self._get_index_name(knowledge_id)
        
        # 检查索引是否存在
        if not client.indices.exists(index=index_name):
            logger.warning(f"索引 {index_name} 不存在，返回空结果")
            return []
        
        # 构建查询：在多个字段中搜索，并限制在指定 knowledge_id 的文档中
        search_query = {
            "query": {
                "bool": {
                    "must": [
                        {
                            "multi_match": {
                                "query": query,
                                "fields": ["combined_text^2", "table_description^1.5", "columns_text"],
                                "type": "best_fields",
                                "fuzziness": "AUTO"
                            }
                        }
                    ],
                    "filter": [
                        {"term": {"knowledge_id": knowledge_id}}
                    ]
                }
            },
            "size": top_k,
            "_source": ["table_name", "table_description", "combined_text"]
        }
        
        try:
            response = client.search(index=index_name, body=search_query)
            
            results = []
            for hit in response['hits']['hits']:
                source = hit['_source']
                results.append({
                    "table_name": source.get("table_name", ""),
                    "table_description": source.get("table_description", ""),
                    "combined_text": source.get("combined_text", ""),
                    "score": hit['_score']
                })
            
            logger.info(f"搜索完成，查询: '{query}'，返回 {len(results)} 条结果")
            return results
            
        except Exception as e:
            logger.error(f"搜索失败 [query={query}]: {str(e)}")
            raise
    
    def delete_index(self, knowledge_id: str) -> None:
        """
        删除知识库对应的索引
        
        Args:
            knowledge_id: 知识库唯一标识
        """
        client = self._get_client()
        index_name = self._get_index_name(knowledge_id)
        
        try:
            if client.indices.exists(index=index_name):
                client.indices.delete(index=index_name)
                logger.info(f"成功删除索引: {index_name}")
            else:
                logger.warning(f"索引 {index_name} 不存在，无需删除")
        except NotFoundError:
            logger.warning(f"索引 {index_name} 不存在，无需删除")
        except Exception as e:
            logger.error(f"删除索引 {index_name} 失败: {str(e)}")
            raise
    
    def check_connection(self) -> bool:
        """
        检查 ES 连接是否正常
        
        Returns:
            连接正常返回 True，否则返回 False
        """
        try:
            client = self._get_client()
            info = client.info()
            logger.info(f"Elasticsearch 连接正常，集群名称: {info.get('cluster_name', 'unknown')}")
            return True
        except ESConnectionError as e:
            logger.error(f"Elasticsearch 连接失败: {str(e)}")
            return False
        except Exception as e:
            logger.error(f"检查 Elasticsearch 连接时发生错误: {str(e)}")
            return False


# 模块级单例
_es_service: Optional[ElasticsearchService] = None


def get_elasticsearch_service() -> ElasticsearchService:
    """
    获取 ElasticsearchService 单例实例
    
    Returns:
        ElasticsearchService 实例
    """
    global _es_service
    if _es_service is None:
        _es_service = ElasticsearchService()
    return _es_service
