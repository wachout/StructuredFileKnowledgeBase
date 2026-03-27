# -*- coding: utf-8 -*-
"""
Schema 生成服务
生成表结构描述，用于向量化和知识图谱
"""

import json
import logging
import sqlite3
from typing import Optional

logger = logging.getLogger(__name__)


class SchemaService:
    """Schema 生成服务：生成表结构描述，用于向量化和知识图谱"""
    
    def generate_table_schema(self, table_name: str, table_description: str, 
                               columns_info: list[dict], db_path: str = None) -> dict:
        """
        生成表的完整 Schema
        
        Args:
            table_name: 表名
            table_description: 表描述（通常是 sheet 名或文件名）
            columns_info: 列信息列表，格式: [{"column_name": str, "description": str, "dimension_type": str}]
            db_path: 可选，数据库文件路径，用于读取实际列类型
            
        Returns:
            Schema 字典:
            {
                "table_name": "xxx",
                "table_description": "sheet名/文件名",
                "columns": [
                    {
                        "name": "col1", 
                        "description": "列描述", 
                        "type": "TEXT/INTEGER/REAL",
                        "dimension_type": "entity/attribute/metric/time_dimension/spatial_dimension/other"
                    }
                ]
            }
        """
        # 如果提供了 db_path，从 SQLite 读取实际列类型
        column_types = {}
        if db_path:
            try:
                column_types = self._get_column_types_from_db(db_path, table_name)
            except Exception as e:
                logger.warning(f"读取数据库列类型失败: {e}，将使用默认类型 TEXT")
        
        # 构建列信息
        columns = []
        for col_info in columns_info:
            col_name = col_info.get("column_name", "")
            col_description = col_info.get("description", "")
            dimension_type = col_info.get("dimension_type", "other")
            
            # 获取列类型：优先使用数据库实际类型，否则默认 TEXT
            col_type = column_types.get(col_name, "TEXT")
            
            columns.append({
                "name": col_name,
                "description": col_description,
                "type": col_type,
                "dimension_type": dimension_type
            })
        
        schema = {
            "table_name": table_name,
            "table_description": table_description,
            "columns": columns
        }
        
        logger.info(f"Schema 生成成功: 表 {table_name}，共 {len(columns)} 列")
        return schema
    
    def _get_column_types_from_db(self, db_path: str, table_name: str) -> dict:
        """
        从数据库读取表的列类型
        
        Args:
            db_path: 数据库文件路径
            table_name: 表名
            
        Returns:
            列名到类型的映射: {column_name: column_type}
        """
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(f'PRAGMA table_info("{table_name}")')
            columns = cursor.fetchall()
            
            return {col[1]: col[2] for col in columns}
    
    def schema_to_text(self, schema: dict) -> str:
        """
        将 Schema 转为可用于向量嵌入的文本描述
        
        Args:
            schema: Schema 字典
            
        Returns:
            文本描述，格式示例:
            "表名: 销售数据
            表描述: 2024年各区域产品销售明细
            列信息:
            - 产品名称(entity): 产品的名称标识
            - 销售金额(metric): 单笔交易的销售额
            - 销售日期(time_dimension): 交易发生的日期
            ..."
        """
        lines = [
            f"表名: {schema.get('table_name', '')}",
            f"表描述: {schema.get('table_description', '')}",
            "列信息:"
        ]
        
        for col in schema.get("columns", []):
            col_name = col.get("name", "")
            dimension_type = col.get("dimension_type", "other")
            description = col.get("description", "")
            
            lines.append(f"- {col_name}({dimension_type}): {description}")
        
        text = "\n".join(lines)
        logger.debug(f"Schema 转文本完成，长度: {len(text)} 字符")
        return text
    
    def generate_combined_text(self, table_description: str, columns_info: list[dict]) -> str:
        """
        组合表描述+列描述，生成用于 Milvus 和 Elasticsearch 存储的文本
        
        Args:
            table_description: 表描述
            columns_info: 列信息列表，格式: [{"column_name": str, "description": str, "dimension_type": str}]
            
        Returns:
            组合文本，格式:
            "表: {table_description}
            包含以下数据列:
            - {col1}: {description1} (类型: {dimension_type1})
            - {col2}: {description2} (类型: {dimension_type2})
            ..."
        """
        lines = [
            f"表: {table_description}",
            "包含以下数据列:"
        ]
        
        for col_info in columns_info:
            col_name = col_info.get("column_name", "")
            description = col_info.get("description", "")
            dimension_type = col_info.get("dimension_type", "other")
            
            lines.append(f"- {col_name}: {description} (类型: {dimension_type})")
        
        text = "\n".join(lines)
        logger.debug(f"组合文本生成完成，长度: {len(text)} 字符")
        return text
    
    def schema_to_json_text(self, schema: dict) -> str:
        """
        将 Schema 序列化为 JSON 字符串（用于 ES 存储）
        
        Args:
            schema: Schema 字典
            
        Returns:
            JSON 格式字符串
        """
        json_text = json.dumps(schema, ensure_ascii=False, indent=2)
        logger.debug(f"Schema 序列化为 JSON 完成，长度: {len(json_text)} 字符")
        return json_text


# 单例实例
_schema_service_instance: Optional[SchemaService] = None


def get_schema_service() -> SchemaService:
    """获取 SchemaService 单例实例"""
    global _schema_service_instance
    if _schema_service_instance is None:
        _schema_service_instance = SchemaService()
    return _schema_service_instance
