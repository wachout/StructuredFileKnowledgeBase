# -*- coding: utf-8 -*-
"""
知识库路由模块
提供知识库创建的 API 接口，编排整个知识库构建流程
"""

import logging
import os
import shutil
import time
from flask import Blueprint, jsonify, request

# 导入服务模块
from services.file_service import (
    fetch_from_url,
    fetch_from_path,
    fetch_from_base64,
    get_file_type
)
from services.excel_csv_service import (
    split_excel_to_csvs,
    process_single_csv,
    read_csv_preview
)
from services.sqlite_service import get_sqlite_service
from services.schema_service import get_schema_service
from services.embedding_service import get_embedding_service
from services.milvus_service import get_milvus_service
from services.elasticsearch_service import get_elasticsearch_service
from services.neo4j_service import get_neo4j_service
from agents.column_analyzer import get_column_analyzer
from agents.semantic_analyzer import get_semantic_analyzer
from agents.query_agent import get_query_agent
from utils.helpers import ensure_dir, get_csv_dir, get_data_dir, validate_knowledge_id
from config import Config

# 配置日志
logger = logging.getLogger(__name__)

# 创建知识库蓝图
knowledge_base_bp = Blueprint('knowledge_base', __name__)


@knowledge_base_bp.route('/ping', methods=['GET'])
def ping():
    """
    健康检查接口
    用于验证知识库服务是否正常运行
    
    Returns:
        JSON 响应，包含 pong 消息
    """
    return jsonify({
        'message': 'pong'
    })


@knowledge_base_bp.route('', methods=['POST'])
def create_knowledge_base():
    """
    创建知识库主接口
    
    请求体 (JSON):
        {
            "id": "required, 唯一标识",
            "upload_type": "url | path | base64",
            "file_url": "文件URL（upload_type=url时）",
            "file_path": "文件路径（upload_type=path时）",
            "file_data": "Base64数据（upload_type=base64时）",
            "file_name": "文件名（base64时必填）"
        }
    
    Returns:
        成功: {"code": 200, "message": "知识库创建成功", "data": {...}}
        失败: {"code": 4xx/5xx, "error": "错误信息"}
    """
    total_start_time = time.time()
    print("\n" + "="*60)
    print("========== 开始创建知识库 ==========")
    print("="*60)
    logger.info("="*60)
    logger.info("========== 开始创建知识库 ==========")
    logger.info("="*60)
    
    try:
        # =============== 1. 参数校验 ===============
        data = request.get_json(silent=True)
        if not data:
            return jsonify({"code": 400, "error": "请求体必须是 JSON 格式"}), 400
        
        # 校验 id
        knowledge_id = data.get('id')
        if not knowledge_id:
            return jsonify({"code": 400, "error": "缺少唯一标识 id"}), 400
        
        if not validate_knowledge_id(knowledge_id):
            return jsonify({"code": 400, "error": "id 格式不合法，只允许字母、数字、下划线、短横线"}), 400
        
        # 校验 upload_type
        upload_type = data.get('upload_type')
        valid_upload_types = ['url', 'path', 'base64']
        if not upload_type:
            return jsonify({"code": 400, "error": "缺少 upload_type 参数"}), 400
        
        if upload_type not in valid_upload_types:
            return jsonify({
                "code": 400, 
                "error": f"upload_type 必须是以下之一: {', '.join(valid_upload_types)}"
            }), 400
        
        # 根据 upload_type 校验对应字段
        if upload_type == 'url':
            if not data.get('file_url'):
                return jsonify({"code": 400, "error": "upload_type=url 时必须提供 file_url"}), 400
        elif upload_type == 'path':
            if not data.get('file_path'):
                return jsonify({"code": 400, "error": "upload_type=path 时必须提供 file_path"}), 400
        elif upload_type == 'base64':
            if not data.get('file_data'):
                return jsonify({"code": 400, "error": "upload_type=base64 时必须提供 file_data"}), 400
            if not data.get('file_name'):
                return jsonify({"code": 400, "error": "upload_type=base64 时必须提供 file_name"}), 400
        
        logger.info(f"[步骤1] 参数校验通过，knowledge_id: {knowledge_id}, upload_type: {upload_type}")
        print(f"[步骤1] 参数校验通过: {knowledge_id}, 上传类型: {upload_type}")
        
        # =============== 2. 获取文件 ===============
        logger.info("[步骤2] 开始获取文件...")
        print("[步骤2] 开始获取文件...")
        step_start = time.time()
        csv_dir = get_csv_dir(knowledge_id)
        ensure_dir(csv_dir)
        logger.info(f"[步骤2] CSV目录: {csv_dir}")
        
        try:
            if upload_type == 'url':
                file_path = fetch_from_url(data['file_url'], csv_dir)
            elif upload_type == 'path':
                file_path = fetch_from_path(data['file_path'], csv_dir)
            else:  # base64
                file_path = fetch_from_base64(
                    data['file_data'], 
                    data['file_name'], 
                    csv_dir
                )
        except FileNotFoundError as e:
            return jsonify({"code": 400, "error": f"文件不存在: {str(e)}"}), 400
        except Exception as e:
            logger.error(f"文件获取失败: {str(e)}")
            return jsonify({"code": 500, "error": f"文件获取失败: {str(e)}"}), 500
        
        logger.info(f"[步骤2] 文件获取完成，路径: {file_path}，耗时: {time.time() - step_start:.2f}s")
        print(f"[步骤2] 文件获取完成: {file_path}")
        
        # =============== 3. 处理文件 ===============
        logger.info("[步骤3] 开始处理文件...")
        print("[步骤3] 开始处理文件...")
        step_start = time.time()
        file_type = get_file_type(file_path)
        logger.info(f"[步骤3] 文件类型: {file_type}")
        
        if file_type == 'unknown':
            return jsonify({
                "code": 400, 
                "error": "不支持的文件格式，仅支持 Excel (.xlsx, .xls) 和 CSV (.csv)"
            }), 400
        
        try:
            if file_type == 'excel':
                csv_info_list = split_excel_to_csvs(file_path, csv_dir)
            else:  # csv
                csv_info = process_single_csv(file_path, csv_dir)
                csv_info_list = [csv_info]
        except Exception as e:
            logger.error(f"文件处理失败: {str(e)}")
            return jsonify({"code": 500, "error": f"文件处理失败: {str(e)}"}), 500
        
        logger.info(f"[步骤3] 文件处理完成，CSV 数量: {len(csv_info_list)}，耗时: {time.time() - step_start:.2f}s")
        print(f"[步骤3] 文件处理完成，CSV 数量: {len(csv_info_list)}")
        
        # 输出每个 CSV 的信息
        for idx, csv_info in enumerate(csv_info_list, 1):
            logger.info(f"[步骤3] CSV {idx}: 表名={csv_info['table_name']}, 描述={csv_info['description']}, 路径={csv_info['csv_path']}")
            print(f"[步骤3] CSV {idx}: 表名={csv_info['table_name']}, 描述={csv_info['description']}")
        
        # =============== 4. 创建 SQLite 数据库 ===============
        logger.info("[步骤4] 开始创建 SQLite 数据库...")
        print("[步骤4] 开始创建 SQLite 数据库...")
        step_start = time.time()
        sqlite_service = get_sqlite_service()
        db_path = sqlite_service.create_database(knowledge_id)
        logger.info(f"[步骤4] SQLite 数据库创建完成，路径: {db_path}，耗时: {time.time() - step_start:.2f}s")
        print(f"[步骤4] SQLite 数据库创建完成: {db_path}")
        
        # =============== 5. 初始化服务 ===============
        logger.info("[步骤5] 初始化服务...")
        print("[步骤5] 初始化服务...")
        schema_service = get_schema_service()
        column_analyzer = get_column_analyzer()
        logger.info("[步骤5] 服务初始化完成")
        print("[步骤5] 服务初始化完成")
        
        # 可选服务（根据配置决定是否启用）
        embedding_service = None
        milvus_service = None
        es_service = None
        semantic_analyzer = None
        neo4j_service = None
        
        # 初始化 Milvus（如果启用）
        milvus_initialized = False
        if Config.MILVUS_FLAG:
            try:
                embedding_service = get_embedding_service()
                milvus_service = get_milvus_service()
                milvus_service.init_collection(knowledge_id)
                milvus_initialized = True
                logger.info("Milvus Collection 初始化完成")
                print("[步骤5] Milvus Collection 初始化完成")
            except Exception as e:
                logger.warning(f"Milvus 初始化失败，将跳过向量存储: {str(e)}")
        
        # 初始化 ES（如果配置了）
        es_initialized = False
        try:
            es_service = get_elasticsearch_service()
            es_service.init_index(knowledge_id)
            es_initialized = True
            logger.info("Elasticsearch 索引初始化完成")
        except Exception as e:
            logger.warning(f"Elasticsearch 初始化失败，将跳过 ES 存储: {str(e)}")
        
        # =============== 6. 循环处理每个 CSV 文件 ===============
        logger.info(f"[步骤6] 开始循环处理 {len(csv_info_list)} 个 CSV 文件...")
        print(f"\n[步骤6] 开始循环处理 {len(csv_info_list)} 个 CSV 文件...")
        tables_result = []
        all_schemas = []
        all_tables_analysis = []
        
        for idx, csv_info in enumerate(csv_info_list, 1):
            csv_path = csv_info['csv_path']
            description = csv_info['description']
            table_name = csv_info['table_name']
            
            logger.info(f"[步骤6-{idx}] 开始处理表 {idx}/{len(csv_info_list)}: {table_name}")
            logger.info(f"[步骤6-{idx}] CSV路径: {csv_path}")
            print(f"\n[步骤6-{idx}] 开始处理表 {idx}/{len(csv_info_list)}: {table_name}")
            table_start = time.time()
            
            try:
                # 6a. 读取预览数据
                logger.info(f"[步骤6-{idx}] 6a. 读取预览数据...")
                print(f"[步骤6-{idx}] 6a. 读取预览数据...")
                preview = read_csv_preview(csv_path)
                logger.info(f"[步骤6-{idx}] 预览数据读取完成，列数: {len(preview['columns'])}，总行数: {preview['row_count']}")
                
                # 6b. LLM 分析列描述
                logger.info(f"[步骤6-{idx}] 6b. LLM 分析列描述...")
                col_analysis_start = time.time()
                try:
                    columns_info = column_analyzer.analyze_columns(preview, description)
                    col_analysis_elapsed = time.time() - col_analysis_start
                    logger.info(f"[步骤6-{idx}] 列分析完成，分析了 {len(columns_info)} 列，耗时: {col_analysis_elapsed:.2f}s")
                    print(f"[步骤6-{idx}] 列分析完成，分析了 {len(columns_info)} 列，耗时: {col_analysis_elapsed:.2f}s")
                except Exception as e:
                    logger.warning(f"[步骤6-{idx}] 列分析失败，使用默认值: {str(e)}")
                    # 使用默认列信息
                    columns_info = [
                        {"column_name": col, "description": f"数据列: {col}", "dimension_type": "other"}
                        for col in preview['columns']
                    ]
                
                # 6c. 创建表并导入数据
                logger.info(f"[步骤6-{idx}] 6c. 创建表并导入数据...")
                try:
                    table_result = sqlite_service.create_table_with_data(
                        knowledge_id, table_name, description, csv_path, columns_info
                    )
                    logger.info(f"[步骤6-{idx}] 表创建完成，行数: {table_result['row_count']}")
                    print(f"[步骤6-{idx}] 表创建完成，行数: {table_result['row_count']}")
                except Exception as e:
                    logger.error(f"[步骤6-{idx}] 表创建失败: {str(e)}")
                    print(f"[步骤6-{idx}] 表创建失败: {str(e)}")
                    raise  # 重新抛出异常，让外层处理
                
                # 6d. 生成 Schema
                logger.info(f"[步骤6-{idx}] 6d. 生成 Schema...")
                schema = schema_service.generate_table_schema(
                    table_name, description, columns_info, db_path
                )
                schema_text = schema_service.schema_to_text(schema)
                combined_text = schema_service.generate_combined_text(description, columns_info)
                schema_json = schema_service.schema_to_json_text(schema)
                all_schemas.append(schema)
                logger.info(f"[步骤6-{idx}] Schema 生成完成")
                print(f"[步骤6-{idx}] Schema 生成完成")
                
                # 6e. 向量化并存入 Milvus
                if milvus_initialized and embedding_service and milvus_service:
                    logger.info(f"[步骤6-{idx}] 6e. 向量化并存入 Milvus...")
                    try:
                        schema_vector = embedding_service.embed_text(schema_text)
                        combined_vector = embedding_service.embed_text(combined_text)
                        milvus_service.insert_schema_vector(knowledge_id, table_name, schema_text, schema_vector)
                        milvus_service.insert_combined_vector(knowledge_id, table_name, combined_text, combined_vector)
                        logger.info(f"[步骤6-{idx}] Milvus 向量存储完成")
                    except Exception as e:
                        logger.warning(f"[步骤6-{idx}] Milvus 存储失败: {str(e)}")
                
                # 6f. 存入 Elasticsearch
                if es_initialized and es_service:
                    logger.info(f"[步骤6-{idx}] 6f. 存入 Elasticsearch...")
                    try:
                        # 生成列信息文本
                        columns_text = "\n".join([
                            f"{col['column_name']}: {col['description']}"
                            for col in columns_info
                        ])
                        es_service.index_table_info(
                            knowledge_id, table_name, description,
                            columns_text, combined_text, schema_json
                        )
                        logger.info(f"[步骤6-{idx}] Elasticsearch 索引完成")
                    except Exception as e:
                        logger.warning(f"[步骤6-{idx}] Elasticsearch 存储失败: {str(e)}")
                
                # 6g. 语义分析
                if Config.NEO4J_FLAG:
                    logger.info(f"[步骤6-{idx}] 6g. 语义分析...")
                    try:
                        semantic_analyzer = get_semantic_analyzer()
                        table_analysis = semantic_analyzer.analyze_table_semantics(schema, combined_text)
                        all_tables_analysis.append(table_analysis)
                        logger.info(f"[步骤6-{idx}] 语义分析完成")
                    except Exception as e:
                        logger.warning(f"[步骤6-{idx}] 语义分析失败: {str(e)}")
                        # 使用默认的分析结果
                        all_tables_analysis.append({
                            "table_name": table_name,
                            "table_description": description,
                            "subjects": [],
                            "attributes": [],
                            "metrics": [],
                            "time_dimensions": [],
                            "spatial_dimensions": [],
                            "relationships": []
                        })
                
                # 记录表结果
                tables_result.append({
                    "table_name": table_name,
                    "description": description,
                    "row_count": table_result['row_count'],
                    "column_count": table_result['column_count']
                })
                
                logger.info(f"[步骤6-{idx}] 表 {table_name} 处理完成，耗时: {time.time() - table_start:.2f}s")
                print(f"[步骤6-{idx}] 表 {table_name} 处理完成，耗时: {time.time() - table_start:.2f}s")
                
            except Exception as e:
                logger.error(f"[步骤6-{idx}] 表 {table_name} 处理失败: {str(e)}")
                print(f"[步骤6-{idx}] 表 {table_name} 处理失败: {str(e)}")
                # 继续处理下一个表
                continue
        
        # =============== 7. 跨表关系分析 ===============
        logger.info("[步骤7] 跨表关系分析...")
        cross_table_relations = []
        if Config.NEO4J_FLAG and len(all_schemas) > 1:
            try:
                semantic_analyzer = get_semantic_analyzer()
                cross_table_relations = semantic_analyzer.analyze_cross_table_relations(all_schemas)
                logger.info(f"[步骤7] 跨表关系分析完成，识别到 {len(cross_table_relations)} 个关系")
            except Exception as e:
                logger.warning(f"[步骤7] 跨表关系分析失败: {str(e)}")
        
        # =============== 8. 构建 Neo4j 图谱 ===============
        logger.info("[步骤8] 构建 Neo4j 图谱...")
        if Config.NEO4J_FLAG and all_tables_analysis:
            try:
                neo4j_service = get_neo4j_service()
                neo4j_service.create_graph(knowledge_id, all_tables_analysis, cross_table_relations)
                logger.info("[步骤8] Neo4j 图谱构建完成")
            except Exception as e:
                logger.warning(f"[步骤8] Neo4j 图谱构建失败: {str(e)}")
        
        # =============== 9. 返回成功响应 ===============
        total_time = time.time() - total_start_time
        logger.info("="*60)
        logger.info(f"========== 知识库创建完成，总耗时: {total_time:.2f}s ==========")
        logger.info(f"========== 成功处理 {len(tables_result)} 个表 ==========")
        logger.info("="*60)
        print("\n" + "="*60)
        print(f"========== 知识库创建完成，总耗时: {total_time:.2f}s ==========")
        print(f"========== 成功处理 {len(tables_result)} 个表 ==========")
        print("="*60)
        
        return jsonify({
            "code": 200,
            "message": "知识库创建成功",
            "data": {
                "id": knowledge_id,
                "tables": tables_result,
                "total_tables": len(tables_result),
                "status": "completed"
            }
        })
        
    except Exception as e:
        logger.exception(f"知识库创建过程中发生未预期错误: {str(e)}")
        return jsonify({
            "code": 500,
            "error": f"服务器内部错误: {str(e)}"
        }), 500


@knowledge_base_bp.route('/query', methods=['POST'])
def query_knowledge_base():
    """
    查询知识库接口
    
    POST /api/knowledge-base/query
    
    请求体 (JSON):
        {
            "id": "required, 知识库唯一标识",
            "question": "required, 自然语言查询问题"
        }
    
    成功响应:
        {
            "code": 200,
            "message": "查询成功",
            "data": {
                "sql": str,
                "sql_type": str,
                "execution_result": {"columns": [...], "data": [[...]], "row_count": int},
                "satisfaction_score": float,
                "satisfaction_reason": str,
                "columns_with_description": [...],
                "columns_with_table_prefix": [...],
                "logical_calculations": str or null,
                "tables_used": [str]
            }
        }
    
    错误响应:
        {
            "code": 400/404/500,
            "error": "错误描述"
        }
    """
    start_time = time.time()
    logger.info("========== 开始处理知识库查询请求 ==========")
    
    try:
        # 1. 校验参数
        data = request.get_json(silent=True)
        if not data:
            return jsonify({"code": 400, "error": "请求体必须是 JSON 格式"}), 400
        
        # 校验 id
        knowledge_id = data.get('id')
        if not knowledge_id:
            return jsonify({"code": 400, "error": "缺少必填参数 id"}), 400
        
        if not validate_knowledge_id(knowledge_id):
            return jsonify({"code": 400, "error": "id 格式不合法，只允许字母、数字、下划线、短横线"}), 400
        
        # 校验 question
        question = data.get('question')
        if not question:
            return jsonify({"code": 400, "error": "缺少必填参数 question"}), 400
        
        if not isinstance(question, str) or len(question.strip()) == 0:
            return jsonify({"code": 400, "error": "question 不能为空"}), 400
        
        question = question.strip()
        
        logger.info(f"参数校验通过，knowledge_id: {knowledge_id}, question: {question[:50]}...")
        
        # 2. 创建 QueryAgent 实例并执行查询
        query_agent = get_query_agent()
        result = query_agent.query(knowledge_id, question)
        
        # 3. 根据结果返回响应
        code = result.get("code", 200)
        
        elapsed_time = time.time() - start_time
        logger.info(f"查询请求处理完成，耗时: {elapsed_time:.2f}s, code: {code}")
        
        if code == 200:
            return jsonify(result)
        elif code == 404:
            return jsonify({
                "code": 404,
                "error": result.get("message", "资源不存在")
            }), 404
        else:
            return jsonify({
                "code": code,
                "error": result.get("message", "查询失败")
            }), code
        
    except Exception as e:
        elapsed_time = time.time() - start_time
        logger.exception(f"知识库查询过程中发生未预期错误，耗时: {elapsed_time:.2f}s")
        return jsonify({
            "code": 500,
            "error": f"服务器内部错误: {str(e)}"
        }), 500


@knowledge_base_bp.route('/<knowledge_id>', methods=['DELETE'])
def delete_knowledge_base(knowledge_id):
    """
    删除知识库
    DELETE /api/knowledge-base/<knowledge_id>
    
    删除指定 ID 的知识库及其所有关联数据:
    1. 删除 SQLite 数据库文件和整个 data/{id}/ 目录
    2. 删除 Milvus Collection（如果 Milvus 启用）
    3. 删除 Elasticsearch 索引（如果 ES 可用）
    4. 删除 Neo4j 图谱数据（如果 Neo4j 启用）
    
    成功响应:
    {
        "code": 200,
        "message": "知识库删除成功",
        "data": {
            "id": "xxx",
            "deleted": {
                "sqlite": true/false,
                "milvus": true/false,
                "elasticsearch": true/false,
                "neo4j": true/false
            }
        }
    }
    
    错误响应:
    {
        "code": 400/404/500,
        "error": "错误描述"
    }
    """
    logger.info(f"========== 开始删除知识库: {knowledge_id} ==========")
    
    # 记录删除结果
    deleted_status = {
        "sqlite": False,
        "milvus": False,
        "elasticsearch": False,
        "neo4j": False
    }
    
    try:
        # 1. 参数校验
        if not knowledge_id:
            return jsonify({"code": 400, "error": "knowledge_id 不能为空"}), 400
        
        if not validate_knowledge_id(knowledge_id):
            return jsonify({"code": 400, "error": "knowledge_id 格式不合法，只允许字母、数字、下划线、短横线"}), 400
        
        logger.info(f"[步骤1] 参数校验通过，knowledge_id: {knowledge_id}")
        
        # 2. 检查知识库是否存在
        data_dir = get_data_dir(knowledge_id)
        sqlite_service = get_sqlite_service()
        db_path = sqlite_service.get_db_path(knowledge_id)
        
        # 检查数据目录或数据库文件是否存在
        if not os.path.exists(data_dir) and not os.path.exists(db_path):
            logger.warning(f"知识库不存在: {knowledge_id}")
            return jsonify({"code": 404, "error": f"知识库不存在: {knowledge_id}"}), 404
        
        logger.info(f"[步骤2] 知识库存在，数据目录: {data_dir}")
        
        # 3. 删除 SQLite 数据（删除整个数据目录）
        logger.info(f"[步骤3] 开始删除 SQLite 数据及目录...")
        try:
            if os.path.exists(data_dir):
                shutil.rmtree(data_dir)
                deleted_status["sqlite"] = True
                logger.info(f"[步骤3] SQLite 数据目录删除成功: {data_dir}")
            else:
                logger.info(f"[步骤3] 数据目录不存在，跳过: {data_dir}")
                deleted_status["sqlite"] = True  # 目录不存在也视为删除成功
        except Exception as e:
            logger.warning(f"[步骤3] SQLite 数据目录删除失败: {str(e)}")
        
        # 4. 删除 Milvus Collection（如果启用）
        logger.info(f"[步骤4] 开始删除 Milvus Collection...")
        if Config.MILVUS_FLAG:
            try:
                milvus_service = get_milvus_service()
                milvus_service.delete_collection(knowledge_id)
                deleted_status["milvus"] = True
                logger.info(f"[步骤4] Milvus Collection 删除成功")
            except Exception as e:
                logger.warning(f"[步骤4] Milvus Collection 删除失败: {str(e)}")
        else:
            logger.info(f"[步骤4] Milvus 未启用，跳过")
            deleted_status["milvus"] = True  # 未启用视为成功
        
        # 5. 删除 Elasticsearch 索引
        logger.info(f"[步骤5] 开始删除 Elasticsearch 索引...")
        try:
            es_service = get_elasticsearch_service()
            es_service.delete_index(knowledge_id)
            deleted_status["elasticsearch"] = True
            logger.info(f"[步骤5] Elasticsearch 索引删除成功")
        except Exception as e:
            logger.warning(f"[步骤5] Elasticsearch 索引删除失败: {str(e)}")
        
        # 6. 删除 Neo4j 图谱数据（如果启用）
        logger.info(f"[步骤6] 开始删除 Neo4j 图谱数据...")
        if Config.NEO4J_FLAG:
            try:
                neo4j_service = get_neo4j_service()
                neo4j_service.delete_knowledge_base_graph(knowledge_id)
                deleted_status["neo4j"] = True
                logger.info(f"[步骤6] Neo4j 图谱数据删除成功")
            except Exception as e:
                logger.warning(f"[步骤6] Neo4j 图谱数据删除失败: {str(e)}")
        else:
            logger.info(f"[步骤6] Neo4j 未启用，跳过")
            deleted_status["neo4j"] = True  # 未启用视为成功
        
        # 7. 返回成功响应
        logger.info(f"========== 知识库删除完成: {knowledge_id} ==========")
        logger.info(f"删除状态: {deleted_status}")
        
        return jsonify({
            "code": 200,
            "message": "知识库删除成功",
            "data": {
                "id": knowledge_id,
                "deleted": deleted_status
            }
        })
        
    except Exception as e:
        logger.exception(f"知识库删除过程中发生未预期错误: {str(e)}")
        return jsonify({
            "code": 500,
            "error": f"服务器内部错误: {str(e)}"
        }), 500
