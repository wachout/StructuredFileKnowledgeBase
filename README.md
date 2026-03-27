# StructuredFileKnowledgeBase

结构化文件知识库服务 - 基于 LLM 的智能数据分析平台

## 项目简介

本项目是一个 Flask 后端服务，提供结构化数据（Excel/CSV）的智能知识库管理功能。通过 LLM（大语言模型）实现自然语言查询、自动列分析、智能 SQL 生成等能力。

## 核心功能

- **知识库管理**: 创建、查询、删除知识库
- **多源数据接入**: 支持 URL、本地路径、Base64 三种方式上传文件
- **智能列分析**: 自动识别表描述与列描述，区分维度类型（实体/指标/时间等）
- **自然语言查询**: 将用户问题转换为 SQL 并执行
- **三模态索引**: 支持 Milvus（向量）、Elasticsearch（文本）、Neo4j（图谱）存储

## 技术栈

- **Web 框架**: Flask 3.0+
- **数据处理**: Pandas, OpenPyXL
- **数据库**: SQLite（主存储）
- **向量数据库**: Milvus（可选）
- **搜索引擎**: Elasticsearch（可选）
- **图数据库**: Neo4j（可选）
- **大模型**: 通义千问 (Qwen)

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量

```bash
cp .example.env .env
# 编辑 .env 文件，填入实际的 API Key 和数据库连接信息
```

### 3. 启动服务

```bash
cd src
python app.py
```

服务默认运行在 `http://0.0.0.0:5003`

## API 接口

### 健康检查

```bash
GET /health
GET /api/knowledge-base/ping
```

### 创建知识库

```bash
POST /api/knowledge-base
Content-Type: application/json

{
  "id": "knowledge_001",
  "upload_type": "path",
  "file_path": "/path/to/data.xlsx"
}
```

支持三种 `upload_type`:
- `url`: 通过 URL 下载文件
- `path`: 本地文件路径
- `base64`: Base64 编码的文件数据

### 查询知识库

```bash
POST /api/knowledge-base/query
Content-Type: application/json

{
  "id": "knowledge_001",
  "question": "查询销售额最高的前10个产品"
}
```

### 删除知识库

```bash
DELETE /api/knowledge-base/<knowledge_id>
```

## 项目结构

```
.
├── src/
│   ├── app.py                 # Flask 应用入口
│   ├── config.py              # 统一配置管理
│   ├── routes/
│   │   └── knowledge_base.py  # 知识库 API 路由
│   ├── services/              # 业务服务层
│   │   ├── sqlite_service.py      # SQLite 数据库服务
│   │   ├── excel_csv_service.py   # Excel/CSV 处理服务
│   │   ├── llm_service.py         # LLM 调用服务
│   │   ├── milvus_service.py      # Milvus 向量服务
│   │   ├── elasticsearch_service.py # ES 搜索服务
│   │   ├── neo4j_service.py       # Neo4j 图谱服务
│   │   └── ...
│   ├── agents/                # 智能体层
│   │   ├── column_analyzer.py     # 列分析智能体
│   │   ├── intent_recognizer.py   # 意图识别智能体
│   │   ├── sql_generator.py       # SQL 生成智能体
│   │   ├── query_agent.py         # 查询智能体
│   │   └── semantic_analyzer.py   # 语义分析智能体
│   └── utils/
│       └── helpers.py         # 工具函数
├── data/                      # 数据存储目录
├── requirements.txt           # Python 依赖
├── .env                       # 环境变量（本地配置）
└── .example.env               # 环境变量示例模板
```

## 配置说明

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| `APP_HOST` / `APP_PORT` | 服务监听地址和端口 | `0.0.0.0:5003` |
| `QWEN_API_KEY` | 通义千问 API Key | - |
| `QWEN_MODEL_ID` | 默认模型 | `qwen-turbo` |
| `MILVUS_URL` / `MILVUS_PORT` | Milvus 连接地址 | `localhost:19530` |
| `MILVUS_FLAG` | 是否启用 Milvus | `False` |
| `ELASTICSEARCH_URL` | ES 连接地址 | `https://localhost:9200` |
| `NEO4J_URI` | Neo4j 连接地址 | `bolt://localhost:7687` |
| `NEO4J_FLAG` | 是否启用 Neo4j | `False` |

## 测试

```bash
cd src
python test.py
```

## 许可证

MIT License
