# -*- coding: utf-8 -*-
"""
查询编排智能体模块
串联全部查询步骤：结构加载 → 元数据匹配 → ES召回 → 关键词提取 → 意图识别 → SQL生成闭环 → 结果增强
"""

import json
import logging
import os
import re
import time
from typing import Optional

from services.sqlite_service import get_sqlite_service, SQLiteService
from services.elasticsearch_service import get_elasticsearch_service, ElasticsearchService
from services.llm_service import get_llm_service, LLMService
from agents.intent_recognizer import get_intent_recognizer, IntentRecognizer
from agents.sql_generator import get_sql_generator, SQLGenerator

logger = logging.getLogger(__name__)


class QueryAgent:
    """查询编排智能体：串联全部查询步骤"""
    
    def __init__(self):
        """初始化，使用懒加载所有依赖服务"""
        self._sqlite_service: Optional[SQLiteService] = None
        self._es_service: Optional[ElasticsearchService] = None
        self._llm_service: Optional[LLMService] = None
        self._intent_recognizer: Optional[IntentRecognizer] = None
        self._sql_generator: Optional[SQLGenerator] = None
        logger.info("QueryAgent 初始化完成")
    
    def _get_sqlite(self) -> SQLiteService:
        """懒加载获取 SQLite 服务"""
        if self._sqlite_service is None:
            self._sqlite_service = get_sqlite_service()
        return self._sqlite_service
    
    def _get_es(self) -> ElasticsearchService:
        """懒加载获取 ES 服务"""
        if self._es_service is None:
            self._es_service = get_elasticsearch_service()
        return self._es_service
    
    def _get_llm(self) -> LLMService:
        """懒加载获取 LLM 服务"""
        if self._llm_service is None:
            self._llm_service = get_llm_service()
        return self._llm_service
    
    def _get_intent_recognizer(self) -> IntentRecognizer:
        """懒加载获取意图识别器"""
        if self._intent_recognizer is None:
            self._intent_recognizer = get_intent_recognizer()
        return self._intent_recognizer
    
    def _get_sql_generator(self) -> SQLGenerator:
        """懒加载获取 SQL 生成器"""
        if self._sql_generator is None:
            self._sql_generator = get_sql_generator()
        return self._sql_generator
    
    def query(self, knowledge_id: str, question: str) -> dict:
        """
        主查询方法，编排全部步骤
        
        参数:
            knowledge_id: 知识库唯一标识
            question: 用户自然语言查询问题
        
        返回:
            {
                "code": 200,
                "message": "查询成功",
                "data": {
                    "sql": str,
                    "sql_type": str,
                    "execution_result": {"columns": [...], "data": [[...]], "row_count": int},
                    "satisfaction_score": float,
                    "satisfaction_reason": str,
                    "columns_with_description": [
                        {"column": str, "description": str, "dimension_type": str, "table": str}
                    ],
                    "columns_with_table_prefix": ["table.col1", "table.col2"],
                    "logical_calculations": str,
                    "tables_used": [str]
                }
            }
        """
        total_start = time.time()
        logger.info(f"========== 开始查询编排，knowledge_id={knowledge_id} ==========")
        logger.info(f"用户问题: {question[:100]}{'...' if len(question) > 100 else ''}")
        
        try:
            # === 步骤1: 加载数据库结构 ===
            step_start = time.time()
            logger.info("步骤1: 加载数据库结构")
            
            db_path = self._get_sqlite().get_db_path(knowledge_id)
            
            # 检查数据库文件是否存在
            if not os.path.exists(db_path):
                logger.warning(f"数据库文件不存在: {db_path}")
                return {
                    "code": 404,
                    "message": f"知识库 {knowledge_id} 不存在或尚未创建",
                    "data": None
                }
            
            # 获取所有表结构信息
            all_schema_info = self._get_sqlite().get_table_schema_info(db_path)
            
            if not all_schema_info:
                logger.warning("数据库中没有表")
                return {
                    "code": 404,
                    "message": f"知识库 {knowledge_id} 中没有数据表",
                    "data": None
                }
            
            logger.info(f"步骤1完成，耗时: {time.time() - step_start:.2f}s，共 {len(all_schema_info)} 个表")
            
            # === 步骤1.2: 元数据查询快速通道 ===
            step_start = time.time()
            logger.info("步骤1.2: 元数据快速匹配")
            
            metadata_hints = self._match_metadata(question, all_schema_info)
            
            logger.info(f"步骤1.2完成，耗时: {time.time() - step_start:.2f}s，"
                       f"匹配表: {len(metadata_hints.get('matched_tables', []))}，"
                       f"匹配列: {len(metadata_hints.get('matched_columns', []))}")
            
            # === 步骤1.3: ES 召回相关表（可选） ===
            step_start = time.time()
            logger.info("步骤1.3: ES 召回相关表")
            
            table_info_list = self._recall_tables_from_es(
                knowledge_id, question, all_schema_info, metadata_hints
            )
            
            logger.info(f"步骤1.3完成，耗时: {time.time() - step_start:.2f}s，候选表: {len(table_info_list)}")
            
            # === 步骤1.5: 问题拆解与逻辑分析 ===
            step_start = time.time()
            logger.info("步骤1.5: 问题拆解与关键词提取")
            
            metadata_hints = self._extract_keywords_and_search(
                db_path, question, table_info_list, metadata_hints
            )
            
            logger.info(f"步骤1.5完成，耗时: {time.time() - step_start:.2f}s")
            
            # === 步骤2: 意图识别 ===
            step_start = time.time()
            logger.info("步骤2: 意图识别")
            
            intent = self._get_intent_recognizer().recognize(
                question, table_info_list, metadata_hints
            )
            
            logger.info(f"步骤2完成，耗时: {time.time() - step_start:.2f}s，"
                       f"查询类型: {intent.get('query_type', 'unknown')}，"
                       f"相关表: {intent.get('related_tables', [])}")
            
            # === 步骤3: SQL 生成闭环 ===
            step_start = time.time()
            logger.info("步骤3: SQL 生成闭环")
            
            sql_result = self._get_sql_generator().generate_and_execute(
                knowledge_id, intent, table_info_list
            )
            
            logger.info(f"步骤3完成，耗时: {time.time() - step_start:.2f}s，"
                       f"执行成功: {sql_result.get('execution_success', False)}，"
                       f"重试次数: {sql_result.get('retry_count', 0)}")
            
            # === 步骤4: 结果增强 ===
            step_start = time.time()
            logger.info("步骤4: 结果增强")
            
            # 4a. 列映射与描述
            columns_with_description = self._map_columns_with_description(
                sql_result.get("execution_result", {}),
                sql_result.get("generated_sql", ""),
                table_info_list,
                intent
            )
            
            # 4b. 列名添加 table 前缀
            columns_with_table_prefix = self._add_table_prefix_to_columns(
                sql_result.get("execution_result", {}),
                sql_result.get("generated_sql", ""),
                intent
            )
            
            # 4c. 逻辑计算解释
            logical_calculations = self._generate_calculation_explanation(
                question,
                sql_result.get("generated_sql", ""),
                sql_result.get("sql_type", "select")
            )
            
            # 4d. 提取使用的表名
            tables_used = self._extract_tables_from_sql(
                sql_result.get("generated_sql", ""),
                intent
            )
            
            logger.info(f"步骤4完成，耗时: {time.time() - step_start:.2f}s")
            
            # === 返回最终结果 ===
            total_elapsed = time.time() - total_start
            logger.info(f"========== 查询编排完成，总耗时: {total_elapsed:.2f}s ==========")
            
            return {
                "code": 200,
                "message": "查询成功",
                "data": {
                    "sql": sql_result.get("generated_sql", ""),
                    "sql_type": sql_result.get("sql_type", "select"),
                    "execution_result": sql_result.get("execution_result", {"columns": [], "data": [], "row_count": 0}),
                    "satisfaction_score": sql_result.get("satisfaction_score", 0.0),
                    "satisfaction_reason": sql_result.get("satisfaction_reason", ""),
                    "columns_with_description": columns_with_description,
                    "columns_with_table_prefix": columns_with_table_prefix,
                    "logical_calculations": logical_calculations,
                    "tables_used": tables_used
                }
            }
            
        except Exception as e:
            total_elapsed = time.time() - total_start
            logger.exception(f"查询编排过程中发生错误，耗时: {total_elapsed:.2f}s")
            return {
                "code": 500,
                "message": f"查询失败: {str(e)}",
                "data": None
            }
    
    def _match_metadata(self, question: str, all_schema_info: list) -> dict:
        """
        元数据快速匹配：将问题与所有表名、列名、列描述做字符串包含匹配
        
        参数:
            question: 用户问题
            all_schema_info: 所有表结构信息
        
        返回:
            {"matched_tables": [...], "matched_columns": [...]}
        """
        question_lower = question.lower()
        matched_tables = []
        matched_columns = []
        
        for table_info in all_schema_info:
            table_name = table_info.get("table_name", "")
            description = table_info.get("description", "")
            
            # 匹配表名
            if table_name.lower() in question_lower or question_lower in table_name.lower():
                matched_tables.append(table_name)
            # 匹配表描述
            elif description and (description.lower() in question_lower or question_lower in description.lower()):
                matched_tables.append(table_name)
            
            # 匹配列名
            for col in table_info.get("columns", []):
                col_name = col.get("name", "")
                if col_name.lower() in question_lower:
                    matched_columns.append(col_name)
                    if table_name not in matched_tables:
                        matched_tables.append(table_name)
        
        return {
            "matched_tables": list(set(matched_tables)),
            "matched_columns": list(set(matched_columns))
        }
    
    def _recall_tables_from_es(self, knowledge_id: str, question: str,
                               all_schema_info: list, metadata_hints: dict) -> list:
        """
        从 ES 召回相关表，并与元数据匹配结果合并
        
        参数:
            knowledge_id: 知识库 ID
            question: 用户问题
            all_schema_info: 所有表结构信息
            metadata_hints: 元数据匹配结果
        
        返回:
            合并后的 table_info_list，格式与 intent_recognizer 期望的一致
        """
        # 构建表名到 schema 的映射
        table_schema_map = {
            info["table_name"]: info for info in all_schema_info
        }
        
        # 收集候选表名
        candidate_tables = set(metadata_hints.get("matched_tables", []))
        
        # 尝试 ES 召回
        try:
            es_results = self._get_es().search_text(knowledge_id, question, top_k=5)
            for es_result in es_results:
                table_name = es_result.get("table_name", "")
                if table_name and table_name in table_schema_map:
                    candidate_tables.add(table_name)
            logger.info(f"ES 召回成功，返回 {len(es_results)} 个结果")
        except Exception as e:
            logger.warning(f"ES 召回失败，将使用全部表: {str(e)}")
            # ES 不可用时，如果没有元数据匹配，则使用全部表
            if not candidate_tables:
                candidate_tables = set(table_schema_map.keys())
        
        # 如果仍然没有候选表，使用全部表
        if not candidate_tables:
            candidate_tables = set(table_schema_map.keys())
        
        # 构建 table_info_list
        # 注意：get_table_schema_info 返回的列只有 name 和 type，没有 description 和 dimension_type
        # 需要补充这些字段（标记为"未知"）
        table_info_list = []
        for table_name in candidate_tables:
            if table_name not in table_schema_map:
                continue
            
            schema = table_schema_map[table_name]
            # 转换列信息格式，补充缺失字段
            columns = []
            for col in schema.get("columns", []):
                columns.append({
                    "name": col.get("name", ""),
                    "type": col.get("type", "TEXT"),
                    "description": col.get("description", ""),  # 可能为空
                    "dimension_type": col.get("dimension_type", "other")  # 默认 other
                })
            
            table_info_list.append({
                "table_name": schema.get("table_name", ""),
                "description": schema.get("description", ""),
                "columns": columns
            })
        
        return table_info_list
    
    def _extract_keywords_and_search(self, db_path: str, question: str,
                                     table_info_list: list, metadata_hints: dict) -> dict:
        """
        问题拆解：提取关键词并在数据库中做 LIKE 匹配
        
        参数:
            db_path: 数据库路径
            question: 用户问题
            table_info_list: 候选表信息列表
            metadata_hints: 已有的元数据提示
        
        返回:
            更新后的 metadata_hints
        """
        # 调用 LLM 提取关键词
        try:
            messages = [
                {
                    "role": "system",
                    "content": "从以下问题中提取关键实体名称和指标名称，返回JSON: {\"keywords\": [\"词1\", \"词2\"]}"
                },
                {
                    "role": "user",
                    "content": f"问题: {question}"
                }
            ]
            
            result = self._get_llm().chat_completion_json(
                messages=messages,
                temperature=0.1,
                max_retries=1
            )
            
            keywords = result.get("keywords", [])
            logger.info(f"LLM 提取关键词: {keywords}")
            
        except Exception as e:
            logger.warning(f"关键词提取失败: {str(e)}")
            keywords = []
        
        # 用关键词在候选表中做 LIKE 匹配
        like_matches = []
        for keyword in keywords:
            if not keyword or len(keyword) < 2:  # 跳过太短的关键词
                continue
            
            for table_info in table_info_list:
                table_name = table_info.get("table_name", "")
                if not table_name:
                    continue
                
                try:
                    match_results = self._get_sqlite().search_values_like(
                        db_path, table_name, keyword
                    )
                    
                    for match in match_results:
                        col_name = match.get("column_name", "")
                        values = match.get("matched_values", [])
                        if values:
                            like_matches.append({
                                "table": table_name,
                                "column": col_name,
                                "values": values[:5]  # 限制数量
                            })
                            
                except Exception as e:
                    logger.warning(f"LIKE 搜索失败 [{table_name}]: {str(e)}")
                    continue
        
        # 更新 metadata_hints
        metadata_hints["like_matches"] = like_matches
        
        return metadata_hints
    
    def _map_columns_with_description(self, execution_result: dict, sql: str,
                                      table_info_list: list, intent: dict) -> list:
        """
        将结果列与表结构中的描述进行映射
        
        参数:
            execution_result: SQL 执行结果
            sql: 生成的 SQL
            table_info_list: 表信息列表
            intent: 意图识别结果
        
        返回:
            [{"column": str, "description": str, "dimension_type": str, "table": str}]
        """
        result_columns = execution_result.get("columns", [])
        if not result_columns:
            return []
        
        # 构建列名到描述的映射
        column_info_map = {}  # col_name -> {"description", "dimension_type", "table"}
        for table_info in table_info_list:
            table_name = table_info.get("table_name", "")
            for col in table_info.get("columns", []):
                col_name = col.get("name", "")
                if col_name:
                    # 优先使用更完整的信息
                    if col_name not in column_info_map or not column_info_map[col_name].get("description"):
                        column_info_map[col_name] = {
                            "description": col.get("description", ""),
                            "dimension_type": col.get("dimension_type", "other"),
                            "table": table_name
                        }
        
        # 映射结果列
        columns_with_desc = []
        for col_name in result_columns:
            # 处理聚合别名，如 SUM(销售额) -> 销售额
            original_col_name = col_name
            # 尝试提取括号内的列名
            match = re.search(r'\(([^)]+)\)', col_name)
            if match:
                original_col_name = match.group(1).strip('"').strip("'")
            
            # 查找匹配的列信息
            info = column_info_map.get(original_col_name, {})
            if not info:
                # 尝试去掉引号后匹配
                clean_name = original_col_name.strip('"').strip("'")
                info = column_info_map.get(clean_name, {})
            
            columns_with_desc.append({
                "column": col_name,
                "description": info.get("description", ""),
                "dimension_type": info.get("dimension_type", "other"),
                "table": info.get("table", "")
            })
        
        return columns_with_desc
    
    def _add_table_prefix_to_columns(self, execution_result: dict, sql: str,
                                     intent: dict) -> list:
        """
        为结果列添加表名前缀
        
        参数:
            execution_result: SQL 执行结果
            sql: 生成的 SQL
            intent: 意图识别结果
        
        返回:
            ["table.col1", "table.col2", ...]
        """
        result_columns = execution_result.get("columns", [])
        if not result_columns:
            return []
        
        # 从意图中获取相关表
        related_tables = intent.get("related_tables", [])
        default_table = related_tables[0] if related_tables else ""
        
        # 从 SQL 中提取表别名映射（简化实现）
        # 格式: FROM "表名" AS t1 或 FROM "表名" t1
        table_alias_map = {}
        
        # 尝试从 related_columns 获取列所属的表
        related_columns = intent.get("related_columns", [])
        column_table_map = {}
        for rc in related_columns:
            table = rc.get("table", "")
            col = rc.get("column", "")
            if table and col:
                column_table_map[col] = table
        
        # 生成带前缀的列名
        columns_with_prefix = []
        for col_name in result_columns:
            # 尝试从 column_table_map 查找
            original_col_name = col_name
            # 处理聚合函数中的列名
            match = re.search(r'\(([^)]+)\)', col_name)
            if match:
                original_col_name = match.group(1).strip('"').strip("'")
            
            table_name = column_table_map.get(original_col_name, default_table)
            
            if table_name:
                columns_with_prefix.append(f"{table_name}.{col_name}")
            else:
                columns_with_prefix.append(col_name)
        
        return columns_with_prefix
    
    def _generate_calculation_explanation(self, question: str, sql: str, sql_type: str) -> Optional[str]:
        """
        如果 SQL 包含复杂计算，生成自然语言解释
        
        参数:
            question: 用户问题
            sql: 生成的 SQL
            sql_type: SQL 类型
        
        返回:
            计算逻辑的自然语言解释，简单查询返回 None
        """
        # 简单查询不需要解释
        if sql_type == "select" and "GROUP BY" not in sql.upper():
            return None
        
        # 检查是否有聚合函数
        aggregation_keywords = ["SUM(", "AVG(", "COUNT(", "MAX(", "MIN(", "GROUP BY"]
        has_aggregation = any(kw in sql.upper() for kw in aggregation_keywords)
        
        if not has_aggregation:
            return None
        
        # 调用 LLM 生成解释
        try:
            messages = [
                {
                    "role": "system",
                    "content": "你是一个数据分析专家。请用简洁的中文解释以下SQL查询的计算逻辑，重点说明聚合操作和分组维度。"
                },
                {
                    "role": "user",
                    "content": f"用户问题: {question}\n\nSQL: {sql}\n\n请解释这个查询的计算逻辑。"
                }
            ]
            
            explanation = self._get_llm().chat_completion(
                messages=messages,
                temperature=0.1,
                max_retries=1
            )
            
            return explanation.strip()
            
        except Exception as e:
            logger.warning(f"生成计算解释失败: {str(e)}")
            return None
    
    def _extract_tables_from_sql(self, sql: str, intent: dict) -> list:
        """
        从 SQL 中提取实际使用的表名
        
        参数:
            sql: SQL 语句
            intent: 意图识别结果
        
        返回:
            使用的表名列表
        """
        if not sql:
            return intent.get("related_tables", [])
        
        tables = set()
        
        # 从 intent 获取相关表作为候选
        related_tables = set(intent.get("related_tables", []))
        
        # 简单的正则匹配：FROM "表名" 或 JOIN "表名"
        # 匹配双引号包裹的表名
        pattern = r'(?:FROM|JOIN)\s+"([^"]+)"'
        matches = re.findall(pattern, sql, re.IGNORECASE)
        tables.update(matches)
        
        # 匹配不带引号的表名（如果有的话）
        pattern = r'(?:FROM|JOIN)\s+(\w+)'
        matches = re.findall(pattern, sql, re.IGNORECASE)
        # 过滤掉可能是关键字的词
        keywords = {'SELECT', 'WHERE', 'AND', 'OR', 'ON', 'AS', 'IN', 'NOT', 'NULL'}
        for match in matches:
            if match.upper() not in keywords:
                tables.add(match)
        
        # 如果没有提取到表名，使用 intent 中的相关表
        if not tables:
            return list(related_tables)
        
        return list(tables)


# 模块级单例
_query_agent: Optional[QueryAgent] = None


def get_query_agent() -> QueryAgent:
    """
    获取 QueryAgent 单例实例
    
    返回:
        QueryAgent: 查询编排智能体实例
    """
    global _query_agent
    if _query_agent is None:
        _query_agent = QueryAgent()
    return _query_agent
