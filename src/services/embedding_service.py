# -*- coding: utf-8 -*-
"""
向量嵌入服务模块
使用 OpenAI 兼容 API 调用 text-embedding 模型生成文本向量
"""

import logging
import time
from typing import List

from openai import OpenAI

from config import Config

# 配置日志
logger = logging.getLogger(__name__)


class EmbeddingService:
    """文本向量化服务：使用 text-embedding 模型生成向量"""
    
    # 批量处理时每批最大数量
    BATCH_SIZE = 20
    
    def __init__(self):
        """
        初始化 Embedding 服务
        从 Config 读取 EMBEDDING 相关配置，初始化 OpenAI 客户端
        """
        self.api_key = Config.EMBEDDING_API_KEY
        self.base_url = Config.EMBEDDING_BASE_URL
        self.model_id = Config.EMBEDDING_MODEL_ID
        self.vector_dim = Config.EMBEDDING_VECTOR_LENGTH
        
        # 初始化 OpenAI 客户端（使用 EMBEDDING_BASE_URL 和 EMBEDDING_API_KEY）
        self.client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url
        )
        
        logger.info(f"EmbeddingService 初始化完成，模型: {self.model_id}, 向量维度: {self.vector_dim}")
    
    def embed_text(self, text: str) -> List[float]:
        """
        单条文本向量化
        
        Args:
            text: 待向量化的文本
            
        Returns:
            向量列表（浮点数）
            
        Raises:
            Exception: API 调用失败时抛出异常
        """
        if not text or not text.strip():
            logger.warning("输入文本为空，返回零向量")
            return [0.0] * self.vector_dim
        
        start_time = time.time()
        
        try:
            # 调用 OpenAI embeddings API
            response = self.client.embeddings.create(
                model=self.model_id,
                input=text
            )
            
            # 提取 embedding 向量
            embedding = response.data[0].embedding
            
            elapsed_time = time.time() - start_time
            logger.debug(f"单条文本向量化完成，耗时: {elapsed_time:.3f}s, 文本长度: {len(text)}")
            
            return embedding
            
        except Exception as e:
            elapsed_time = time.time() - start_time
            logger.error(f"文本向量化失败，耗时: {elapsed_time:.3f}s, 错误: {str(e)}")
            raise
    
    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """
        批量文本向量化
        
        Args:
            texts: 待向量化的文本列表
            
        Returns:
            向量列表，顺序与输入文本一一对应
            
        Raises:
            Exception: API 调用失败时抛出异常
        """
        if not texts:
            logger.warning("输入文本列表为空")
            return []
        
        start_time = time.time()
        all_embeddings = []
        total_texts = len(texts)
        
        logger.info(f"开始批量向量化，共 {total_texts} 条文本")
        
        try:
            # 分批处理，每批最多 BATCH_SIZE 条
            for batch_start in range(0, total_texts, self.BATCH_SIZE):
                batch_end = min(batch_start + self.BATCH_SIZE, total_texts)
                batch_texts = texts[batch_start:batch_end]
                
                # 过滤空文本，记录原始位置
                valid_indices = []
                valid_texts = []
                for i, text in enumerate(batch_texts):
                    if text and text.strip():
                        valid_indices.append(i)
                        valid_texts.append(text)
                
                # 初始化当前批次的结果（默认零向量）
                batch_embeddings = [[0.0] * self.vector_dim for _ in batch_texts]
                
                if valid_texts:
                    batch_start_time = time.time()
                    
                    # 调用 API
                    response = self.client.embeddings.create(
                        model=self.model_id,
                        input=valid_texts
                    )
                    
                    # 将结果填充到正确位置
                    for j, embedding_data in enumerate(response.data):
                        original_index = valid_indices[j]
                        batch_embeddings[original_index] = embedding_data.embedding
                    
                    batch_elapsed = time.time() - batch_start_time
                    logger.debug(
                        f"批次 {batch_start // self.BATCH_SIZE + 1} 完成，"
                        f"处理 {len(valid_texts)} 条有效文本，耗时: {batch_elapsed:.3f}s"
                    )
                
                all_embeddings.extend(batch_embeddings)
            
            elapsed_time = time.time() - start_time
            logger.info(f"批量向量化完成，共 {total_texts} 条文本，总耗时: {elapsed_time:.3f}s")
            
            return all_embeddings
            
        except Exception as e:
            elapsed_time = time.time() - start_time
            logger.error(f"批量向量化失败，已处理 {len(all_embeddings)} 条，耗时: {elapsed_time:.3f}s, 错误: {str(e)}")
            raise


# 模块级单例
_embedding_service = None


def get_embedding_service() -> EmbeddingService:
    """
    获取 EmbeddingService 单例实例
    
    Returns:
        EmbeddingService 实例
    """
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service
