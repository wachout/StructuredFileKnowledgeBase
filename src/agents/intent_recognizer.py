# -*- coding: utf-8 -*-
"""
意图识别智能体模块
分析用户自然语言问题，抽取查询意图
"""

import logging
import time
from typing import Optional

from services.llm_service import get_llm_service

logger = logging.getLogger(__name__)


class IntentRecognizer:
    """意图识别智能体：分析用户自然语言问题，抽取查询意图"""
    
    # 系统提示词
    SYSTEM_PROMPT = """你是一个专业的数据分析意图识别专家。你的任务是分析用户的自然语言查询问题，
结合提供的数据库表结构信息，精确识别用户的查询意图。

你需要输出一个严格的 JSON 对象，包含以下字段:
- original_question: 用户的原始问题
- interpreted_question: 你对问题的理解和重述
- entities: 问题中涉及的主体实体列表（如人名、公司名、产品名等）
- attributes: 需要查询的属性列名列表
- metrics: 需要查询的指标列名列表（数值型度量）
- time_dimensions: 涉及的时间维度条件列表
- spatial_dimensions: 涉及的空间维度条件列表
- filters: 过滤条件数组，每个元素 {"column": "列名", "op": "操作符(=/>/</>=/<=/ LIKE/IN/BETWEEN)", "value": "值"}
- aggregations: 聚合操作数组，每个元素 {"function": "SUM/AVG/COUNT/MAX/MIN/GROUP BY", "column": "列名"}
- sort: 排序信息 {"column": "列名", "order": "asc或desc"}，如无排序需求则为 null
- related_tables: 与问题相关的表名列表（从提供的表中选择）
- related_columns: 相关列信息 [{"table": "表名", "column": "列名"}]
- query_type: 查询类型，取值: "simple"(简单查询)、"aggregation"(聚合查询)、"join"(多表关联)、"comparison"(对比查询)

重要规则:
1. related_tables 和 related_columns 必须从提供的表结构中选取，不能凭空编造
2. filters 中的 column 必须是实际存在的列名
3. 如果问题涉及多个表的数据，query_type 应为 "join"
4. 如果问题涉及求和、平均、计数等，query_type 应为 "aggregation"
5. 请仔细分析列的 dimension_type 来判断哪些是实体、属性、指标等"""

    def __init__(self):
        """初始化意图识别智能体"""
        self.llm_service = None  # 懒加载
        logger.info("IntentRecognizer 初始化完成")
    
    def _get_llm(self):
        """懒加载获取 LLM 服务实例"""
        if self.llm_service is None:
            self.llm_service = get_llm_service()
        return self.llm_service
    
    def recognize(self, question: str, table_info_list: list, 
                  metadata_hints: dict = None) -> dict:
        """
        分析用户自然语言问题，抽取查询意图
        
        参数:
            question: 用户自然语言问题
            table_info_list: 可用的表信息列表，格式:
                [{
                    "table_name": str,
                    "description": str,
                    "columns": [{"name": str, "type": str, "description": str, "dimension_type": str}]
                }]
            metadata_hints: 预筛选提示信息（可选），格式:
                {
                    "matched_tables": [str],    # 元数据匹配到的表名
                    "matched_columns": [str],   # 元数据匹配到的列名
                    "like_matches": [{"table": str, "column": str, "values": [str]}]  # LIKE匹配结果
                }
        
        返回:
            {
                "original_question": str,          # 原始问题
                "interpreted_question": str,       # LLM 重述的理解
                "entities": [str],                 # 识别的主实体
                "attributes": [str],               # 需要的属性列
                "metrics": [str],                  # 需要的指标列
                "time_dimensions": [str],          # 时间维度条件
                "spatial_dimensions": [str],       # 空间维度条件
                "filters": [                       # 过滤条件
                    {"column": str, "op": str, "value": str}
                ],
                "aggregations": [                  # 聚合操作
                    {"function": str, "column": str}
                ],
                "sort": {"column": str, "order": "asc|desc"},  # 排序（可为None）
                "related_tables": [str],           # 判定相关的表名
                "related_columns": [               # 判定相关的列
                    {"table": str, "column": str}
                ],
                "query_type": "simple|aggregation|join|comparison"
            }
        """
        start_time = time.time()
        logger.info(f"开始意图识别，问题: {question[:100]}{'...' if len(question) > 100 else ''}")
        
        # 获取所有可用表名，用于结果校验
        available_tables = set()
        table_columns_map = {}  # 表名 -> 列名集合
        for table_info in table_info_list:
            table_name = table_info.get("table_name", "")
            if table_name:
                available_tables.add(table_name)
                columns = table_info.get("columns", [])
                table_columns_map[table_name] = set(
                    col.get("name", "") for col in columns if col.get("name")
                )
        
        try:
            # 1. 构建用户提示词
            user_prompt = self._build_user_prompt(question, table_info_list, metadata_hints)
            
            # 2. 构建消息列表
            messages = [
                {"role": "system", "content": self.SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt}
            ]
            
            logger.debug(f"构建的 prompt 长度: {len(user_prompt)} 字符")
            
            # 3. 调用 LLM
            result = self._get_llm().chat_completion_json(
                messages=messages,
                temperature=0.1,
                max_retries=2
            )
            
            # 4. 校验和规范化返回结果
            result = self._validate_and_normalize_result(
                result, question, available_tables, table_columns_map
            )
            
            elapsed_time = time.time() - start_time
            logger.info(f"意图识别完成，耗时: {elapsed_time:.2f}s, "
                       f"识别到 {len(result.get('related_tables', []))} 个相关表, "
                       f"查询类型: {result.get('query_type', 'unknown')}")
            
            return result
            
        except Exception as e:
            elapsed_time = time.time() - start_time
            logger.error(f"意图识别失败，耗时: {elapsed_time:.2f}s, 错误: {str(e)}")
            # 返回带默认值的基础意图
            return self._get_default_result(question)
    
    def _build_user_prompt(self, question: str, table_info_list: list, 
                           metadata_hints: dict = None) -> str:
        """
        构建用户提示词
        
        参数:
            question: 用户问题
            table_info_list: 表信息列表
            metadata_hints: 预筛选提示信息
        
        返回:
            str: 格式化的用户提示词
        """
        # 格式化表结构信息
        tables_text = self._format_table_info(table_info_list)
        
        # 构建提示词
        prompt_parts = []
        
        prompt_parts.append("## 可用的数据库表结构\n")
        prompt_parts.append(tables_text)
        prompt_parts.append("\n")
        
        # 如果有元数据提示，添加到上下文
        if metadata_hints:
            hints_text = self._format_metadata_hints(metadata_hints)
            if hints_text:
                prompt_parts.append("## 预筛选提示信息\n")
                prompt_parts.append("以下信息来自元数据预筛选，可作为参考：\n")
                prompt_parts.append(hints_text)
                prompt_parts.append("\n")
        
        prompt_parts.append("## 用户问题\n")
        prompt_parts.append(f"{question}\n\n")
        
        prompt_parts.append("## 任务\n")
        prompt_parts.append("请分析上述用户问题，结合提供的表结构信息，识别用户的查询意图。\n")
        prompt_parts.append("请直接返回 JSON 对象，不要输出任何其他内容。")
        
        return "".join(prompt_parts)
    
    def _format_table_info(self, table_info_list: list) -> str:
        """
        将表信息列表格式化为清晰可读的文本
        
        参数:
            table_info_list: 表信息列表
        
        返回:
            str: 格式化的表结构文本
        """
        if not table_info_list:
            return "（无可用表）\n"
        
        lines = []
        for idx, table_info in enumerate(table_info_list, 1):
            table_name = table_info.get("table_name", f"表{idx}")
            description = table_info.get("description", "无描述")
            columns = table_info.get("columns", [])
            
            lines.append(f"### 表 {idx}: {table_name}")
            lines.append(f"**描述**: {description}")
            lines.append("**列信息**:")
            
            if columns:
                for col in columns:
                    col_name = col.get("name", "")
                    col_type = col.get("type", "")
                    col_desc = col.get("description", "")
                    dimension_type = col.get("dimension_type", "")
                    
                    # 格式: - 列名(类型, 维度类型): 描述
                    col_line = f"  - {col_name}"
                    type_parts = []
                    if col_type:
                        type_parts.append(col_type)
                    if dimension_type:
                        type_parts.append(dimension_type)
                    if type_parts:
                        col_line += f" ({', '.join(type_parts)})"
                    if col_desc:
                        col_line += f": {col_desc}"
                    lines.append(col_line)
            else:
                lines.append("  （无列信息）")
            
            lines.append("")  # 空行分隔
        
        return "\n".join(lines)
    
    def _format_metadata_hints(self, metadata_hints: dict) -> str:
        """
        格式化元数据提示信息
        
        参数:
            metadata_hints: 预筛选提示信息
        
        返回:
            str: 格式化的提示文本
        """
        if not metadata_hints:
            return ""
        
        lines = []
        
        # 匹配的表名
        matched_tables = metadata_hints.get("matched_tables", [])
        if matched_tables:
            lines.append(f"- 可能相关的表: {', '.join(matched_tables)}")
        
        # 匹配的列名
        matched_columns = metadata_hints.get("matched_columns", [])
        if matched_columns:
            lines.append(f"- 可能相关的列: {', '.join(matched_columns)}")
        
        # LIKE 匹配结果
        like_matches = metadata_hints.get("like_matches", [])
        if like_matches:
            lines.append("- 数据值匹配结果:")
            for match in like_matches:
                table = match.get("table", "")
                column = match.get("column", "")
                values = match.get("values", [])
                if table and column and values:
                    values_str = ", ".join(str(v) for v in values[:5])  # 最多显示5个值
                    if len(values) > 5:
                        values_str += f" ... (共{len(values)}个)"
                    lines.append(f"  - {table}.{column}: {values_str}")
        
        return "\n".join(lines) if lines else ""
    
    def _validate_and_normalize_result(self, result: dict, question: str,
                                        available_tables: set,
                                        table_columns_map: dict) -> dict:
        """
        校验并规范化 LLM 返回的结果
        
        参数:
            result: LLM 返回的解析后的 JSON
            question: 原始问题
            available_tables: 可用的表名集合
            table_columns_map: 表名到列名集合的映射
        
        返回:
            dict: 规范化后的结果
        """
        if not isinstance(result, dict):
            logger.warning(f"LLM 返回结果不是字典类型: {type(result)}")
            return self._get_default_result(question)
        
        # 确保原始问题字段
        result["original_question"] = question
        
        # 确保所有必要字段存在，设置默认值
        default_fields = {
            "interpreted_question": question,
            "entities": [],
            "attributes": [],
            "metrics": [],
            "time_dimensions": [],
            "spatial_dimensions": [],
            "filters": [],
            "aggregations": [],
            "sort": None,
            "related_tables": [],
            "related_columns": [],
            "query_type": "simple"
        }
        
        for field, default_value in default_fields.items():
            if field not in result:
                result[field] = default_value
            elif result[field] is None and default_value is not None:
                # 对于列表字段，None 转为空列表
                if isinstance(default_value, list):
                    result[field] = []
        
        # 确保列表字段是列表类型
        list_fields = ["entities", "attributes", "metrics", "time_dimensions",
                       "spatial_dimensions", "filters", "aggregations",
                       "related_tables", "related_columns"]
        for field in list_fields:
            if not isinstance(result.get(field), list):
                result[field] = []
        
        # 校验 related_tables 中的表名确实存在
        valid_tables = []
        for table_name in result.get("related_tables", []):
            if table_name in available_tables:
                valid_tables.append(table_name)
            else:
                logger.warning(f"related_tables 中的表名 '{table_name}' 不存在，已过滤")
        result["related_tables"] = valid_tables
        
        # 校验 related_columns 中的表名和列名确实存在
        valid_columns = []
        for col_info in result.get("related_columns", []):
            if not isinstance(col_info, dict):
                continue
            table_name = col_info.get("table", "")
            column_name = col_info.get("column", "")
            if table_name in available_tables:
                # 如果有列信息，验证列名
                if table_name in table_columns_map:
                    if column_name in table_columns_map[table_name]:
                        valid_columns.append(col_info)
                    else:
                        logger.warning(f"列 '{table_name}.{column_name}' 不存在，已过滤")
                else:
                    # 没有列信息，保留
                    valid_columns.append(col_info)
            else:
                logger.warning(f"related_columns 中的表名 '{table_name}' 不存在，已过滤")
        result["related_columns"] = valid_columns
        
        # 校验 query_type
        valid_query_types = {"simple", "aggregation", "join", "comparison"}
        if result.get("query_type") not in valid_query_types:
            logger.warning(f"query_type '{result.get('query_type')}' 无效，使用 'simple'")
            result["query_type"] = "simple"
        
        # 校验 sort 字段格式
        sort_info = result.get("sort")
        if sort_info is not None:
            if not isinstance(sort_info, dict):
                result["sort"] = None
            elif "column" not in sort_info or "order" not in sort_info:
                result["sort"] = None
            elif sort_info.get("order") not in ("asc", "desc"):
                sort_info["order"] = "asc"  # 默认升序
        
        # 校验 filters 格式
        valid_filters = []
        for filter_item in result.get("filters", []):
            if isinstance(filter_item, dict) and "column" in filter_item:
                # 确保有 op 和 value 字段
                if "op" not in filter_item:
                    filter_item["op"] = "="
                if "value" not in filter_item:
                    filter_item["value"] = ""
                valid_filters.append(filter_item)
        result["filters"] = valid_filters
        
        # 校验 aggregations 格式
        valid_aggregations = []
        for agg_item in result.get("aggregations", []):
            if isinstance(agg_item, dict) and "function" in agg_item and "column" in agg_item:
                valid_aggregations.append(agg_item)
        result["aggregations"] = valid_aggregations
        
        return result
    
    def _get_default_result(self, question: str) -> dict:
        """
        获取默认的结果结构（用于异常情况）
        
        参数:
            question: 原始问题
        
        返回:
            dict: 带默认值的结果字典
        """
        return {
            "original_question": question,
            "interpreted_question": question,
            "entities": [],
            "attributes": [],
            "metrics": [],
            "time_dimensions": [],
            "spatial_dimensions": [],
            "filters": [],
            "aggregations": [],
            "sort": None,
            "related_tables": [],
            "related_columns": [],
            "query_type": "simple"
        }


# 模块级单例
_intent_recognizer: Optional[IntentRecognizer] = None


def get_intent_recognizer() -> IntentRecognizer:
    """
    获取 IntentRecognizer 单例实例
    
    返回:
        IntentRecognizer: 意图识别器实例
    """
    global _intent_recognizer
    if _intent_recognizer is None:
        _intent_recognizer = IntentRecognizer()
    return _intent_recognizer
