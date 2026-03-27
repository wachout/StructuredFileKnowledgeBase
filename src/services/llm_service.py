# -*- coding: utf-8 -*-
"""
LLM 服务模块
封装 Qwen 大模型的 OpenAI 兼容接口调用
"""

import json
import logging
import re
import time
from typing import Optional

from openai import OpenAI

from config import Config

# 配置日志
logger = logging.getLogger(__name__)


class LLMService:
    """封装 Qwen 大模型的 OpenAI 兼容接口调用"""
    
    def __init__(self):
        """
        初始化 LLM 服务
        从 Config 读取 Qwen 配置，初始化 OpenAI 客户端
        """
        self.api_key = Config.QWEN_API_KEY
        self.base_url = Config.QWEN_BASE_URL
        self.default_model = Config.QWEN_MODEL_ID
        
        if not self.api_key:
            logger.warning("QWEN_API_KEY 未配置，LLM 服务可能无法正常工作")
        
        # 初始化 OpenAI 客户端，使用 Qwen 的兼容接口
        self.client = OpenAI(
            api_key=self.api_key,
            base_url=self.base_url
        )
        
        logger.info(f"LLM 服务初始化完成，使用模型: {self.default_model}, 接口地址: {self.base_url}")
    
    def chat_completion(
        self, 
        messages: list, 
        model: Optional[str] = None, 
        temperature: float = 0.1,
        max_retries: int = 2
    ) -> str:
        """
        通用对话接口，返回模型回复文本
        
        参数:
            messages: 消息列表，格式为 [{"role": "system/user/assistant", "content": "..."}]
            model: 模型 ID，默认使用 Config.QWEN_MODEL_ID
            temperature: 温度参数，控制输出随机性，默认 0.1（更确定性）
            max_retries: 最大重试次数，默认 2
        
        返回:
            str: 模型回复的文本内容
        
        异常:
            RuntimeError: 当重试次数用尽仍然失败时抛出
        """
        model = model or self.default_model
        last_error = None
        
        for attempt in range(max_retries + 1):
            try:
                start_time = time.time()
                
                logger.debug(f"发起 LLM 调用 (尝试 {attempt + 1}/{max_retries + 1}), 模型: {model}")
                
                response = self.client.chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=temperature
                )
                
                elapsed_time = time.time() - start_time
                
                # 提取回复内容
                content = response.choices[0].message.content
                
                # 记录调用信息
                tokens_info = ""
                if response.usage:
                    tokens_info = f", tokens: {response.usage.total_tokens} (prompt: {response.usage.prompt_tokens}, completion: {response.usage.completion_tokens})"
                
                logger.info(f"LLM 调用成功，耗时: {elapsed_time:.2f}s{tokens_info}")
                logger.debug(f"LLM 回复内容: {content[:200]}..." if len(content) > 200 else f"LLM 回复内容: {content}")
                
                return content
                
            except Exception as e:
                last_error = e
                elapsed_time = time.time() - start_time
                logger.warning(f"LLM 调用失败 (尝试 {attempt + 1}/{max_retries + 1}), 耗时: {elapsed_time:.2f}s, 错误: {str(e)}")
                
                if attempt < max_retries:
                    # 等待一段时间后重试
                    wait_time = (attempt + 1) * 2  # 递增等待时间
                    logger.info(f"等待 {wait_time}s 后重试...")
                    time.sleep(wait_time)
        
        # 重试次数用尽，抛出异常
        error_msg = f"LLM 调用失败，已重试 {max_retries} 次: {str(last_error)}"
        logger.error(error_msg)
        raise RuntimeError(error_msg) from last_error
    
    def chat_completion_json(
        self, 
        messages: list, 
        model: Optional[str] = None, 
        temperature: float = 0.1,
        max_retries: int = 2
    ) -> dict:
        """
        对话接口，期望返回 JSON 格式，自动解析
        
        参数:
            messages: 消息列表
            model: 模型 ID
            temperature: 温度参数
            max_retries: 最大重试次数
        
        返回:
            dict: 解析后的 JSON 对象
        
        异常:
            ValueError: 当无法解析为有效 JSON 时抛出
        """
        # 调用 chat_completion 获取文本
        content = self.chat_completion(
            messages=messages,
            model=model,
            temperature=temperature,
            max_retries=max_retries
        )
        
        return self._parse_json_response(content)
    
    def _parse_json_response(self, content: str) -> dict:
        """
        解析 LLM 返回的 JSON 内容
        
        处理多种情况:
        1. 纯 JSON 字符串
        2. 被 markdown 代码块包裹的 JSON (```json ... ```)
        3. 被普通代码块包裹的 JSON (``` ... ```)
        
        参数:
            content: LLM 返回的原始文本
        
        返回:
            dict: 解析后的 JSON 对象
        
        异常:
            ValueError: 当无法解析为有效 JSON 时抛出
        """
        if not content:
            raise ValueError("LLM 返回内容为空")
        
        # 去除首尾空白
        content = content.strip()
        
        # 尝试 1: 直接解析为 JSON
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            logger.debug("直接 JSON 解析失败，尝试提取 markdown 代码块中的 JSON")
        
        # 尝试 2: 提取 ```json ... ``` 中的内容
        json_block_pattern = r'```json\s*([\s\S]*?)\s*```'
        matches = re.findall(json_block_pattern, content, re.IGNORECASE)
        
        if matches:
            for match in matches:
                try:
                    return json.loads(match.strip())
                except json.JSONDecodeError:
                    continue
            logger.debug("从 ```json``` 代码块提取 JSON 失败")
        
        # 尝试 3: 提取普通 ``` ... ``` 中的内容
        code_block_pattern = r'```\s*([\s\S]*?)\s*```'
        matches = re.findall(code_block_pattern, content)
        
        if matches:
            for match in matches:
                try:
                    return json.loads(match.strip())
                except json.JSONDecodeError:
                    continue
            logger.debug("从普通代码块提取 JSON 失败")
        
        # 尝试 4: 查找第一个 [ 或 { 开始到最后一个 ] 或 } 结束的内容
        # 处理 JSON 数组
        array_pattern = r'\[[\s\S]*\]'
        array_match = re.search(array_pattern, content)
        if array_match:
            try:
                return json.loads(array_match.group())
            except json.JSONDecodeError:
                logger.debug("从数组模式提取 JSON 失败")
        
        # 处理 JSON 对象
        object_pattern = r'\{[\s\S]*\}'
        object_match = re.search(object_pattern, content)
        if object_match:
            try:
                return json.loads(object_match.group())
            except json.JSONDecodeError:
                logger.debug("从对象模式提取 JSON 失败")
        
        # 所有尝试都失败
        error_msg = f"无法从 LLM 返回内容中解析 JSON。原始内容: {content[:500]}..."
        logger.error(error_msg)
        raise ValueError(error_msg)


# 模块级单例
_llm_service: Optional[LLMService] = None


def get_llm_service() -> LLMService:
    """
    获取 LLM 服务单例实例
    
    返回:
        LLMService: LLM 服务实例
    """
    global _llm_service
    if _llm_service is None:
        _llm_service = LLMService()
    return _llm_service
