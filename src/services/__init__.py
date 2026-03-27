# -*- coding: utf-8 -*-
"""服务模块"""

from .file_service import (
    fetch_from_url,
    fetch_from_path,
    fetch_from_base64,
    get_file_type,
)

from .excel_csv_service import (
    split_excel_to_csvs,
    process_single_csv,
    read_csv_preview,
    sanitize_table_name,
)

__all__ = [
    # 文件获取服务
    'fetch_from_url',
    'fetch_from_path',
    'fetch_from_base64',
    'get_file_type',
    # Excel/CSV 处理服务
    'split_excel_to_csvs',
    'process_single_csv',
    'read_csv_preview',
    'sanitize_table_name',
]

from .sqlite_service import SQLiteService, get_sqlite_service
from .schema_service import SchemaService, get_schema_service
from .embedding_service import EmbeddingService, get_embedding_service
from .milvus_service import MilvusService, get_milvus_service

__all__ += [
    "SQLiteService",
    "get_sqlite_service",
    "SchemaService",
    "get_schema_service",
    "EmbeddingService",
    "get_embedding_service",
    "MilvusService",
    "get_milvus_service",
]
