# -*- coding: utf-8 -*-
"""
Flask 应用主模块
使用工厂模式创建应用实例
"""

from flask import Flask, jsonify
from config import Config


def create_app() -> Flask:
    """
    应用工厂函数
    创建并配置 Flask 应用实例
    
    Returns:
        Flask: 配置好的 Flask 应用实例
    """
    app = Flask(__name__)
    
    # 配置 JSON 响应支持中文（禁用 ASCII 编码）
    app.config['JSON_AS_ASCII'] = False
    app.json.ensure_ascii = False
    
    # 注册蓝图
    from routes.knowledge_base import knowledge_base_bp
    app.register_blueprint(knowledge_base_bp, url_prefix='/api/knowledge-base')
    
    # 健康检查路由
    @app.route('/health', methods=['GET'])
    def health_check():
        """健康检查接口"""
        return jsonify({
            'status': 'healthy',
            'message': '服务运行正常'
        })
    
    # 全局错误处理
    @app.errorhandler(400)
    def bad_request(error):
        """处理 400 错误"""
        return jsonify({
            'error': 'Bad Request',
            'message': '请求参数错误'
        }), 400
    
    @app.errorhandler(404)
    def not_found(error):
        """处理 404 错误"""
        return jsonify({
            'error': 'Not Found',
            'message': '请求的资源不存在'
        }), 404
    
    @app.errorhandler(500)
    def internal_error(error):
        """处理 500 错误"""
        return jsonify({
            'error': 'Internal Server Error',
            'message': '服务器内部错误'
        }), 500
    
    return app


if __name__ == '__main__':
    app = create_app()
    app.run(host=Config.APP_HOST, port=Config.APP_PORT, debug=True)
