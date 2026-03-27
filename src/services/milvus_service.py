# -*- coding: utf-8 -*-
"""
Milvus 向量数据库服务模块
管理知识库的向量存储和检索
"""

import logging
import re
import time
from typing import List, Dict, Optional

from pymilvus import (
    connections,
    Collection,
    FieldSchema,
    CollectionSchema,
    DataType,
    utility
)

from config import Config

# 配置日志
logger = logging.getLogger(__name__)


class MilvusService:
    """Milvus 向量数据库服务：管理知识库的向量存储和检索"""
    
    COLLECTION_PREFIX = "kb_"  # Collection 名称前缀
    VECTOR_DIM = Config.EMBEDDING_VECTOR_LENGTH  # 向量维度，从配置读取
    
    # 连接重试配置
    MAX_RETRY_TIMES = 3
    RETRY_INTERVAL = 2  # 秒
    
    def __init__(self):
        """
        初始化 Milvus 服务
        从 Config 读取 Milvus 配置
        """
        self.host = Config.MILVUS_URL
        self.port = Config.MILVUS_PORT
        self._connected = False
        self._alias = "default"
        
        logger.info(f"MilvusService 初始化，目标地址: {self.host}:{self.port}")
    
    def _ensure_connected(self) -> None:
        """
        确保已连接到 Milvus
        包含重试逻辑
        """
        if self._connected:
            # 检查连接是否仍然有效
            try:
                connections.list_connections()
                return
            except Exception:
                self._connected = False
        
        last_exception = None
        
        for attempt in range(1, self.MAX_RETRY_TIMES + 1):
            try:
                start_time = time.time()
                
                # 尝试断开已有连接（忽略错误）
                try:
                    connections.disconnect(self._alias)
                except Exception:
                    pass
                
                # 建立新连接
                connections.connect(
                    alias=self._alias,
                    host=self.host,
                    port=self.port
                )
                
                elapsed_time = time.time() - start_time
                self._connected = True
                logger.info(f"Milvus 连接成功，耗时: {elapsed_time:.3f}s")
                return
                
            except Exception as e:
                last_exception = e
                logger.warning(
                    f"Milvus 连接失败（尝试 {attempt}/{self.MAX_RETRY_TIMES}），"
                    f"错误: {str(e)}"
                )
                
                if attempt < self.MAX_RETRY_TIMES:
                    time.sleep(self.RETRY_INTERVAL)
        
        # 所有重试都失败
        logger.error(f"Milvus 连接失败，已重试 {self.MAX_RETRY_TIMES} 次")
        raise ConnectionError(f"无法连接到 Milvus: {last_exception}")
    
    def _get_collection_name(self, knowledge_id: str) -> str:
        """
        生成 Collection 名称: kb_{knowledge_id}
        
        Args:
            knowledge_id: 知识库ID
            
        Returns:
            合法的 Collection 名称（只包含字母数字下划线）
        """
        # 移除非法字符，只保留字母、数字、下划线
        safe_id = re.sub(r'[^a-zA-Z0-9_]', '_', knowledge_id)
        # 确保不以数字开头
        if safe_id and safe_id[0].isdigit():
            safe_id = "n" + safe_id
        return f"{self.COLLECTION_PREFIX}{safe_id}"
    
    def init_collection(self, knowledge_id: str) -> Collection:
        """
        为知识库创建 Milvus Collection（如果不存在）
        
        Schema 字段:
        - id: INT64, 主键, auto_id=True
        - knowledge_id: VARCHAR(128), 知识库ID
        - table_name: VARCHAR(256), 表名
        - text_type: VARCHAR(32), 文本类型 ("schema" 或 "combined")
        - text_content: VARCHAR(8192), 原始文本内容
        - embedding: FLOAT_VECTOR, 向量
        
        创建后建立 IVF_FLAT 索引（metric_type=COSINE）
        
        Args:
            knowledge_id: 知识库ID
            
        Returns:
            Collection 对象
        """
        self._ensure_connected()
        
        collection_name = self._get_collection_name(knowledge_id)
        start_time = time.time()
        
        # 检查 Collection 是否已存在
        if utility.has_collection(collection_name):
            logger.info(f"Collection '{collection_name}' 已存在，直接返回")
            collection = Collection(collection_name)
            collection.load()
            return collection
        
        logger.info(f"开始创建 Collection: {collection_name}")
        
        # 定义 Schema
        fields = [
            FieldSchema(
                name="id",
                dtype=DataType.INT64,
                is_primary=True,
                auto_id=True,
                description="主键ID"
            ),
            FieldSchema(
                name="knowledge_id",
                dtype=DataType.VARCHAR,
                max_length=128,
                description="知识库ID"
            ),
            FieldSchema(
                name="table_name",
                dtype=DataType.VARCHAR,
                max_length=256,
                description="表名"
            ),
            FieldSchema(
                name="text_type",
                dtype=DataType.VARCHAR,
                max_length=32,
                description="文本类型: schema 或 combined"
            ),
            FieldSchema(
                name="text_content",
                dtype=DataType.VARCHAR,
                max_length=8192,
                description="原始文本内容"
            ),
            FieldSchema(
                name="embedding",
                dtype=DataType.FLOAT_VECTOR,
                dim=self.VECTOR_DIM,
                description="文本向量"
            )
        ]
        
        schema = CollectionSchema(
            fields=fields,
            description=f"知识库 {knowledge_id} 的向量存储"
        )
        
        # 创建 Collection
        collection = Collection(
            name=collection_name,
            schema=schema
        )
        
        # 创建 IVF_FLAT 索引
        index_params = {
            "metric_type": "COSINE",
            "index_type": "IVF_FLAT",
            "params": {"nlist": 128}
        }
        
        collection.create_index(
            field_name="embedding",
            index_params=index_params
        )
        
        # 加载 Collection 到内存
        collection.load()
        
        elapsed_time = time.time() - start_time
        logger.info(
            f"Collection '{collection_name}' 创建完成，"
            f"向量维度: {self.VECTOR_DIM}，耗时: {elapsed_time:.3f}s"
        )
        
        return collection
    
    def _insert_vector(
        self,
        knowledge_id: str,
        table_name: str,
        text_type: str,
        text_content: str,
        vector: List[float]
    ) -> None:
        """
        内部方法：插入向量数据
        
        Args:
            knowledge_id: 知识库ID
            table_name: 表名
            text_type: 文本类型
            text_content: 原始文本
            vector: 向量
        """
        start_time = time.time()
        
        # 确保 Collection 存在
        collection = self.init_collection(knowledge_id)
        
        # 截断过长的文本内容
        if len(text_content) > 8000:
            text_content = text_content[:8000]
            logger.warning(f"文本内容超过8000字符，已截断")
        
        # 准备数据
        data = [
            [knowledge_id],      # knowledge_id
            [table_name],        # table_name
            [text_type],         # text_type
            [text_content],      # text_content
            [vector]             # embedding
        ]
        
        # 插入数据
        collection.insert(data)
        
        # 刷新确保持久化
        collection.flush()
        
        elapsed_time = time.time() - start_time
        logger.debug(
            f"向量插入完成，knowledge_id: {knowledge_id}, "
            f"table_name: {table_name}, text_type: {text_type}, "
            f"耗时: {elapsed_time:.3f}s"
        )
    
    def insert_schema_vector(
        self,
        knowledge_id: str,
        table_name: str,
        schema_text: str,
        vector: List[float]
    ) -> None:
        """
        存储 schema 文本的向量
        
        Args:
            knowledge_id: 知识库ID
            table_name: 表名
            schema_text: schema 描述文本
            vector: 向量
        """
        self._insert_vector(
            knowledge_id=knowledge_id,
            table_name=table_name,
            text_type="schema",
            text_content=schema_text,
            vector=vector
        )
        logger.info(f"Schema 向量存储成功: {table_name}")
    
    def insert_combined_vector(
        self,
        knowledge_id: str,
        table_name: str,
        combined_text: str,
        vector: List[float]
    ) -> None:
        """
        存储组合文本的向量
        
        Args:
            knowledge_id: 知识库ID
            table_name: 表名
            combined_text: 组合文本
            vector: 向量
        """
        self._insert_vector(
            knowledge_id=knowledge_id,
            table_name=table_name,
            text_type="combined",
            text_content=combined_text,
            vector=vector
        )
        logger.info(f"Combined 向量存储成功: {table_name}")
    
    def search_similar(
        self,
        knowledge_id: str,
        query_vector: List[float],
        top_k: int = 5
    ) -> List[Dict]:
        """
        相似度检索
        
        Args:
            knowledge_id: 知识库ID
            query_vector: 查询向量
            top_k: 返回结果数量
            
        Returns:
            检索结果列表: [{"table_name": str, "text_type": str, "text_content": str, "score": float}]
        """
        self._ensure_connected()
        
        collection_name = self._get_collection_name(knowledge_id)
        start_time = time.time()
        
        # 检查 Collection 是否存在
        if not utility.has_collection(collection_name):
            logger.warning(f"Collection '{collection_name}' 不存在")
            return []
        
        collection = Collection(collection_name)
        collection.load()
        
        # 搜索参数
        search_params = {
            "metric_type": "COSINE",
            "params": {"nprobe": 16}
        }
        
        # 使用 knowledge_id 作为过滤条件
        expr = f'knowledge_id == "{knowledge_id}"'
        
        # 执行搜索
        results = collection.search(
            data=[query_vector],
            anns_field="embedding",
            param=search_params,
            limit=top_k,
            expr=expr,
            output_fields=["table_name", "text_type", "text_content"]
        )
        
        elapsed_time = time.time() - start_time
        
        # 解析结果
        search_results = []
        for hits in results:
            for hit in hits:
                search_results.append({
                    "table_name": hit.entity.get("table_name"),
                    "text_type": hit.entity.get("text_type"),
                    "text_content": hit.entity.get("text_content"),
                    "score": hit.score
                })
        
        logger.info(
            f"相似度检索完成，knowledge_id: {knowledge_id}, "
            f"结果数量: {len(search_results)}, 耗时: {elapsed_time:.3f}s"
        )
        
        return search_results
    
    def delete_collection(self, knowledge_id: str) -> None:
        """
        删除知识库对应的 Collection
        
        Args:
            knowledge_id: 知识库ID
        """
        self._ensure_connected()
        
        collection_name = self._get_collection_name(knowledge_id)
        start_time = time.time()
        
        # 检查 Collection 是否存在
        if not utility.has_collection(collection_name):
            logger.info(f"Collection '{collection_name}' 不存在，无需删除")
            return
        
        # 删除 Collection
        utility.drop_collection(collection_name)
        
        elapsed_time = time.time() - start_time
        logger.info(f"Collection '{collection_name}' 已删除，耗时: {elapsed_time:.3f}s")
    
    def get_collection_stats(self, knowledge_id: str) -> Optional[Dict]:
        """
        获取 Collection 统计信息
        
        Args:
            knowledge_id: 知识库ID
            
        Returns:
            统计信息字典，包含 entity_count 等；如果 Collection 不存在返回 None
        """
        self._ensure_connected()
        
        collection_name = self._get_collection_name(knowledge_id)
        
        if not utility.has_collection(collection_name):
            return None
        
        collection = Collection(collection_name)
        collection.flush()
        
        return {
            "name": collection_name,
            "entity_count": collection.num_entities,
            "vector_dim": self.VECTOR_DIM
        }


# 模块级单例
_milvus_service = None


def get_milvus_service() -> MilvusService:
    """
    获取 MilvusService 单例实例
    
    Returns:
        MilvusService 实例
    """
    global _milvus_service
    if _milvus_service is None:
        _milvus_service = MilvusService()
    return _milvus_service
