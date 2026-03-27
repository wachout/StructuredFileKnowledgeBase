# -*- coding: utf-8 -*-
"""
SQL 生成闭环智能体模块
根据意图生成 SQL、执行、验证、必要时重试
"""

import logging
import json
import time
import re
from typing import Optional

from services.llm_service import get_llm_service, LLMService
from services.sqlite_service import get_sqlite_service, SQLiteService

logger = logging.getLogger(__name__)


class SQLGenerator:
    """SQL 生成闭环智能体：根据意图生成SQL、执行、验证、必要时重试"""
    
    def __init__(self):
        """初始化 SQL 生成器"""
        self.llm_service: Optional[LLMService] = None
        self.sqlite_service: Optional[SQLiteService] = None
        logger.info("SQLGenerator 初始化完成")
    
    def _get_llm(self) -> LLMService:
        """懒加载获取 LLM 服务实例"""
        if self.llm_service is None:
            self.llm_service = get_llm_service()
        return self.llm_service
    
    def _get_sqlite(self) -> SQLiteService:
        """懒加载获取 SQLite 服务实例"""
        if self.sqlite_service is None:
            self.sqlite_service = get_sqlite_service()
        return self.sqlite_service
    
    def _build_ddl(self, table_info_list: list) -> str:
        """
        将 table_info_list 转为 DDL 风格的表结构描述
        
        输入格式:
            [
                {
                    "table_name": "销售数据",
                    "description": "2024年各区域销售明细",
                    "columns": [
                        {"column_name": "产品名称", "description": "产品的名称标识", "dimension_type": "entity", "type": "TEXT"},
                        {"column_name": "销售金额", "description": "单笔交易销售额", "dimension_type": "metric", "type": "REAL"},
                        ...
                    ]
                }
            ]
        
        输出格式:
            -- 表: 销售数据 (描述: 2024年各区域销售明细)
            CREATE TABLE "销售数据" (
                "产品名称" TEXT,  -- 产品的名称标识 [entity]
                "销售金额" REAL,  -- 单笔交易销售额 [metric]
                "销售日期" TEXT   -- 交易日期 [time_dimension]
            );
        
        参数:
            table_info_list: 表信息列表
        
        返回:
            str: DDL 格式的表结构描述
        """
        if not table_info_list:
            return "-- 无可用表结构"
        
        ddl_parts = []
        
        for table_info in table_info_list:
            table_name = table_info.get("table_name", "未知表")
            description = table_info.get("description", "")
            columns = table_info.get("columns", [])
            
            # 表注释
            table_comment = f"-- 表: {table_name}"
            if description:
                table_comment += f" (描述: {description})"
            ddl_parts.append(table_comment)
            
            # CREATE TABLE 语句
            column_defs = []
            for i, col in enumerate(columns):
                col_name = col.get("column_name", col.get("name", ""))
                col_type = col.get("type", "TEXT")
                col_desc = col.get("description", "")
                dim_type = col.get("dimension_type", "other")
                
                # 构建列定义
                col_def = f'    "{col_name}" {col_type}'
                
                # 添加列注释
                comment_parts = []
                if col_desc:
                    comment_parts.append(col_desc)
                comment_parts.append(f"[{dim_type}]")
                
                col_def += f"  -- {' '.join(comment_parts)}"
                column_defs.append(col_def)
            
            # 组装 CREATE TABLE 语句
            columns_sql = ",\n".join(column_defs)
            create_sql = f'CREATE TABLE "{table_name}" (\n{columns_sql}\n);'
            ddl_parts.append(create_sql)
            ddl_parts.append("")  # 空行分隔
        
        return "\n".join(ddl_parts).strip()
    
    def generate_and_execute(self, knowledge_id: str, intent: dict,
                              table_info_list: list,
                              max_retries: int = 3) -> dict:
        """
        SQL 生成闭环流程
        
        参数:
            knowledge_id: 知识库 ID
            intent: 意图识别结果（来自 IntentRecognizer），包含:
                - original_question: 用户原始问题
                - interpreted_question: LLM 重述的理解
                - entities: 识别的主实体列表
                - attributes: 需要的属性列列表
                - metrics: 需要的指标列列表
                - time_dimensions: 时间维度条件列表
                - spatial_dimensions: 空间维度条件列表
                - filters: 过滤条件 [{"column": str, "op": str, "value": str}]
                - aggregations: 聚合操作 [{"function": str, "column": str}]
                - sort: 排序信息 {"column": str, "order": "asc|desc"} 或 None
                - related_tables: 判定相关的表名列表
                - related_columns: 判定相关的列 [{"table": str, "column": str}]
                - query_type: 查询类型 (simple|aggregation|join|comparison)
            table_info_list: 表信息列表（含列描述和维度类型）
            max_retries: 最大重试次数
        
        返回:
            {
                "generated_sql": str,           # 最终生成的 SQL
                "sql_type": "select|aggregation|join",  # SQL 类型
                "execution_result": {           # 执行结果
                    "columns": [str],
                    "data": [[...]],
                    "row_count": int
                },
                "execution_success": bool,      # 是否执行成功
                "retry_count": int,             # 重试次数
                "satisfaction_score": float,    # 0-1 满意度评分
                "satisfaction_reason": str      # 评分理由
            }
        """
        start_time = time.time()
        
        # 从意图中获取用户原始问题
        user_question = intent.get("original_question", "")
        if not user_question:
            user_question = "未提供具体问题"
        
        logger.info(f"开始 SQL 生成闭环流程, knowledge_id={knowledge_id}, 问题: {user_question[:50]}...")
        
        # 构建 DDL
        ddl = self._build_ddl(table_info_list)
        logger.debug(f"生成的 DDL:\n{ddl}")
        
        # 系统提示词
        system_prompt = """你是一个专业的 SQL 生成专家。根据用户的查询意图和数据库表结构，生成正确的 SQLite SQL 查询语句。

重要规则:
1. 使用 SQLite 方言
2. 所有列名必须用双引号包裹，如: "列名"
3. 所有表名必须用双引号包裹，如: "表名"
4. 不要添加 LIMIT 限制，返回所有匹配的数据用于分析
5. 仅生成 SELECT 语句，禁止任何修改数据的操作(INSERT/UPDATE/DELETE/DROP等)
6. 如果需要多表关联，请确认关联条件正确
7. 对于聚合查询，确保 GROUP BY 包含所有非聚合列
8. 日期比较请使用字符串比较或 date() 函数
9. 支持复杂的分析查询：窗口函数、子查询、CTE、多重聚合等
10. 只返回 SQL 语句本身，不要添加任何解释

请直接输出一条可执行的 SQL 语句。"""
        
        # 构建用户提示词
        user_prompt = self._build_user_prompt(ddl, intent, user_question)
        
        # 初始化消息列表
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        # 获取数据库路径
        db_path = self._get_sqlite().get_db_path(knowledge_id)
        
        # 闭环流程：生成 -> 执行 -> 失败则重试
        retry_count = 0
        generated_sql = ""
        execution_result = None
        execution_success = False
        last_error = None
        
        while retry_count <= max_retries:
            try:
                # 调用 LLM 生成 SQL
                gen_start = time.time()
                llm_response = self._get_llm().chat_completion(
                    messages=messages,
                    temperature=0.1,
                    max_retries=2
                )
                gen_elapsed = time.time() - gen_start
                
                # 提取纯 SQL
                generated_sql = self._extract_sql(llm_response)
                logger.info(f"第 {retry_count + 1} 次生成 SQL (耗时 {gen_elapsed:.2f}s): {generated_sql[:100]}...")
                
                # 执行 SQL
                exec_start = time.time()
                execution_result = self._get_sqlite().execute_sql(db_path, generated_sql)
                exec_elapsed = time.time() - exec_start
                
                logger.info(f"SQL 执行成功 (耗时 {exec_elapsed:.2f}s), 返回 {execution_result['row_count']} 行")
                execution_success = True
                break
                
            except Exception as e:
                last_error = str(e)
                retry_count += 1
                logger.warning(f"第 {retry_count} 次执行失败: {last_error}")
                
                if retry_count > max_retries:
                    logger.error(f"重试次数已达上限 ({max_retries}), 放弃重试")
                    break
                
                # 将错误信息追加到对话中，让 LLM 修正
                messages.append({"role": "assistant", "content": generated_sql})
                messages.append({
                    "role": "user", 
                    "content": f"执行上述SQL时出现错误: {last_error}\n\n请修正SQL语句，确保语法正确且符合 SQLite 规范。只返回修正后的 SQL 语句。"
                })
        
        # 判断 SQL 类型
        sql_type = self._classify_sql_type(generated_sql) if generated_sql else "select"
        
        # 构建返回结果
        result = {
            "generated_sql": generated_sql,
            "sql_type": sql_type,
            "execution_result": execution_result or {"columns": [], "data": [], "row_count": 0},
            "execution_success": execution_success,
            "retry_count": retry_count,
            "satisfaction_score": 0.0,
            "satisfaction_reason": ""
        }
        
        # 如果执行成功，评估满意度
        if execution_success and execution_result:
            try:
                satisfaction = self._evaluate_satisfaction(user_question, generated_sql, execution_result)
                result["satisfaction_score"] = satisfaction.get("score", 0.0)
                result["satisfaction_reason"] = satisfaction.get("reason", "")
                logger.info(f"满意度评估完成: score={result['satisfaction_score']}, reason={result['satisfaction_reason'][:50]}...")
            except Exception as e:
                logger.warning(f"满意度评估失败: {e}")
                result["satisfaction_score"] = 0.5
                result["satisfaction_reason"] = "满意度评估失败，使用默认值"
        else:
            result["satisfaction_reason"] = f"SQL 执行失败: {last_error}" if last_error else "未知错误"
        
        total_elapsed = time.time() - start_time
        logger.info(f"SQL 生成闭环流程完成, 总耗时: {total_elapsed:.2f}s, 成功: {execution_success}, 重试: {retry_count} 次")
        
        return result
    
    def _build_user_prompt(self, ddl: str, intent: dict, question: str) -> str:
        """
        构建用户提示词
        
        参数:
            ddl: DDL 格式的表结构描述
            intent: 意图识别结果（来自 IntentRecognizer）
            question: 用户原始问题
        
        返回:
            str: 格式化的用户提示词
        """
        # 格式化意图信息
        intent_info_parts = []
        
        # 查询类型
        query_type = intent.get("query_type", "")
        if query_type:
            intent_info_parts.append(f"- 查询类型: {query_type}")
        
        # LLM 对问题的理解
        interpreted_question = intent.get("interpreted_question", "")
        if interpreted_question and interpreted_question != question:
            intent_info_parts.append(f"- 问题理解: {interpreted_question}")
        
        # 识别的主实体
        entities = intent.get("entities", [])
        if entities:
            intent_info_parts.append(f"- 涉及实体: {', '.join(entities)}")
        
        # 需要查询的属性列
        attributes = intent.get("attributes", [])
        if attributes:
            intent_info_parts.append(f"- 查询属性: {', '.join(attributes)}")
        
        # 需要查询的指标列
        metrics = intent.get("metrics", [])
        if metrics:
            intent_info_parts.append(f"- 目标指标: {', '.join(metrics)}")
        
        # 时间维度条件
        time_dimensions = intent.get("time_dimensions", [])
        if time_dimensions:
            intent_info_parts.append(f"- 时间维度: {', '.join(time_dimensions)}")
        
        # 空间维度条件
        spatial_dimensions = intent.get("spatial_dimensions", [])
        if spatial_dimensions:
            intent_info_parts.append(f"- 空间维度: {', '.join(spatial_dimensions)}")
        
        # 过滤条件: [{"column": str, "op": str, "value": str}]
        filters = intent.get("filters", [])
        if filters:
            filters_str = "; ".join([
                f"{f.get('column', '')} {f.get('op', '=')} {f.get('value', '')}"
                for f in filters
            ])
            intent_info_parts.append(f"- 过滤条件: {filters_str}")
        
        # 聚合操作: [{"function": str, "column": str}]
        aggregations = intent.get("aggregations", [])
        if aggregations:
            agg_str = "; ".join([
                f"{a.get('function', '')}({a.get('column', '')})"
                for a in aggregations
            ])
            intent_info_parts.append(f"- 聚合操作: {agg_str}")
        
        # 排序信息: {"column": str, "order": "asc|desc"}
        sort = intent.get("sort")
        if sort and isinstance(sort, dict):
            sort_column = sort.get("column", "")
            sort_order = sort.get("order", "asc").upper()
            if sort_column:
                intent_info_parts.append(f"- 排序: {sort_column} {sort_order}")
        
        # 相关表名
        related_tables = intent.get("related_tables", [])
        if related_tables:
            intent_info_parts.append(f"- 相关表: {', '.join(related_tables)}")
        
        # 相关列信息: [{"table": str, "column": str}]
        related_columns = intent.get("related_columns", [])
        if related_columns:
            cols_str = "; ".join([
                f"{c.get('table', '')}.{c.get('column', '')}"
                for c in related_columns
            ])
            intent_info_parts.append(f"- 相关列: {cols_str}")
        
        intent_info = "\n".join(intent_info_parts) if intent_info_parts else "（未提供详细意图）"
        
        prompt = f"""## 数据库表结构

{ddl}

## 用户查询意图

{intent_info}

## 用户原始问题

{question}

## 任务

请根据上述表结构和用户意图，生成一条可以直接执行的 SQLite SQL 查询语句。
注意：所有表名和列名都必须用双引号包裹。"""
        
        return prompt
    
    def _extract_sql(self, response: str) -> str:
        """
        从 LLM 返回中提取纯 SQL 语句
        
        处理多种格式:
        1. ```sql ... ``` 包裹
        2. ``` ... ``` 包裹
        3. 纯文本
        
        参数:
            response: LLM 返回的原始文本
        
        返回:
            str: 提取的纯 SQL 语句
        """
        if not response:
            return ""
        
        response = response.strip()
        
        # 尝试提取 ```sql ... ``` 中的内容
        sql_block_pattern = r'```sql\s*(.*?)\s*```'
        match = re.search(sql_block_pattern, response, re.DOTALL | re.IGNORECASE)
        if match:
            sql = match.group(1).strip()
            # 去掉末尾分号
            return sql.rstrip(';').strip()
        
        # 尝试提取 ``` ... ``` 中的内容
        code_block_pattern = r'```\s*(.*?)\s*```'
        match = re.search(code_block_pattern, response, re.DOTALL)
        if match:
            sql = match.group(1).strip()
            return sql.rstrip(';').strip()
        
        # 没有代码块包裹，直接使用原文
        sql = response.strip()
        return sql.rstrip(';').strip()
    
    def _classify_sql_type(self, sql: str) -> str:
        """
        根据 SQL 内容分类查询类型
        
        参数:
            sql: SQL 语句
        
        返回:
            str: "join" | "aggregation" | "select"
        """
        if not sql:
            return "select"
        
        sql_upper = sql.upper()
        
        # 检查是否包含 JOIN
        if " JOIN " in sql_upper:
            return "join"
        
        # 检查是否包含聚合函数或 GROUP BY
        aggregation_keywords = ["GROUP BY", "SUM(", "AVG(", "COUNT(", "MAX(", "MIN(", "HAVING"]
        for keyword in aggregation_keywords:
            if keyword in sql_upper:
                return "aggregation"
        
        return "select"
    
    def _evaluate_satisfaction(self, question: str, sql: str, 
                                execution_result: dict) -> dict:
        """
        让 LLM 评估查询结果的满意度
        
        参数:
            question: 用户原始问题
            sql: 生成的 SQL 语句
            execution_result: 执行结果 {"columns": [...], "data": [[...]], "row_count": int}
        
        返回:
            {"score": float, "reason": str}
        """
        # 构建结果摘要
        columns = execution_result.get("columns", [])
        data = execution_result.get("data", [])
        row_count = execution_result.get("row_count", 0)
        
        # 取前 5 行数据作为预览
        preview_rows = data[:5] if data else []
        
        # 格式化预览数据
        if preview_rows and columns:
            preview_lines = []
            # 表头
            preview_lines.append(" | ".join(str(c) for c in columns))
            preview_lines.append("-" * 50)
            # 数据行
            for row in preview_rows:
                row_str = " | ".join(str(v)[:20] for v in row)
                preview_lines.append(row_str)
            if row_count > 5:
                preview_lines.append(f"... (共 {row_count} 行)")
            preview_text = "\n".join(preview_lines)
        else:
            preview_text = "（无数据）"
        
        # 构建评估提示词
        system_prompt = """你是一个数据分析专家，负责评估 SQL 查询结果是否满足用户的需求。

请根据以下信息评估查询结果的满意度，返回 JSON 格式:
{
    "score": 0-1之间的数值,
    "reason": "评分理由"
}

评分标准:
- 1.0: 完全满足用户需求，结果准确且完整
- 0.8-0.9: 基本满足需求，可能有小的不足
- 0.5-0.7: 部分满足需求，可能缺少关键信息或有偏差
- 0.3-0.4: 勉强相关，但未能真正回答用户问题
- 0.0-0.2: 完全不相关或结果错误

只返回 JSON，不要输出其他内容。"""
        
        user_prompt = f"""## 用户问题

{question}

## 生成的 SQL

{sql}

## 查询结果预览

{preview_text}

## 结果统计

- 列数: {len(columns)}
- 行数: {row_count}

请评估这个查询结果是否满足用户的问题需求。"""
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        try:
            result = self._get_llm().chat_completion_json(
                messages=messages,
                temperature=0.1,
                max_retries=1
            )
            
            # 确保返回格式正确
            score = float(result.get("score", 0.5))
            score = max(0.0, min(1.0, score))  # 限制在 0-1 范围
            reason = str(result.get("reason", ""))
            
            return {"score": score, "reason": reason}
            
        except Exception as e:
            logger.warning(f"满意度评估 LLM 调用失败: {e}")
            return {"score": 0.5, "reason": f"评估失败: {str(e)}"}


# 模块级单例
_sql_generator: Optional[SQLGenerator] = None


def get_sql_generator() -> SQLGenerator:
    """
    获取 SQLGenerator 单例实例
    
    返回:
        SQLGenerator: SQL 生成器实例
    """
    global _sql_generator
    if _sql_generator is None:
        _sql_generator = SQLGenerator()
    return _sql_generator
