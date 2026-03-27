# -*- coding: utf-8 -*-
"""
表格数据智能体模块
负责分析 CSV 数据，生成每列的描述和维度分类
"""

import logging
import time
from typing import Optional

from services.llm_service import get_llm_service, LLMService

# 配置日志
logger = logging.getLogger(__name__)


class ColumnAnalyzer:
    """
    表格数据智能体：阅读 CSV 数据前10行，生成每列的描述和维度分类
    
    维度类型说明:
    - entity: 实体（代表独立的对象或主体，如人名、公司名、产品名）
    - attribute: 属性（描述实体特征的信息，如类型、状态、级别）
    - metric: 指标（可量化的数值型度量，如金额、数量、比率）
    - time_dimension: 时间维度（表示时间的列，如日期、年份、月份）
    - spatial_dimension: 空间维度（表示地理位置的列，如城市、省份、地区）
    - other: 其他（不属于以上类型的列）
    """
    
    # 维度类型定义
    DIMENSION_TYPES = {
        "entity": "实体 - 代表独立的对象或主体，如人名、公司名、产品名、订单号、ID等",
        "attribute": "属性 - 描述实体特征的信息，如类型、状态、级别、分类等",
        "metric": "指标 - 可量化的数值型度量，如金额、数量、比率、百分比等",
        "time_dimension": "时间维度 - 表示时间的列，如日期、年份、月份、季度、时间戳等",
        "spatial_dimension": "空间维度 - 表示地理位置的列，如城市、省份、地区、国家、地址等",
        "other": "其他 - 不属于以上类型的列"
    }
    
    # 系统提示词
    SYSTEM_PROMPT = """你是一个专业的数据分析专家，擅长理解表格数据的结构和语义。
你的任务是分析 CSV 表格的每一列，为每列生成清晰准确的描述，并判断其维度类型。

## 重要提示：区分表描述和列描述

在分析之前，请先判断输入数据的结构：

1. **表级描述（Table Description）**：通常是第一行，描述整个表格的主题或来源
   - 例如："国网陕西电力违章信息档案库"、"2024年销售数据汇总表"
   - 这类描述应该被识别为表描述，而不是列名

2. **列级描述（Column Description）**：每一列的具体含义
   - 例如："订单编号"、"客户名称"、"销售金额"
   - 这是你需要分析并生成描述的对象

3. **数据行**：实际的数据记录
   - 例如："ORD001"、"张三"、"1299.00"

## 分析步骤

1. 首先识别哪一行是表描述（通常是重复的标题文字）
2. 然后识别真正的列名行
3. 最后分析每一列的数据含义

## 维度类型定义

| 类型 | 说明 | 示例 |
|------|------|------|
| entity | 实体 - 代表独立的对象或主体 | 人名、公司名、产品名、订单号、用户ID、商品编码 |
| attribute | 属性 - 描述实体特征的信息 | 类型、状态、级别、分类、性别、职位 |
| metric | 指标 - 可量化的数值型度量 | 金额、数量、比率、百分比、价格、评分 |
| time_dimension | 时间维度 - 表示时间的列 | 日期、年份、月份、季度、时间戳、创建时间 |
| spatial_dimension | 空间维度 - 表示地理位置 | 城市、省份、地区、国家、地址、邮编 |
| other | 其他 - 不属于以上类型 | 备注、描述、URL、图片路径等 |

## 输出要求

1. 必须返回严格的 JSON 数组格式
2. 数组中的每个对象必须包含三个字段: column_name, description, dimension_type
3. column_name 必须与原始列名完全一致（排除表描述行）
4. description 应简洁明了，说明该列存储的数据含义（15-50字）
5. dimension_type 必须是以下之一: entity, attribute, metric, time_dimension, spatial_dimension, other
6. 不要输出任何其他内容，只输出 JSON 数组"""

    # Few-shot 示例
    FEW_SHOT_EXAMPLE = """## 示例 1：标准表格（第一行就是列名）

### 输入表格（销售订单表）:

| 订单编号 | 客户名称 | 产品类型 | 销售金额 | 订单日期 | 配送城市 |
|---------|---------|---------|---------|---------|---------|
| ORD001 | 张三 | 电子产品 | 1299.00 | 2024-01-15 | 北京 |
| ORD002 | 李四 | 家用电器 | 2599.00 | 2024-01-16 | 上海 |
| ORD003 | 王五 | 服装鞋帽 | 399.00 | 2024-01-17 | 广州 |

### 输出:

```json
[
  {
    "column_name": "订单编号",
    "description": "订单的唯一标识符，用于识别和追踪每笔销售订单",
    "dimension_type": "entity"
  },
  {
    "column_name": "客户名称",
    "description": "下单客户的姓名，代表购买商品的个人或企业",
    "dimension_type": "entity"
  },
  {
    "column_name": "产品类型",
    "description": "商品所属的分类类别，用于区分不同种类的产品",
    "dimension_type": "attribute"
  },
  {
    "column_name": "销售金额",
    "description": "该笔订单的实际销售金额，单位为元",
    "dimension_type": "metric"
  },
  {
    "column_name": "订单日期",
    "description": "订单创建的日期，记录交易发生的时间",
    "dimension_type": "time_dimension"
  },
  {
    "column_name": "配送城市",
    "description": "商品配送的目标城市，表示收货地址所在地",
    "dimension_type": "spatial_dimension"
  }
]
```

## 示例 2：带表描述的表格（第一行是表描述，第二行是列名）

### 输入表格：

| 国网陕西电力违章信息档案库 | 国网陕西电力违章信息档案库 | 国网陕西电力违章信息档案库 | 国网陕西电力违章信息档案库 | 国网陕西电力违章信息档案库 |
|---------------------------|---------------------------|---------------------------|---------------------------|---------------------------|
| 序号 | 建管单位 | 施工单位 | 违章内容 | 检查时间 |
| 1 | 国网咸阳供电公司 | 陕西送变电公司 | 未佩戴安全帽 | 2025-01-14 |
| 2 | 国网陕西建设公司 | 陕西送变电公司 | 现场吸烟 | 2025-01-08 |

### 分析：
- **表描述**：第一行"国网陕西电力违章信息档案库"是表级描述，不是列名
- **列名**：第二行是真正的列名（序号、建管单位、施工单位、违章内容、检查时间）
- **数据**：第三行开始是实际数据

### 输出:

```json
[
  {
    "column_name": "序号",
    "description": "违章记录的顺序编号",
    "dimension_type": "other"
  },
  {
    "column_name": "建管单位",
    "description": "建设管理单位的名称",
    "dimension_type": "entity"
  },
  {
    "column_name": "施工单位",
    "description": "负责施工的单位名称",
    "dimension_type": "entity"
  },
  {
    "column_name": "违章内容",
    "description": "具体的违章行为描述",
    "dimension_type": "attribute"
  },
  {
    "column_name": "检查时间",
    "description": "违章检查发生的日期时间",
    "dimension_type": "time_dimension"
  }
]
```"""
    
    def __init__(self):
        """初始化列分析器，获取 LLM 服务实例"""
        self.llm_service: LLMService = get_llm_service()
        logger.info("ColumnAnalyzer 初始化完成")
    
    def analyze_columns(
        self, 
        csv_preview: dict, 
        table_description: str,
        max_retries: int = 2
    ) -> list[dict]:
        """
        分析 CSV 列，生成描述和维度分类
        
        参数:
            csv_preview: CSV 预览数据，格式为:
                {
                    "columns": ["列名1", "列名2", ...],
                    "data": [["值1", "值2", ...], ...],  # 最多10行
                    "row_count": int  # 总行数
                }
            table_description: 表的描述（来自 sheet 名或文件名）
            max_retries: 最大重试次数
        
        返回:
            list[dict]: 列分析结果列表，每个元素包含:
                - column_name: 原始列名
                - description: LLM 生成的列描述
                - dimension_type: 维度类型
        
        异常:
            ValueError: 当输入数据无效或 LLM 返回结果无法解析时抛出
            RuntimeError: 当 LLM 调用失败时抛出
        """
        start_time = time.time()
        
        print("="*60)
        print(f"[列分析] 开始分析表格列")
        print(f"[列分析] 表描述: {table_description}")
        logger.info("="*60)
        logger.info(f"[列分析] 开始分析表格列")
        logger.info(f"[列分析] 表描述: {table_description}")
        
        # 验证输入
        self._validate_input(csv_preview)
        
        columns = csv_preview.get("columns", [])
        data = csv_preview.get("data", [])
        row_count = csv_preview.get("row_count", len(data))
        
        logger.info(f"[列分析] 原始列数: {len(columns)}, 数据行数: {len(data)}, 总行数: {row_count}")
        logger.info(f"[列分析] 原始列名: {columns[:10]}{'...' if len(columns) > 10 else ''}")
        print(f"[列分析] 原始列数: {len(columns)}, 总行数: {row_count}")
        print(f"[列分析] 原始列名: {columns[:5]}{'...' if len(columns) > 5 else ''}")
        
        # 检测是否是带表描述的格式（第一行所有值相同）
        actual_columns = columns
        actual_data = data
        detected_table_desc = None
        
        if data and len(data) > 0:
            first_row = data[0]
            # 检查第一行是否所有值都相同（可能是表描述行）
            first_row_strs = [str(cell).strip() for cell in first_row]
            if len(set(first_row_strs)) == 1 and len(first_row) > 3:
                detected_table_desc = first_row_strs[0]
                logger.info(f"[列分析] 检测到表描述行: {detected_table_desc}")
                print(f"[列分析] 检测到表描述行: {detected_table_desc[:50]}")
                # 第二行可能是真正的列名
                if len(data) > 1:
                    actual_columns = data[1]
                    actual_data = data[2:] if len(data) > 2 else []
                    logger.info(f"[列分析] 使用第二行作为实际列名")
                    logger.info(f"[列分析] 实际列名: {actual_columns[:10]}{'...' if len(actual_columns) > 10 else ''}")
                    print(f"[列分析] 使用第二行作为实际列名: {actual_columns[:5]}{'...' if len(actual_columns) > 5 else ''}")
        
        logger.info(f"[列分析] 将分析 {len(actual_columns)} 列")
        print(f"[列分析] 将分析 {len(actual_columns)} 列")
        
        # 构建用户提示词（使用检测到的实际列名）
        user_prompt = self._build_user_prompt(columns, data, row_count, table_description)
        
        # 构建消息列表
        messages = [
            {"role": "system", "content": self.SYSTEM_PROMPT},
            {"role": "user", "content": self.FEW_SHOT_EXAMPLE + "\n\n---\n\n" + user_prompt}
        ]
        
        logger.info(f"[列分析] 构建的 prompt 长度: {len(user_prompt)} 字符")
        
        # 调用 LLM
        logger.info(f"[列分析] 正在调用 LLM 进行列分析...")
        print(f"[列分析] 正在调用 LLM 进行列分析...")
        try:
            result = self.llm_service.chat_completion_json(
                messages=messages,
                temperature=0.1,
                max_retries=max_retries
            )
        except Exception as e:
            logger.error(f"[列分析] LLM 调用失败: {str(e)}")
            raise
        
        logger.info(f"[列分析] LLM 返回结果，包含 {len(result) if isinstance(result, list) else 'N/A'} 个列")
        print(f"[列分析] LLM 返回结果，包含 {len(result) if isinstance(result, list) else 'N/A'} 个列")
        
        # 校验并处理结果（使用检测到的实际列名）
        result = self._validate_and_normalize_result(result, actual_columns)
        
        # 输出列描述信息
        logger.info(f"[列分析] 列分析结果:")
        print(f"[列分析] 列分析结果:")
        for i, col_info in enumerate(result, 1):
            col_name = col_info.get('column_name', '')
            col_desc = col_info.get('description', '')
            col_dim = col_info.get('dimension_type', '')
            logger.info(f"[列分析]   {i}. 列 '{col_name}': {col_desc} [{col_dim}]")
            print(f"[列分析]   {i}. '{col_name}': {col_desc[:40]}{'...' if len(col_desc) > 40 else ''} [{col_dim}]")
        
        elapsed_time = time.time() - start_time
        logger.info(f"[列分析] 列分析完成，耗时: {elapsed_time:.2f}s, 分析了 {len(result)} 列")
        logger.info("="*60)
        print(f"[列分析] 列分析完成，耗时: {elapsed_time:.2f}s, 分析了 {len(result)} 列")
        print("="*60)
        
        return result
    
    def _validate_input(self, csv_preview: dict) -> None:
        """
        验证输入数据的有效性
        
        参数:
            csv_preview: CSV 预览数据
        
        异常:
            ValueError: 当输入数据无效时抛出
        """
        if not isinstance(csv_preview, dict):
            raise ValueError("csv_preview 必须是字典类型")
        
        if "columns" not in csv_preview:
            raise ValueError("csv_preview 必须包含 'columns' 字段")
        
        columns = csv_preview.get("columns", [])
        if not columns or not isinstance(columns, list):
            raise ValueError("columns 必须是非空列表")
        
        data = csv_preview.get("data", [])
        if not isinstance(data, list):
            raise ValueError("data 必须是列表类型")
    
    def _build_user_prompt(
        self, 
        columns: list, 
        data: list, 
        row_count: int, 
        table_description: str
    ) -> str:
        """
        构建用户提示词
        
        参数:
            columns: 列名列表
            data: 数据行列表
            row_count: 总行数
            table_description: 表描述
        
        返回:
            str: 格式化的用户提示词
        """
        # 格式化表格数据为可读格式
        table_markdown = self._format_data_as_markdown_table(columns, data)
        
        # 检测第一行数据是否可能是表描述（所有值相同）
        table_level_description = None
        actual_columns = columns
        actual_data = data
        
        if data and len(data) > 0:
            first_row = data[0]
            # 检查第一行是否所有值都相同（可能是表描述行）
            if len(set(str(cell) for cell in first_row)) == 1 and len(first_row) > 3:
                table_level_description = first_row[0]
                # 第二行可能是真正的列名
                if len(data) > 1:
                    actual_columns = data[1]
                    actual_data = data[2:] if len(data) > 2 else []
        
        prompt = f"""## 请分析以下表格

### 表格信息
- **表名/描述**: {table_description}
- **列数**: {len(actual_columns)}
- **总行数**: {row_count}
- **预览行数**: {len(actual_data)}

### 重要提示

在分析之前，请先识别表格结构：
"""
        
        # 如果检测到表描述行，在提示词中明确说明
        if table_level_description:
            prompt += f"""
- **表级描述（Table Level）**: "{table_level_description}" - 这是描述整个表格的标题，不是列名
- **列名（Column Names）**: {actual_columns}
- **数据行（Data Rows）**: 从第三行开始是实际数据

**注意**：请使用 {actual_columns} 作为列名进行分析，忽略第一行的表描述。
"""
        else:
            prompt += f"""
- **列名（Column Names）**: {actual_columns}
- **数据行（Data Rows）**: 从第一行开始是实际数据
"""
        
        prompt += f"""
### 数据预览

{table_markdown}

### 任务

请分析上述表格的每一列，为每列生成:
1. **description**: 简洁明了的列描述（15-50字），说明该列存储什么数据
2. **dimension_type**: 从以下类型中选择一个最合适的: entity, attribute, metric, time_dimension, spatial_dimension, other

请直接返回 JSON 数组，不要输出任何其他内容。"""
        
        return prompt
    
    def _format_data_as_markdown_table(self, columns: list, data: list) -> str:
        """
        将数据格式化为 Markdown 表格
        
        参数:
            columns: 列名列表
            data: 数据行列表
        
        返回:
            str: Markdown 格式的表格
        """
        if not columns:
            return "（无数据）"
        
        # 计算每列的最大宽度（用于对齐）
        col_widths = []
        for i, col in enumerate(columns):
            max_width = len(str(col))
            for row in data:
                if i < len(row):
                    cell_value = str(row[i]) if row[i] is not None else ""
                    # 截断过长的内容
                    if len(cell_value) > 50:
                        cell_value = cell_value[:47] + "..."
                    max_width = max(max_width, len(cell_value))
            col_widths.append(min(max_width, 50))  # 最大宽度限制为50
        
        # 构建表头
        header_cells = []
        for i, col in enumerate(columns):
            cell = str(col)[:col_widths[i]].ljust(col_widths[i])
            header_cells.append(cell)
        header = "| " + " | ".join(header_cells) + " |"
        
        # 构建分隔行
        separator_cells = ["-" * w for w in col_widths]
        separator = "| " + " | ".join(separator_cells) + " |"
        
        # 构建数据行
        data_rows = []
        for row in data:
            row_cells = []
            for i, col in enumerate(columns):
                if i < len(row):
                    cell_value = str(row[i]) if row[i] is not None else ""
                    if len(cell_value) > col_widths[i]:
                        cell_value = cell_value[:col_widths[i] - 3] + "..."
                    cell = cell_value.ljust(col_widths[i])
                else:
                    cell = "".ljust(col_widths[i])
                row_cells.append(cell)
            data_rows.append("| " + " | ".join(row_cells) + " |")
        
        # 组合表格
        table_lines = [header, separator] + data_rows
        return "\n".join(table_lines)
    
    def _validate_and_normalize_result(
        self, 
        result: any, 
        expected_columns: list
    ) -> list[dict]:
        """
        校验并规范化 LLM 返回的结果
        
        参数:
            result: LLM 返回的解析后的 JSON
            expected_columns: 期望的列名列表
        
        返回:
            list[dict]: 规范化后的结果列表
        
        异常:
            ValueError: 当结果格式不符合预期时抛出
        """
        # 确保结果是列表
        if not isinstance(result, list):
            raise ValueError(f"LLM 返回结果应为数组，实际为: {type(result)}")
        
        # 构建结果映射，用于快速查找
        result_map = {}
        for item in result:
            if not isinstance(item, dict):
                logger.warning(f"结果项不是字典类型，跳过: {item}")
                continue
            
            column_name = item.get("column_name", "")
            if column_name:
                result_map[column_name] = item
        
        # 构建规范化的结果列表
        normalized_result = []
        valid_dimension_types = set(self.DIMENSION_TYPES.keys())
        
        for col in expected_columns:
            if col in result_map:
                item = result_map[col]
                
                # 获取并验证 dimension_type
                dimension_type = item.get("dimension_type", "other")
                if dimension_type not in valid_dimension_types:
                    logger.warning(f"列 '{col}' 的 dimension_type '{dimension_type}' 无效，使用 'other'")
                    dimension_type = "other"
                
                # 获取描述
                description = item.get("description", "")
                if not description:
                    description = f"数据列: {col}"
                    logger.warning(f"列 '{col}' 的 description 为空，使用默认值")
                
                normalized_result.append({
                    "column_name": col,
                    "description": description,
                    "dimension_type": dimension_type
                })
            else:
                # 列名不在 LLM 返回结果中，生成默认值
                logger.warning(f"LLM 未返回列 '{col}' 的分析结果，使用默认值")
                normalized_result.append({
                    "column_name": col,
                    "description": f"数据列: {col}",
                    "dimension_type": "other"
                })
        
        logger.info(f"结果校验完成，期望 {len(expected_columns)} 列，实际处理 {len(normalized_result)} 列")
        
        return normalized_result


# 模块级单例
_column_analyzer: Optional[ColumnAnalyzer] = None


def get_column_analyzer() -> ColumnAnalyzer:
    """
    获取 ColumnAnalyzer 单例实例
    
    返回:
        ColumnAnalyzer: 列分析器实例
    """
    global _column_analyzer
    if _column_analyzer is None:
        _column_analyzer = ColumnAnalyzer()
    return _column_analyzer
