# API 接口文档

## 基础信息

- **基础 URL**: `/api/knowledge-base`
- **内容类型**: `application/json`
- **编码**: UTF-8

---

## 1. 健康检查

### 1.1 服务健康检查

**接口**: `GET /health`

**描述**: 检查服务是否正常运行

**响应示例**:
```json
{
    "status": "healthy",
    "message": "服务运行正常"
}
```

### 1.2 知识库服务健康检查

**接口**: `GET /api/knowledge-base/ping`

**描述**: 验证知识库服务是否正常运行

**响应示例**:
```json
{
    "message": "pong"
}
```

---

## 2. 知识库管理

### 2.1 创建知识库

**接口**: `POST /api/knowledge-base`

**描述**: 创建知识库，支持上传 Excel 或 CSV 文件，系统会自动进行列分析、向量化存储、语义分析等处理

**请求参数**:

| 参数名 | 类型 | 必填 | 描述 |
|--------|------|------|------|
| id | string | 是 | 知识库唯一标识，只允许字母、数字、下划线、短横线 |
| upload_type | string | 是 | 上传类型: `url` \| `path` \| `base64` |
| file_url | string | 条件 | upload_type=url 时必填，文件URL |
| file_path | string | 条件 | upload_type=path 时必填，文件路径 |
| file_data | string | 条件 | upload_type=base64 时必填，Base64编码的文件数据 |
| file_name | string | 条件 | upload_type=base64 时必填，文件名 |

**请求示例 (URL 方式)**:
```json
{
    "id": "sales_data_2024",
    "upload_type": "url",
    "file_url": "https://example.com/data.xlsx"
}
```

**请求示例 (本地路径方式)**:
```json
{
    "id": "sales_data_2024",
    "upload_type": "path",
    "file_path": "/data/sales.xlsx"
}
```

**请求示例 (Base64 方式)**:
```json
{
    "id": "sales_data_2024",
    "upload_type": "base64",
    "file_data": "UEsDBBQAAAAIA...",
    "file_name": "sales.xlsx"
}
```

**成功响应 (200)**:
```json
{
    "code": 200,
    "message": "知识库创建成功",
    "data": {
        "id": "sales_data_2024",
        "tables": [
            {
                "table_name": "Sheet1",
                "description": "销售数据表",
                "row_count": 1000,
                "column_count": 8
            }
        ],
        "total_tables": 1,
        "status": "completed"
    }
}
```

**错误响应**:

| 状态码 | 错误场景 | 响应示例 |
|--------|----------|----------|
| 400 | 缺少必填参数 | `{"code": 400, "error": "缺少唯一标识 id"}` |
| 400 | id 格式不合法 | `{"code": 400, "error": "id 格式不合法，只允许字母、数字、下划线、短横线"}` |
| 400 | upload_type 无效 | `{"code": 400, "error": "upload_type 必须是以下之一: url, path, base64"}` |
| 400 | 缺少对应上传参数 | `{"code": 400, "error": "upload_type=url 时必须提供 file_url"}` |
| 400 | 文件不存在 | `{"code": 400, "error": "文件不存在: ..."}` |
| 400 | 不支持的文件格式 | `{"code": 400, "error": "不支持的文件格式，仅支持 Excel (.xlsx, .xls) 和 CSV (.csv)"}` |
| 500 | 服务器内部错误 | `{"code": 500, "error": "服务器内部错误: ..."}` |

---

## 3. 知识库查询

### 3.1 自然语言查询

**接口**: `POST /api/knowledge-base/query`

**描述**: 使用自然语言查询知识库，系统自动生成 SQL 并执行

**请求参数**:

| 参数名 | 类型 | 必填 | 描述 |
|--------|------|------|------|
| id | string | 是 | 知识库唯一标识 |
| question | string | 是 | 自然语言查询问题 |

**请求示例**:
```json
{
    "id": "sales_data_2024",
    "question": "查询2024年第一季度的销售额"
}
```

**成功响应 (200)**:
```json
{
    "code": 200,
    "message": "查询成功",
    "data": {
        "sql": "SELECT SUM(sales_amount) FROM Sheet1 WHERE year=2024 AND quarter='Q1'",
        "sql_type": "SELECT",
        "execution_result": {
            "columns": ["SUM(sales_amount)"],
            "data": [[1500000]],
            "row_count": 1
        },
        "satisfaction_score": 0.95,
        "satisfaction_reason": "SQL 语法正确，逻辑符合查询意图",
        "columns_with_description": ["销售额总和"],
        "columns_with_table_prefix": ["Sheet1.SUM(sales_amount)"],
        "logical_calculations": null,
        "tables_used": ["Sheet1"]
    }
}
```

**错误响应**:

| 状态码 | 错误场景 | 响应示例 |
|--------|----------|----------|
| 400 | 缺少必填参数 | `{"code": 400, "error": "缺少必填参数 id"}` |
| 400 | id 格式不合法 | `{"code": 400, "error": "id 格式不合法，只允许字母、数字、下划线、短横线"}` |
| 400 | question 为空 | `{"code": 400, "error": "question 不能为空"}` |
| 404 | 知识库不存在 | `{"code": 404, "error": "资源不存在"}` |
| 500 | 服务器内部错误 | `{"code": 500, "error": "服务器内部错误: ..."}` |

---

## 4. 全局错误处理

### 4.1 错误响应格式

当发生错误时，API 会返回统一的错误响应格式：

```json
{
    "code": 400,
    "error": "错误描述信息"
}
```

### 4.2 HTTP 状态码

| 状态码 | 描述 |
|--------|------|
| 200 | 请求成功 |
| 400 | 请求参数错误 |
| 404 | 请求的资源不存在 |
| 500 | 服务器内部错误 |

### 4.3 全局错误响应示例

**400 Bad Request**:
```json
{
    "error": "Bad Request",
    "message": "请求参数错误"
}
```

**404 Not Found**:
```json
{
    "error": "Not Found",
    "message": "请求的资源不存在"
}
```

**500 Internal Server Error**:
```json
{
    "error": "Internal Server Error",
    "message": "服务器内部错误"
}
```

---

## 5. 支持的数据格式

### 5.1 支持的文件类型

- **Excel**: `.xlsx`, `.xls`
- **CSV**: `.csv`

### 5.2 ID 格式规范

知识库 ID 只允许以下字符：
- 字母 (a-z, A-Z)
- 数字 (0-9)
- 下划线 (_)
- 短横线 (-)

---

## 6. 知识库创建流程

创建知识库时，系统会执行以下步骤：

1. **参数校验** - 验证请求参数合法性
2. **获取文件** - 根据 upload_type 获取文件
3. **处理文件** - 将 Excel/CSV 转换为标准格式
4. **创建 SQLite 数据库** - 初始化数据存储
5. **初始化服务** - Milvus、Elasticsearch、Neo4j 等（根据配置）
6. **循环处理每个表**:
   - 读取预览数据
   - LLM 分析列描述
   - 创建表并导入数据
   - 生成 Schema
   - 向量化存储 (Milvus)
   - 存入 Elasticsearch
   - 语义分析 (Neo4j)
7. **跨表关系分析** - 识别表之间的关系
8. **构建 Neo4j 图谱** - 存储语义关系
9. **返回结果** - 返回创建成功的知识库信息
