# -*- coding: utf-8 -*-
"""
Excel/CSV 处理服务模块
提供 Excel 拆分为 CSV、CSV 处理、数据预览等功能
"""

import os
import re
import logging
from pathlib import Path
from typing import Optional

import pandas as pd

# 配置日志
logger = logging.getLogger(__name__)


def split_excel_to_csvs(excel_path: str, output_dir: str) -> list[dict]:
    """
    将 Excel 按 sheet 拆分为多个 CSV 文件
    
    参数:
        excel_path: Excel 文件路径
        output_dir: CSV 输出目录
        
    返回:
        包含每个 CSV 信息的列表，每个元素为:
        {"csv_path": str, "description": str(sheet名), "table_name": str(安全化的表名)}
        
    异常:
        FileNotFoundError: Excel 文件不存在时抛出
        ValueError: 文件格式不支持时抛出
    """
    if not excel_path:
        raise ValueError("Excel 文件路径不能为空")
    
    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Excel 文件不存在: {excel_path}")
    
    print("="*60)
    print(f"[Excel拆分] 开始拆分 Excel 文件: {excel_path}")
    print(f"[Excel拆分] 输出目录: {output_dir}")
    logger.info("="*60)
    logger.info(f"[Excel拆分] 开始拆分 Excel 文件: {excel_path}")
    logger.info(f"[Excel拆分] 输出目录: {output_dir}")
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    # 获取 Excel 文件基础名（不含扩展名）
    excel_basename = Path(excel_path).stem
    logger.info(f"[Excel拆分] 文件基础名: {excel_basename}")
    
    result = []
    
    try:
        # 使用 openpyxl 引擎读取所有 sheet
        logger.info(f"[Excel拆分] 正在读取 Excel 文件...")
        excel_file = pd.ExcelFile(excel_path, engine='openpyxl')
        sheet_names = excel_file.sheet_names
        
        logger.info(f"[Excel拆分] Excel 文件包含 {len(sheet_names)} 个 sheet")
        logger.info(f"[Excel拆分] Sheet 名称列表: {sheet_names}")
        print(f"[Excel拆分] Excel 文件包含 {len(sheet_names)} 个 sheet: {sheet_names}")
        
        for sheet_name in sheet_names:
            # 读取单个 sheet，先不设置列名
            df_raw = pd.read_excel(excel_file, sheet_name=sheet_name, header=None)
            
            # 跳过空的 Sheet
            if df_raw.empty or df_raw.shape[1] == 0:
                logger.warning(f"Sheet '{sheet_name}' 是空的，跳过")
                continue
            
            # 检测并处理多级表头
            logger.info(f"[Excel拆分] Sheet '{sheet_name}' 分析表头结构...")
            first_row = df_raw.iloc[0].astype(str).tolist()
            second_row = df_raw.iloc[1].astype(str).tolist() if len(df_raw) > 1 else []
            
            logger.info(f"[Excel拆分] Sheet '{sheet_name}' 第一行: {first_row[:5]}{'...' if len(first_row) > 5 else ''}")
            if second_row:
                logger.info(f"[Excel拆分] Sheet '{sheet_name}' 第二行: {second_row[:5]}{'...' if len(second_row) > 5 else ''}")
            print(f"[Excel拆分] 处理 Sheet '{sheet_name}'...")
            print(f"[Excel拆分]   第一行: {first_row[:3]}{'...' if len(first_row) > 3 else ''}")
            
            # 判断是否是特殊格式：第一行是重复标题，第二行是分组，第三行是列名
            header_row = 0
            if len(first_row) > 0:
                # 检查第一行是否所有值都相同（或者是 NaN）
                unique_vals = set([v for v in first_row if v != 'nan' and v != ''])
                if len(unique_vals) == 1 and len(first_row) > 5:
                    # 第一行是重复的标题，跳过
                    logger.info(f"[Excel拆分] Sheet '{sheet_name}' 检测到标题行（所有值相同）: {list(unique_vals)[0]}")
                    print(f"[Excel拆分]   检测到标题行: {list(unique_vals)[0][:50]}")
                    header_row = 1
                    
                    # 检查第二行是否是分组行（有重复值如"作业现场信息"）
                    if len(second_row) > 0:
                        # 如果第二行也有大量重复，则第三行才是列名
                        group_counts = {}
                        for val in second_row:
                            if val != 'nan' and val != '':
                                group_counts[val] = group_counts.get(val, 0) + 1
                        # 如果有重复的分组名称，则跳过第二行
                        if any(count > 2 for count in group_counts.values()):
                            logger.info(f"[Excel拆分] Sheet '{sheet_name}' 检测到分组行，跳过第二行")
                            header_row = 2
            
            logger.info(f"[Excel拆分] Sheet '{sheet_name}' 使用第 {header_row + 1} 行作为列名")
            print(f"[Excel拆分]   使用第 {header_row + 1} 行作为列名")
            
            # 重新读取，使用正确的行作为列名
            df = pd.read_excel(excel_file, sheet_name=sheet_name, header=header_row)
            
            # 获取列名列表
            columns = df.columns.tolist()
            
            # 跳过空的 Sheet（没有列）
            if len(columns) == 0:
                logger.warning(f"Sheet '{sheet_name}' 是空的（没有列），跳过")
                continue
            
            # 如果列名还是无效（如重复的描述文字），则生成默认列名
            col_strs = [str(c) for c in columns]
            unique_cols = set(col_strs)
            
            logger.info(f"[Excel拆分] Sheet '{sheet_name}' 原始列名: {columns[:10]}{'...' if len(columns) > 10 else ''}")
            print(f"[Excel拆分]   列名: {columns[:5]}{'...' if len(columns) > 5 else ''}")
            
            # 检查列名是否都相同或者是 NaN
            if len(unique_cols) == 1 or all('国网' in str(c) or 'nan' == str(c) for c in columns):
                logger.warning(f"[Excel拆分] Sheet '{sheet_name}' 列名无效，生成默认列名")
                columns = [f"col_{i+1}" for i in range(len(columns))]
                df.columns = columns
                logger.info(f"[Excel拆分] Sheet '{sheet_name}' 生成默认列名: {columns[:10]}{'...' if len(columns) > 10 else ''}")
            
            logger.info(f"[Excel拆分] Sheet '{sheet_name}' 最终包含 {len(columns)} 列")
            
            # 生成安全的表名
            table_name = sanitize_table_name(sheet_name)
            
            # 生成 CSV 文件名: excel基础名_sheet名.csv
            csv_filename = f"{excel_basename}_{table_name}.csv"
            csv_path = os.path.join(output_dir, csv_filename)
            
            # 处理文件名冲突
            csv_path = _handle_csv_filename_conflict(csv_path)
            
            # 保存为 CSV（UTF-8 编码）
            df.to_csv(csv_path, index=False, encoding='utf-8')
            
            logger.info(f"[Excel拆分] Sheet '{sheet_name}' 已导出为 CSV: {csv_path}")
            logger.info(f"[Excel拆分] Sheet '{sheet_name}' -> 表名: {table_name}, 列数: {len(columns)}, 数据行数: {len(df)}")
            print(f"[Excel拆分]   导出成功: {table_name} ({len(columns)}列, {len(df)}行)")
            
            result.append({
                "csv_path": csv_path,
                "description": sheet_name,
                "table_name": table_name
            })
        
        logger.info(f"[Excel拆分] Excel 拆分完成，共生成 {len(result)} 个 CSV 文件")
        logger.info("="*60)
        print(f"[Excel拆分] Excel 拆分完成，共生成 {len(result)} 个 CSV 文件")
        print("="*60)
        return result
        
    except Exception as e:
        logger.error(f"Excel 拆分失败: {str(e)}")
        raise


def process_single_csv(csv_path: str, output_dir: str, description: str = None) -> dict:
    """
    处理单个 CSV 文件（当上传的就是 CSV 时使用）
    
    参数:
        csv_path: 源 CSV 文件路径
        output_dir: 输出目录
        description: 文件描述，如果为空则使用文件名
        
    返回:
        {"csv_path": str, "description": str, "table_name": str}
        
    异常:
        FileNotFoundError: CSV 文件不存在时抛出
        ValueError: 文件格式不支持时抛出
    """
    if not csv_path:
        raise ValueError("CSV 文件路径不能为空")
    
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"CSV 文件不存在: {csv_path}")
    
    logger.info(f"开始处理 CSV 文件: {csv_path}")
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    # 获取文件名（不含扩展名）
    csv_basename = Path(csv_path).stem
    
    # 如果 description 为空，使用文件名作为描述
    if not description:
        description = csv_basename
    
    # 生成安全的表名
    table_name = sanitize_table_name(csv_basename)
    
    # 检查源文件是否已在目标目录中
    source_abs = os.path.abspath(csv_path)
    target_filename = f"{table_name}.csv"
    target_path = os.path.join(output_dir, target_filename)
    target_abs = os.path.abspath(target_path)
    
    if source_abs == target_abs:
        # 源文件已在目标位置，无需复制
        logger.info(f"CSV 文件已在目标目录: {target_path}")
    else:
        # 读取并重新保存（确保 UTF-8 编码）
        try:
            # 尝试自动检测编码
            df = pd.read_csv(csv_path, encoding='utf-8')
        except UnicodeDecodeError:
            # 如果 UTF-8 失败，尝试其他常见编码
            try:
                df = pd.read_csv(csv_path, encoding='gbk')
                logger.info("使用 GBK 编码读取 CSV 文件")
            except UnicodeDecodeError:
                df = pd.read_csv(csv_path, encoding='latin-1')
                logger.info("使用 Latin-1 编码读取 CSV 文件")
        
        # 处理文件名冲突
        target_path = _handle_csv_filename_conflict(target_path)
        
        # 保存为 UTF-8 编码的 CSV
        df.to_csv(target_path, index=False, encoding='utf-8')
        logger.info(f"CSV 文件处理完成，保存至: {target_path}")
    
    return {
        "csv_path": target_path,
        "description": description,
        "table_name": table_name
    }


def read_csv_preview(csv_path: str, rows: int = 10) -> dict:
    """
    读取 CSV 前 N 行用于 LLM 分析
    
    参数:
        csv_path: CSV 文件路径
        rows: 要读取的行数，默认 10 行
        
    返回:
        {
            "columns": [列名列表],
            "data": [[行数据]],
            "row_count": int(总行数)
        }
        
    异常:
        FileNotFoundError: CSV 文件不存在时抛出
        ValueError: 文件无法解析时抛出
    """
    if not csv_path:
        raise ValueError("CSV 文件路径不能为空")
    
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"CSV 文件不存在: {csv_path}")
    
    print("="*60)
    print(f"[CSV预览] 读取 CSV 预览: {csv_path}")
    print(f"[CSV预览] 计划读取行数: {rows}")
    logger.info("="*60)
    logger.info(f"[CSV预览] 读取 CSV 预览: {csv_path}")
    logger.info(f"[CSV预览] 计划读取行数: {rows}")
    
    try:
        # 尝试读取 CSV 文件
        logger.info(f"[CSV预览] 正在读取 CSV 文件...")
        try:
            df = pd.read_csv(csv_path, encoding='utf-8')
            logger.info(f"[CSV预览] 使用 UTF-8 编码读取成功")
        except UnicodeDecodeError:
            try:
                df = pd.read_csv(csv_path, encoding='gbk')
                logger.info(f"[CSV预览] 使用 GBK 编码读取成功")
            except UnicodeDecodeError:
                df = pd.read_csv(csv_path, encoding='latin-1')
                logger.info(f"[CSV预览] 使用 Latin-1 编码读取成功")
        
        # 获取总行数
        total_rows = len(df)
        
        # 获取列名
        columns = df.columns.tolist()
        
        # 获取前 N 行数据
        preview_df = df.head(rows)
        
        # 将数据转换为列表格式，处理 NaN 值
        data = preview_df.fillna('').values.tolist()
        
        # 将所有值转换为字符串（确保 JSON 序列化）
        data = [[str(cell) if cell != '' else '' for cell in row] for row in data]
        
        # 输出详细日志
        logger.info(f"[CSV预览] CSV 预览读取成功")
        logger.info(f"[CSV预览] 总行数: {total_rows}")
        logger.info(f"[CSV预览] 列数: {len(columns)}")
        logger.info(f"[CSV预览] 列名: {columns}")
        display_rows = min(5, len(data))
        logger.info(f"[CSV预览] 前 {display_rows} 行数据:")
        
        print(f"[CSV预览] 读取成功: {total_rows}行, {len(columns)}列")
        print(f"[CSV预览] 列名: {columns[:5]}{'...' if len(columns) > 5 else ''}")
        print(f"[CSV预览] 前 {display_rows} 行数据:")
        for i, row in enumerate(data[:display_rows], 1):
            # 截断过长的行内容
            row_str = str(row)
            if len(row_str) > 200:
                row_str = row_str[:197] + "..."
            logger.info(f"[CSV预览]   行 {i}: {row_str}")
            print(f"[CSV预览]   行 {i}: {row_str[:100]}{'...' if len(row_str) > 100 else ''}")
        
        return {
            "columns": columns,
            "data": data,
            "row_count": total_rows
        }
        
    except Exception as e:
        logger.error(f"读取 CSV 预览失败: {str(e)}")
        raise ValueError(f"无法解析 CSV 文件: {str(e)}")


def sanitize_table_name(name: str) -> str:
    """
    将 sheet 名或文件名转为安全的 SQLite 表名
    
    规则:
        1. 去除特殊字符（只保留字母、数字、下划线、中文）
        2. 空格转下划线
        3. 确保不以数字开头
        4. 转换为小写
        5. 限制长度
    
    参数:
        name: 原始名称
        
    返回:
        安全的表名
    """
    if not name:
        return "table_unnamed"
    
    # 去除首尾空白
    name = name.strip()
    
    # 空格转下划线
    name = name.replace(' ', '_')
    
    # 只保留字母、数字、下划线、中文字符
    # 移除其他特殊字符
    name = re.sub(r'[^\w\u4e00-\u9fff]', '', name)
    
    # 合并连续的下划线
    name = re.sub(r'_+', '_', name)
    
    # 去除首尾下划线
    name = name.strip('_')
    
    # 如果为空，使用默认名
    if not name:
        return "table_unnamed"
    
    # 如果以数字开头，添加前缀
    if name[0].isdigit():
        name = f"t_{name}"
    
    # 转换为小写
    name = name.lower()
    
    # 限制长度（SQLite 表名最长 64 字符）
    if len(name) > 60:
        name = name[:60]
    
    return name


def _handle_csv_filename_conflict(file_path: str) -> str:
    """
    处理 CSV 文件名冲突，如果文件已存在则添加序号
    
    参数:
        file_path: 原始文件路径
        
    返回:
        不冲突的文件路径
    """
    if not os.path.exists(file_path):
        return file_path
    
    # 分离目录、文件名和扩展名
    directory = os.path.dirname(file_path)
    filename = os.path.basename(file_path)
    name, ext = os.path.splitext(filename)
    
    # 尝试添加序号直到找到不冲突的文件名
    counter = 1
    while True:
        new_filename = f"{name}_{counter}{ext}"
        new_path = os.path.join(directory, new_filename)
        
        if not os.path.exists(new_path):
            logger.info(f"CSV 文件名冲突，重命名为: {new_filename}")
            return new_path
        
        counter += 1
        
        # 防止无限循环
        if counter > 1000:
            raise ValueError(f"无法生成唯一文件名: {file_path}")
