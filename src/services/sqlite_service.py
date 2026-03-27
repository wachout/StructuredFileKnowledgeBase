# -*- coding: utf-8 -*-
"""
SQLite 数据库管理服务
每个知识库 ID 对应一个独立的 SQLite 数据库
"""

import sqlite3
import logging
import os
from pathlib import Path
from typing import Optional

import pandas as pd

# 获取项目根目录
ROOT_DIR = Path(__file__).parent.parent.parent

logger = logging.getLogger(__name__)


class SQLiteService:
    """SQLite 数据库管理服务：每个知识库 ID 对应一个独立的 SQLite 数据库"""
    
    DATA_DIR = "data"  # 相对于项目根目录
    
    def __init__(self):
        """初始化服务，确保数据目录存在"""
        self._data_path = ROOT_DIR / self.DATA_DIR
        self._data_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"SQLite 服务初始化完成，数据目录: {self._data_path}")
    
    def get_db_path(self, knowledge_id: str) -> str:
        """
        获取知识库对应的 SQLite 数据库路径: data/{id}/knowledge.db
        
        Args:
            knowledge_id: 知识库 ID
            
        Returns:
            数据库文件的绝对路径
        """
        db_dir = self._data_path / knowledge_id
        # 确保目录存在
        db_dir.mkdir(parents=True, exist_ok=True)
        return str(db_dir / "knowledge.db")
    
    def create_database(self, knowledge_id: str) -> str:
        """
        创建知识库对应的 SQLite 数据库，返回数据库路径
        
        Args:
            knowledge_id: 知识库 ID
            
        Returns:
            数据库文件的绝对路径
        """
        db_path = self.get_db_path(knowledge_id)
        
        # 创建数据库并初始化元数据表
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            # 创建元数据表，记录每个表的信息
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS _metadata (
                    table_name TEXT PRIMARY KEY,
                    description TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()
        
        logger.info(f"数据库创建成功: {db_path}")
        return db_path
    
    def infer_column_type(self, series: pd.Series) -> str:
        """
        根据 pandas Series 的实际数据推断 SQLite 列类型
        
        Args:
            series: pandas 数据列
            
        Returns:
            SQLite 列类型: INTEGER, REAL 或 TEXT
        """
        # 移除空值后进行类型推断
        non_null = series.dropna()
        
        if len(non_null) == 0:
            return "TEXT"
        
        dtype = non_null.dtype
        
        # 整数类型
        if pd.api.types.is_integer_dtype(dtype):
            return "INTEGER"
        
        # 浮点数类型
        if pd.api.types.is_float_dtype(dtype):
            return "REAL"
        
        # 布尔类型映射为整数
        if pd.api.types.is_bool_dtype(dtype):
            return "INTEGER"
        
        # 日期时间类型存为文本
        if pd.api.types.is_datetime64_any_dtype(dtype):
            return "TEXT"
        
        # 尝试检测数值型字符串
        if pd.api.types.is_object_dtype(dtype):
            try:
                # 尝试转换为数值
                numeric_series = pd.to_numeric(non_null, errors='coerce')
                non_null_numeric = numeric_series.dropna()
                
                # 如果超过 80% 能转换为数值，则认为是数值列
                if len(non_null_numeric) >= len(non_null) * 0.8:
                    # 检查是否都是整数
                    if (numeric_series.dropna() % 1 == 0).all():
                        return "INTEGER"
                    return "REAL"
            except (ValueError, TypeError):
                pass
        
        # 默认返回 TEXT
        return "TEXT"
    
    def _escape_column_name(self, column_name: str) -> str:
        """
        转义列名，处理包含特殊字符的列名
        
        Args:
            column_name: 原始列名
            
        Returns:
            转义后的列名（用双引号包裹）
        """
        # 双引号内的双引号需要转义为两个双引号
        escaped = column_name.replace('"', '""')
        return f'"{escaped}"'
    
    def create_table(self, db_path: str, table_name: str, columns_info: list[dict], 
                     df: Optional[pd.DataFrame] = None) -> None:
        """
        根据列信息动态创建表
        
        Args:
            db_path: 数据库文件路径
            table_name: 表名
            columns_info: 列信息列表，格式: [{"column_name": str, "description": str, "dimension_type": str}]
            df: 可选的 DataFrame，用于推断列类型
        """
        # 构建列定义
        column_defs = []
        for col_info in columns_info:
            col_name = col_info["column_name"]
            escaped_name = self._escape_column_name(col_name)
            
            # 如果提供了 DataFrame，则推断列类型；否则默认 TEXT
            if df is not None and col_name in df.columns:
                col_type = self.infer_column_type(df[col_name])
            else:
                col_type = "TEXT"
            
            column_defs.append(f"{escaped_name} {col_type}")
        
        # 转义表名
        escaped_table_name = self._escape_column_name(table_name)
        
        # 构建 CREATE TABLE 语句
        columns_sql = ", ".join(column_defs)
        create_sql = f"CREATE TABLE IF NOT EXISTS {escaped_table_name} ({columns_sql})"
        
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(create_sql)
            conn.commit()
        
        logger.info(f"表 {table_name} 创建成功，共 {len(columns_info)} 列")
    
    def import_csv_data(self, db_path: str, table_name: str, csv_path: str) -> int:
        """
        导入 CSV 数据到表中
        
        Args:
            db_path: 数据库文件路径
            table_name: 表名
            csv_path: CSV 文件路径
            
        Returns:
            导入的行数
        """
        # 使用 pandas 读取 CSV
        df = pd.read_csv(csv_path, encoding='utf-8')
        
        # 使用 DataFrame.to_sql 写入 SQLite
        with sqlite3.connect(db_path) as conn:
            # if_exists='append' 表示追加数据，index=False 不写入 DataFrame 索引
            df.to_sql(table_name, conn, if_exists='append', index=False)
        
        row_count = len(df)
        logger.info(f"CSV 数据导入成功: {csv_path} -> {table_name}, 共 {row_count} 行")
        return row_count
    
    def save_table_metadata(self, db_path: str, table_name: str, description: str) -> None:
        """
        保存表的元数据（描述信息）
        
        Args:
            db_path: 数据库文件路径
            table_name: 表名
            description: 表描述
        """
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            # 使用 INSERT OR REPLACE 实现 upsert
            cursor.execute("""
                INSERT OR REPLACE INTO _metadata (table_name, description, created_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
            """, (table_name, description))
            conn.commit()
        
        logger.info(f"表元数据保存成功: {table_name}")
    
    def get_all_tables(self, db_path: str) -> list[dict]:
        """
        获取数据库中所有表的信息（不包括 _metadata 表）
        
        Args:
            db_path: 数据库文件路径
            
        Returns:
            表信息列表，格式: [{"table_name": str, "description": str, "created_at": str}]
        """
        if not os.path.exists(db_path):
            return []
        
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            
            # 获取所有用户表（排除 sqlite 系统表和 _metadata 表）
            cursor.execute("""
                SELECT name FROM sqlite_master 
                WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name != '_metadata'
            """)
            tables = [row[0] for row in cursor.fetchall()]
            
            # 获取每个表的元数据
            result = []
            for table_name in tables:
                cursor.execute(
                    "SELECT description, created_at FROM _metadata WHERE table_name = ?",
                    (table_name,)
                )
                row = cursor.fetchone()
                
                table_info = {
                    "table_name": table_name,
                    "description": row[0] if row else "",
                    "created_at": row[1] if row else ""
                }
                result.append(table_info)
            
            return result
    
    def get_table_columns(self, db_path: str, table_name: str) -> list[dict]:
        """
        获取表的列信息
        
        Args:
            db_path: 数据库文件路径
            table_name: 表名
            
        Returns:
            列信息列表，格式: [{"name": str, "type": str}]
        """
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            # 使用 PRAGMA 获取表结构
            cursor.execute(f'PRAGMA table_info("{table_name}")')
            columns = cursor.fetchall()
            
            return [
                {"name": col[1], "type": col[2]}
                for col in columns
            ]
    
    def create_table_with_data(self, knowledge_id: str, table_name: str, 
                                description: str, csv_path: str, 
                                columns_info: list[dict]) -> dict:
        """
        一站式方法：创建表、导入数据、保存元数据
        
        Args:
            knowledge_id: 知识库 ID
            table_name: 表名
            description: 表描述
            csv_path: CSV 文件路径
            columns_info: 列信息列表，格式: [{"column_name": str, "description": str, "dimension_type": str}]
            
        Returns:
            操作结果: {"table_name": str, "row_count": int, "column_count": int}
        """
        # 确保数据库存在
        db_path = self.create_database(knowledge_id)
        
        # 读取 CSV 以便推断列类型
        df = pd.read_csv(csv_path, encoding='utf-8')
        
        # 创建表
        self.create_table(db_path, table_name, columns_info, df)
        
        # 导入数据
        with sqlite3.connect(db_path) as conn:
            df.to_sql(table_name, conn, if_exists='append', index=False)
        row_count = len(df)
        
        # 保存元数据
        self.save_table_metadata(db_path, table_name, description)
        
        logger.info(f"表 {table_name} 创建并导入数据成功: {row_count} 行, {len(columns_info)} 列")
        
        return {
            "table_name": table_name,
            "row_count": row_count,
            "column_count": len(columns_info)
        }
    
    def execute_sql(self, db_path: str, sql: str, params: tuple = None) -> dict:
        """
        执行任意 SQL（仅限 SELECT）查询
        
        安全限制:
        - 仅允许 SELECT 语句
        - 拒绝 INSERT/UPDATE/DELETE/DROP/ALTER/CREATE 等修改性语句
        - 对 SQL 做简单的安全检查（strip + upper 后检查是否以 SELECT 开头）
        
        Args:
            db_path: 数据库文件路径
            sql: SQL 查询语句（仅支持 SELECT）
            params: 可选的查询参数元组
        
        Returns:
            {
                "columns": ["列名1", "列名2", ...],
                "data": [["值1", "值2", ...], ...],  # 每行是一个列表
                "row_count": int  # 结果行数
            }
        
        Raises:
            ValueError: SQL 不是 SELECT 语句或包含多条语句
            sqlite3.Error: SQL 执行错误
        """
        # 安全检查：去除空白并转为大写
        sql_stripped = sql.strip()
        sql_upper = sql_stripped.upper()
        
        # 检查是否以 SELECT 开头
        if not sql_upper.startswith("SELECT"):
            logger.warning(f"拒绝执行非 SELECT 语句: {sql_stripped[:50]}...")
            raise ValueError("仅允许执行 SELECT 查询语句")
        
        # 检查是否包含多条语句（分号分隔）
        # 移除字符串字面量后检查分号
        sql_without_strings = sql_stripped
        # 简单检查：如果去掉末尾分号后还有分号，则可能是多条语句
        sql_check = sql_stripped.rstrip(';')
        if ';' in sql_check:
            logger.warning(f"拒绝执行多条 SQL 语句: {sql_stripped[:50]}...")
            raise ValueError("不允许执行多条 SQL 语句")
        
        # 检查是否包含危险关键字（额外安全层）
        dangerous_keywords = ['INSERT', 'UPDATE', 'DELETE', 'DROP', 'ALTER', 'CREATE', 'TRUNCATE', 'REPLACE']
        for keyword in dangerous_keywords:
            # 使用单词边界检查，避免误判如 "SELECTED" 
            if f' {keyword} ' in f' {sql_upper} ' or sql_upper.startswith(f'{keyword} '):
                logger.warning(f"拒绝执行包含 {keyword} 的语句: {sql_stripped[:50]}...")
                raise ValueError(f"不允许执行包含 {keyword} 的语句")
        
        try:
            with sqlite3.connect(db_path) as conn:
                cursor = conn.cursor()
                
                if params:
                    cursor.execute(sql_stripped, params)
                else:
                    cursor.execute(sql_stripped)
                
                # 获取列名
                columns = [desc[0] for desc in cursor.description] if cursor.description else []
                
                # 获取数据
                rows = cursor.fetchall()
                data = [list(row) for row in rows]
                
                logger.info(f"SQL 查询执行成功，返回 {len(data)} 行")
                
                return {
                    "columns": columns,
                    "data": data,
                    "row_count": len(data)
                }
                
        except sqlite3.Error as e:
            logger.error(f"SQL 执行错误: {e}")
            raise
    
    def search_values_like(self, db_path: str, table_name: str, 
                           keyword: str, columns: list = None) -> list:
        """
        对指定表执行 LIKE 模糊匹配，用于在数据中搜索关键词
        
        Args:
            db_path: 数据库文件路径
            table_name: 表名
            keyword: 搜索关键词
            columns: 指定搜索的列名列表。如果为 None，则在所有 TEXT 类型的列中搜索
        
        Returns:
            [
                {
                    "column_name": "产品名称",
                    "matched_values": ["苹果手机", "苹果电脑"]  # 去重后的匹配值，最多10个
                }
            ]
        """
        result = []
        
        # 转义表名
        escaped_table_name = self._escape_column_name(table_name)
        
        with sqlite3.connect(db_path) as conn:
            cursor = conn.cursor()
            
            # 如果未指定列，获取所有 TEXT 类型的列
            if columns is None:
                cursor.execute(f'PRAGMA table_info({escaped_table_name})')
                table_info = cursor.fetchall()
                # table_info 格式: (cid, name, type, notnull, dflt_value, pk)
                columns = [col[1] for col in table_info if col[2].upper() == 'TEXT']
            
            # 对每个目标列执行模糊搜索
            for col_name in columns:
                escaped_col_name = self._escape_column_name(col_name)
                
                try:
                    # 使用参数化查询防止 SQL 注入
                    query = f'SELECT DISTINCT {escaped_col_name} FROM {escaped_table_name} WHERE {escaped_col_name} LIKE ? LIMIT 10'
                    cursor.execute(query, (f'%{keyword}%',))
                    rows = cursor.fetchall()
                    
                    # 提取非空匹配值
                    matched_values = [row[0] for row in rows if row[0] is not None]
                    
                    # 忽略空结果的列
                    if matched_values:
                        result.append({
                            "column_name": col_name,
                            "matched_values": matched_values
                        })
                        
                except sqlite3.Error as e:
                    logger.warning(f"搜索列 {col_name} 时出错: {e}")
                    continue
        
        logger.info(f"模糊搜索完成: 表={table_name}, 关键词={keyword}, 匹配列数={len(result)}")
        return result
    
    def get_table_schema_info(self, db_path: str) -> list:
        """
        获取数据库完整结构信息（表 + 列 + 元数据描述），一次性返回所有信息
        
        Args:
            db_path: 数据库文件路径
        
        Returns:
            [
                {
                    "table_name": "销售数据",
                    "description": "2024年各区域销售明细",  # 来自 _metadata 表
                    "columns": [
                        {"name": "产品名称", "type": "TEXT"},
                        {"name": "销售金额", "type": "REAL"}
                    ]
                }
            ]
        """
        result = []
        
        # 获取所有用户表
        tables = self.get_all_tables(db_path)
        
        for table_info in tables:
            table_name = table_info["table_name"]
            
            # 获取列信息
            columns = self.get_table_columns(db_path, table_name)
            
            # 构建完整的表结构信息
            schema_info = {
                "table_name": table_name,
                "description": table_info.get("description", ""),
                "columns": columns
            }
            result.append(schema_info)
        
        logger.info(f"获取数据库结构信息完成: {db_path}, 共 {len(result)} 个表")
        return result


# 单例实例
_sqlite_service_instance: Optional[SQLiteService] = None


def get_sqlite_service() -> SQLiteService:
    """获取 SQLiteService 单例实例"""
    global _sqlite_service_instance
    if _sqlite_service_instance is None:
        _sqlite_service_instance = SQLiteService()
    return _sqlite_service_instance
