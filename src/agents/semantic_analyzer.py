# -*- coding: utf-8 -*-
"""
语义分析智能体模块
分析表结构的语义，抽取实体、属性、指标等维度关系
"""

import json
import logging
from typing import Any

from services.llm_service import get_llm_service

logger = logging.getLogger(__name__)


class SemanticAnalyzer:
    """语义分析智能体：分析表结构的语义，抽取实体、属性、指标等维度关系"""
    
    def __init__(self):
        """初始化语义分析智能体"""
        self._llm_service = None
    
    @property
    def llm_service(self):
        """懒加载获取 LLM 服务实例"""
        if self._llm_service is None:
            self._llm_service = get_llm_service()
        return self._llm_service
    
    def analyze_table_semantics(self, schema: dict, combined_text: str) -> dict:
        """
        对表的 schema 和组合文本做语义分析
        
        参数:
            schema: 表的 schema 字典（包含 table_name, table_description, columns）
            combined_text: 表描述+列描述的组合文本
        
        返回:
            包含主体实体、属性、指标、时间维度、空间维度、关系的结构化字典
        """
        table_name = schema.get('table_name', '')
        table_description = schema.get('table_description', '')
        columns = schema.get('columns', [])
        
        # 构建列信息文本
        columns_text = self._format_columns_for_prompt(columns)
        
        # 构建精心设计的 Prompt
        system_prompt = """你是一个专业的数据分析专家，擅长从数据表结构中抽取语义信息。
你需要分析表结构，识别出：
1. 主体实体（Subject）：这张表主要描述的对象/概念
2. 属性列：描述主体特征的非数值列
3. 指标列：数值型的度量指标
4. 时间维度：与时间相关的列
5. 空间维度：与地理位置相关的列
6. 关系：如果表中涉及多个主体，分析它们之间的关系

请严格按照 JSON 格式输出，不要添加任何额外说明。"""

        user_prompt = f"""请分析以下数据表的语义结构：

## 表名
{table_name}

## 表描述
{table_description}

## 列信息
{columns_text}

## 组合文本
{combined_text}

请返回以下 JSON 格式的分析结果：
{{
    "table_name": "{table_name}",
    "table_description": "{table_description}",
    "subjects": [
        {{
            "name": "主体名称（如：用户、订单、商品等）",
            "description": "主体的简要描述"
        }}
    ],
    "attributes": [
        {{
            "column_name": "列名",
            "belongs_to_subject": "关联的主体名称",
            "description": "该属性的描述"
        }}
    ],
    "metrics": [
        {{
            "column_name": "列名",
            "belongs_to_subject": "关联的主体名称",
            "description": "该指标的描述"
        }}
    ],
    "time_dimensions": [
        {{
            "column_name": "列名",
            "description": "时间维度描述"
        }}
    ],
    "spatial_dimensions": [
        {{
            "column_name": "列名",
            "description": "空间维度描述"
        }}
    ],
    "relationships": [
        {{
            "from_subject": "源主体",
            "to_subject": "目标主体",
            "relation_type": "关系类型（如：belongs_to, has_many, references 等）",
            "description": "关系描述"
        }}
    ]
}}

注意事项：
1. 仔细分析每一列的名称和描述，判断其语义类型
2. 一个表可能描述多个主体（如订单表同时涉及订单、用户、商品）
3. 主键/外键列通常指向某个主体
4. 日期、时间、年月日等列归类为时间维度
5. 省市区、地址、坐标等列归类为空间维度
6. 金额、数量、比率等数值列归类为指标
7. 如果某列不属于上述类型，归类为属性"""

        logger.info(f"开始语义分析表: {table_name}")
        
        try:
            # 使用 LLM 服务获取结构化结果
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
            result = self.llm_service.chat_completion_json(
                messages=messages,
                temperature=0.1,
                max_retries=3
            )
            
            # 验证并补充必要字段
            result = self._validate_and_complete_result(result, table_name, table_description)
            
            logger.info(f"表 {table_name} 语义分析完成，识别到 {len(result.get('subjects', []))} 个主体")
            return result
            
        except Exception as e:
            logger.error(f"表 {table_name} 语义分析失败: {str(e)}")
            # 返回默认结构
            return self._get_default_result(table_name, table_description)
    
    def analyze_cross_table_relations(self, all_schemas: list[dict]) -> list[dict]:
        """
        分析多张表之间的跨表关联关系
        
        参数:
            all_schemas: 知识库中所有表的 schema 列表
        
        返回:
            跨表关系列表，每个元素包含 from_table, to_table, shared_subject, relation_description
        """
        if not all_schemas or len(all_schemas) < 2:
            logger.info("表数量不足，跳过跨表关系分析")
            return []
        
        # 构建表摘要
        tables_summary = self._build_tables_summary(all_schemas)
        
        system_prompt = """你是一个专业的数据架构分析师，擅长识别数据表之间的关联关系。
你需要分析多张表的结构，找出它们之间可能的关联：
1. 共享的主体实体（如多张表都涉及"用户"这个主体）
2. 外键关联（一张表引用另一张表的主键）
3. 业务流程关联（如订单表和支付表的业务关系）

请严格按照 JSON 格式输出，不要添加任何额外说明。"""

        user_prompt = f"""请分析以下数据表之间的关联关系：

{tables_summary}

请返回 JSON 数组格式的跨表关系分析结果：
[
    {{
        "from_table": "源表名",
        "to_table": "目标表名",
        "shared_subject": "共同主体（如：用户、商品等）",
        "relation_description": "关系描述"
    }}
]

分析要点：
1. 寻找表名或列名中的共同概念
2. 识别可能的外键关系（如 user_id 可能关联用户表）
3. 分析业务场景下的表间关系
4. 如果没有明显关联，返回空数组 []"""

        logger.info(f"开始分析 {len(all_schemas)} 张表的跨表关系")
        
        try:
            # 使用 LLM 服务获取结构化结果
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
            result = self.llm_service.chat_completion_json(
                messages=messages,
                temperature=0.1,
                max_retries=3
            )
            
            # 确保返回列表类型
            if isinstance(result, dict):
                # 如果返回的是字典，尝试提取关系列表
                result = result.get('relations', result.get('relationships', []))
            
            if not isinstance(result, list):
                logger.warning("跨表关系分析结果格式异常，返回空列表")
                return []
            
            logger.info(f"跨表关系分析完成，识别到 {len(result)} 个关联关系")
            return result
            
        except Exception as e:
            logger.error(f"跨表关系分析失败: {str(e)}")
            return []
    
    def _format_columns_for_prompt(self, columns: list[dict]) -> str:
        """将列信息格式化为提示词文本"""
        if not columns:
            return "无列信息"
        
        lines = []
        for col in columns:
            col_name = col.get('column_name', col.get('name', ''))
            col_type = col.get('column_type', col.get('type', ''))
            col_desc = col.get('column_description', col.get('description', ''))
            lines.append(f"- {col_name} ({col_type}): {col_desc}")
        
        return "\n".join(lines)
    
    def _build_tables_summary(self, schemas: list[dict]) -> str:
        """构建表摘要文本"""
        summaries = []
        for idx, schema in enumerate(schemas, 1):
            table_name = schema.get('table_name', f'表{idx}')
            table_desc = schema.get('table_description', '')
            columns = schema.get('columns', [])
            
            col_names = [
                col.get('column_name', col.get('name', '')) 
                for col in columns
            ]
            
            summary = f"""### 表 {idx}: {table_name}
描述: {table_desc}
列: {', '.join(col_names)}"""
            summaries.append(summary)
        
        return "\n\n".join(summaries)
    
    def _validate_and_complete_result(self, result: dict, table_name: str, 
                                       table_description: str) -> dict:
        """验证并补充分析结果的必要字段"""
        if not isinstance(result, dict):
            return self._get_default_result(table_name, table_description)
        
        # 确保基本字段存在
        result['table_name'] = result.get('table_name', table_name)
        result['table_description'] = result.get('table_description', table_description)
        
        # 确保列表字段存在
        list_fields = ['subjects', 'attributes', 'metrics', 
                       'time_dimensions', 'spatial_dimensions', 'relationships']
        for field in list_fields:
            if field not in result or not isinstance(result[field], list):
                result[field] = []
        
        return result
    
    def _get_default_result(self, table_name: str, table_description: str) -> dict:
        """获取默认的空结果结构"""
        return {
            "table_name": table_name,
            "table_description": table_description,
            "subjects": [],
            "attributes": [],
            "metrics": [],
            "time_dimensions": [],
            "spatial_dimensions": [],
            "relationships": []
        }


# 模块级单例
_semantic_analyzer = None


def get_semantic_analyzer() -> SemanticAnalyzer:
    """获取语义分析器单例"""
    global _semantic_analyzer
    if _semantic_analyzer is None:
        _semantic_analyzer = SemanticAnalyzer()
    return _semantic_analyzer
