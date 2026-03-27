# -*- coding: utf-8 -*-
"""
文件获取服务模块
提供多种方式获取文件：URL下载、本地路径复制、Base64解码
"""

import os
import re
import logging
import base64
import shutil
from pathlib import Path
from urllib.parse import urlparse, unquote

import requests

# 配置日志
logger = logging.getLogger(__name__)


def fetch_from_url(url: str, output_dir: str) -> str:
    """
    通过 HTTP 下载文件到 output_dir，返回保存的文件路径
    
    参数:
        url: 文件的下载链接
        output_dir: 文件保存目录
        
    返回:
        保存后的文件完整路径
        
    异常:
        requests.RequestException: 下载失败时抛出
        ValueError: URL 无效时抛出
    """
    if not url:
        raise ValueError("URL 不能为空")
    
    logger.info(f"开始从 URL 下载文件: {url}")
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    try:
        # 使用流式下载支持大文件
        with requests.get(url, stream=True, timeout=60) as response:
            response.raise_for_status()
            
            # 尝试从 Content-Disposition 获取文件名
            filename = _extract_filename_from_headers(response.headers)
            
            # 如果 headers 中没有文件名，从 URL 提取
            if not filename:
                filename = _extract_filename_from_url(url)
            
            # 如果仍然没有文件名，使用默认名称
            if not filename:
                filename = "downloaded_file"
                logger.warning(f"无法从 URL 或响应头提取文件名，使用默认名称: {filename}")
            
            # 构建完整保存路径
            file_path = os.path.join(output_dir, filename)
            
            # 处理文件名冲突
            file_path = _handle_filename_conflict(file_path)
            
            # 流式写入文件
            with open(file_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            logger.info(f"文件下载成功，保存至: {file_path}")
            return file_path
            
    except requests.RequestException as e:
        logger.error(f"下载文件失败: {url}, 错误: {str(e)}")
        raise


def fetch_from_path(file_path: str, output_dir: str) -> str:
    """
    从本地路径复制文件到 output_dir，返回保存的文件路径
    
    参数:
        file_path: 源文件路径
        output_dir: 文件保存目录
        
    返回:
        保存后的文件完整路径
        
    异常:
        FileNotFoundError: 源文件不存在时抛出
        ValueError: 路径无效时抛出
    """
    if not file_path:
        raise ValueError("文件路径不能为空")
    
    # 检查源文件是否存在
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"源文件不存在: {file_path}")
    
    if not os.path.isfile(file_path):
        raise ValueError(f"指定路径不是文件: {file_path}")
    
    logger.info(f"开始复制本地文件: {file_path}")
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    # 获取文件名
    filename = os.path.basename(file_path)
    dest_path = os.path.join(output_dir, filename)
    
    # 处理文件名冲突
    dest_path = _handle_filename_conflict(dest_path)
    
    # 使用 shutil.copy2 复制文件（保留元数据）
    shutil.copy2(file_path, dest_path)
    
    logger.info(f"文件复制成功，保存至: {dest_path}")
    return dest_path


def fetch_from_base64(data: str, filename: str, output_dir: str) -> str:
    """
    Base64 解码并保存文件到 output_dir，返回保存的文件路径
    
    参数:
        data: Base64 编码的文件数据
        filename: 要保存的文件名
        output_dir: 文件保存目录
        
    返回:
        保存后的文件完整路径
        
    异常:
        ValueError: 数据或文件名无效时抛出
        binascii.Error: Base64 解码失败时抛出
    """
    if not data:
        raise ValueError("Base64 数据不能为空")
    
    if not filename:
        raise ValueError("文件名不能为空")
    
    logger.info(f"开始解码 Base64 数据，目标文件名: {filename}")
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    # 处理可能包含的 data URI scheme 前缀
    # 例如: "data:application/vnd.ms-excel;base64,XXXXX"
    if ',' in data and data.startswith('data:'):
        data = data.split(',', 1)[1]
    
    # 移除可能的空白字符
    data = data.strip()
    
    try:
        # Base64 解码
        decoded_data = base64.b64decode(data)
    except Exception as e:
        logger.error(f"Base64 解码失败: {str(e)}")
        raise ValueError(f"Base64 解码失败: {str(e)}")
    
    # 构建完整保存路径
    file_path = os.path.join(output_dir, filename)
    
    # 处理文件名冲突
    file_path = _handle_filename_conflict(file_path)
    
    # 写入文件
    with open(file_path, 'wb') as f:
        f.write(decoded_data)
    
    logger.info(f"Base64 文件解码成功，保存至: {file_path}")
    return file_path


def get_file_type(file_path: str) -> str:
    """
    根据扩展名判断文件类型
    
    参数:
        file_path: 文件路径
        
    返回:
        文件类型: 'excel', 'csv' 或 'unknown'
    """
    if not file_path:
        return 'unknown'
    
    # 获取文件扩展名（转小写）
    ext = Path(file_path).suffix.lower()
    
    # Excel 文件扩展名
    if ext in ('.xlsx', '.xls'):
        return 'excel'
    
    # CSV 文件扩展名
    if ext == '.csv':
        return 'csv'
    
    return 'unknown'


def _extract_filename_from_headers(headers: dict) -> str:
    """
    从响应头的 Content-Disposition 中提取文件名
    
    参数:
        headers: HTTP 响应头
        
    返回:
        提取的文件名，如果无法提取则返回空字符串
    """
    content_disposition = headers.get('Content-Disposition', '')
    
    if not content_disposition:
        return ''
    
    # 尝试匹配 filename*= (RFC 5987 编码)
    match = re.search(r"filename\*=(?:utf-8''|UTF-8'')(.+?)(?:;|$)", content_disposition, re.IGNORECASE)
    if match:
        return unquote(match.group(1).strip())
    
    # 尝试匹配 filename="xxx" 或 filename=xxx
    match = re.search(r'filename[^;=\n]*=(["\']?)([^"\'\n;]+)\1', content_disposition, re.IGNORECASE)
    if match:
        return match.group(2).strip()
    
    return ''


def _extract_filename_from_url(url: str) -> str:
    """
    从 URL 中提取文件名
    
    参数:
        url: 文件下载 URL
        
    返回:
        提取的文件名，如果无法提取则返回空字符串
    """
    try:
        parsed = urlparse(url)
        path = unquote(parsed.path)
        
        # 获取路径最后一部分作为文件名
        filename = os.path.basename(path)
        
        # 确保文件名有效
        if filename and '.' in filename:
            return filename
        
        return ''
    except Exception:
        return ''


def _handle_filename_conflict(file_path: str) -> str:
    """
    处理文件名冲突，如果文件已存在则添加序号
    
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
            logger.info(f"文件名冲突，重命名为: {new_filename}")
            return new_path
        
        counter += 1
        
        # 防止无限循环
        if counter > 1000:
            raise ValueError(f"无法生成唯一文件名: {file_path}")
