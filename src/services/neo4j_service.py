# -*- coding: utf-8 -*-
"""
Neo4j 图谱存储服务模块
管理知识库的知识图谱，包括节点创建、关系建立和查询功能
"""

import logging
from typing import Optional

from neo4j import GraphDatabase
from neo4j.exceptions import ServiceUnavailable, AuthError

from config import Config

logger = logging.getLogger(__name__)


class Neo4jService:
    """Neo4j 图谱服务：管理知识库的知识图谱"""
    
    def __init__(self):
        """初始化 Neo4j 服务"""
        self._driver = None
        self._uri = Config.NEO4J_URI
        self._username = Config.NEO4J_USERNAME
        self._password = Config.NEO4J_PASSWORD
        logger.info(f"Neo4j 服务初始化，URI: {self._uri}")
    
    def _get_driver(self):
        """获取 Neo4j driver（懒初始化）"""
        if self._driver is None:
            try:
                self._driver = GraphDatabase.driver(
                    self._uri,
                    auth=(self._username, self._password)
                )
                logger.info("Neo4j driver 创建成功")
            except Exception as e:
                logger.error(f"Neo4j driver 创建失败: {str(e)}")
                raise
        return self._driver
    
    def close(self):
        """关闭连接"""
        if self._driver is not None:
            self._driver.close()
            self._driver = None
            logger.info("Neo4j 连接已关闭")
    
    def check_connection(self) -> bool:
        """检查 Neo4j 连接是否正常"""
        try:
            driver = self._get_driver()
            with driver.session() as session:
                session.run("RETURN 1")
            logger.info("Neo4j 连接检查通过")
            return True
        except ServiceUnavailable as e:
            logger.error(f"Neo4j 服务不可用: {str(e)}")
            return False
        except AuthError as e:
            logger.error(f"Neo4j 认证失败: {str(e)}")
            return False
        except Exception as e:
            logger.error(f"Neo4j 连接检查失败: {str(e)}")
            return False
    
    def init_constraints(self, knowledge_id: str) -> None:
        """
        创建唯一性约束
        - KnowledgeBase 节点的 kb_id 唯一
        - Table 节点的 (knowledge_id, name) 组合唯一
        - Subject 节点的 (knowledge_id, name) 组合唯一
        """
        driver = self._get_driver()
        
        constraints = [
            # KnowledgeBase 节点 kb_id 唯一
            """
            CREATE CONSTRAINT kb_id_unique IF NOT EXISTS
            FOR (kb:KnowledgeBase) REQUIRE kb.kb_id IS UNIQUE
            """,
            # Table 节点 (knowledge_id, name) 组合唯一
            """
            CREATE CONSTRAINT table_unique IF NOT EXISTS
            FOR (t:Table) REQUIRE (t.knowledge_id, t.name) IS UNIQUE
            """,
            # Subject 节点 (knowledge_id, name) 组合唯一
            """
            CREATE CONSTRAINT subject_unique IF NOT EXISTS
            FOR (s:Subject) REQUIRE (s.knowledge_id, s.name) IS UNIQUE
            """
        ]
        
        with driver.session() as session:
            for constraint in constraints:
                try:
                    session.run(constraint)
                except Exception as e:
                    # 约束已存在时会抛出异常，忽略
                    logger.debug(f"约束创建跳过（可能已存在）: {str(e)}")
        
        logger.info(f"知识库 {knowledge_id} 的约束初始化完成")
    
    def create_knowledge_base_node(self, knowledge_id: str) -> None:
        """创建 KnowledgeBase 节点"""
        driver = self._get_driver()
        
        cypher = """
        MERGE (kb:KnowledgeBase {kb_id: $knowledge_id})
        ON CREATE SET kb.created_at = datetime()
        ON MATCH SET kb.updated_at = datetime()
        """
        
        with driver.session() as session:
            session.run(cypher, knowledge_id=knowledge_id)
        
        logger.info(f"KnowledgeBase 节点创建/更新: {knowledge_id}")
    
    def create_table_node(self, knowledge_id: str, table_name: str,
                          table_description: str) -> None:
        """
        创建 Table 节点并关联到 KnowledgeBase
        关系: KnowledgeBase -[HAS_TABLE]-> Table
        """
        driver = self._get_driver()
        
        cypher = """
        MATCH (kb:KnowledgeBase {kb_id: $knowledge_id})
        MERGE (t:Table {knowledge_id: $knowledge_id, name: $table_name})
        ON CREATE SET t.description = $table_description, t.created_at = datetime()
        ON MATCH SET t.description = $table_description, t.updated_at = datetime()
        MERGE (kb)-[:HAS_TABLE]->(t)
        """
        
        with driver.session() as session:
            session.run(
                cypher,
                knowledge_id=knowledge_id,
                table_name=table_name,
                table_description=table_description
            )
        
        logger.debug(f"Table 节点创建: {table_name}")
    
    def create_column_node(self, knowledge_id: str, table_name: str,
                           column_name: str, description: str,
                           dimension_type: str) -> None:
        """
        创建 Column 节点并关联到 Table
        关系: Table -[HAS_COLUMN]-> Column
        
        参数:
            knowledge_id: 知识库 ID
            table_name: 表名
            column_name: 列名
            description: 列描述
            dimension_type: 维度类型（attribute, metric, time, spatial, other）
        """
        driver = self._get_driver()
        
        cypher = """
        MATCH (t:Table {knowledge_id: $knowledge_id, name: $table_name})
        MERGE (c:Column {knowledge_id: $knowledge_id, table_name: $table_name, name: $column_name})
        ON CREATE SET c.description = $description, c.dimension_type = $dimension_type, c.created_at = datetime()
        ON MATCH SET c.description = $description, c.dimension_type = $dimension_type, c.updated_at = datetime()
        MERGE (t)-[:HAS_COLUMN]->(c)
        """
        
        with driver.session() as session:
            session.run(
                cypher,
                knowledge_id=knowledge_id,
                table_name=table_name,
                column_name=column_name,
                description=description,
                dimension_type=dimension_type
            )
        
        logger.debug(f"Column 节点创建: {table_name}.{column_name}")
    
    def create_subject_node(self, knowledge_id: str, subject_name: str,
                            description: str = "") -> None:
        """
        创建 Subject（主体实体）节点
        使用 MERGE 确保幂等性
        """
        driver = self._get_driver()
        
        cypher = """
        MERGE (s:Subject {knowledge_id: $knowledge_id, name: $subject_name})
        ON CREATE SET s.description = $description, s.created_at = datetime()
        ON MATCH SET s.description = $description, s.updated_at = datetime()
        """
        
        with driver.session() as session:
            session.run(
                cypher,
                knowledge_id=knowledge_id,
                subject_name=subject_name,
                description=description
            )
        
        logger.debug(f"Subject 节点创建: {subject_name}")
    
    def link_table_to_subject(self, knowledge_id: str, table_name: str,
                              subject_name: str) -> None:
        """
        建立 Table -[ABOUT_SUBJECT]-> Subject 关系
        （表示这个表是关于某个主体的数据）
        """
        driver = self._get_driver()
        
        cypher = """
        MATCH (t:Table {knowledge_id: $knowledge_id, name: $table_name})
        MATCH (s:Subject {knowledge_id: $knowledge_id, name: $subject_name})
        MERGE (t)-[:ABOUT_SUBJECT]->(s)
        """
        
        with driver.session() as session:
            session.run(
                cypher,
                knowledge_id=knowledge_id,
                table_name=table_name,
                subject_name=subject_name
            )
        
        logger.debug(f"建立关系: {table_name} -[ABOUT_SUBJECT]-> {subject_name}")
    
    def link_subjects(self, knowledge_id: str, from_subject: str,
                      to_subject: str, relation_type: str,
                      description: str = "") -> None:
        """
        建立 Subject -[RELATED_TO]-> Subject 关系
        （跨表的主体关联）
        """
        driver = self._get_driver()
        
        cypher = """
        MATCH (s1:Subject {knowledge_id: $knowledge_id, name: $from_subject})
        MATCH (s2:Subject {knowledge_id: $knowledge_id, name: $to_subject})
        MERGE (s1)-[r:RELATED_TO]->(s2)
        ON CREATE SET r.relation_type = $relation_type, r.description = $description, r.created_at = datetime()
        ON MATCH SET r.relation_type = $relation_type, r.description = $description, r.updated_at = datetime()
        """
        
        with driver.session() as session:
            session.run(
                cypher,
                knowledge_id=knowledge_id,
                from_subject=from_subject,
                to_subject=to_subject,
                relation_type=relation_type,
                description=description
            )
        
        logger.debug(f"建立关系: {from_subject} -[RELATED_TO:{relation_type}]-> {to_subject}")
    
    def create_graph(self, knowledge_id: str, tables_analysis: list[dict],
                     cross_table_relations: list[dict] = None) -> None:
        """
        批量创建知识图谱
        
        参数:
            knowledge_id: 知识库 ID
            tables_analysis: 每个表的语义分析结果列表
            cross_table_relations: 跨表关系列表
        
        流程:
        1. 初始化约束
        2. 创建 KnowledgeBase 节点
        3. 对每个表:
           - 创建 Table 节点 + HAS_TABLE 关系
           - 创建 Column 节点 + HAS_COLUMN 关系
           - 创建 Subject 节点 + ABOUT_SUBJECT 关系
        4. 如果有跨表关系，创建 RELATED_TO 关系
        """
        logger.info(f"开始创建知识图谱，知识库: {knowledge_id}，表数量: {len(tables_analysis)}")
        
        # 1. 初始化约束
        try:
            self.init_constraints(knowledge_id)
        except Exception as e:
            logger.warning(f"约束初始化失败（继续执行）: {str(e)}")
        
        # 2. 创建 KnowledgeBase 节点
        self.create_knowledge_base_node(knowledge_id)
        
        # 3. 处理每个表的分析结果
        for table_analysis in tables_analysis:
            self._process_table_analysis(knowledge_id, table_analysis)
        
        # 4. 处理跨表关系
        if cross_table_relations:
            self._process_cross_table_relations(knowledge_id, cross_table_relations)
        
        logger.info(f"知识图谱创建完成，知识库: {knowledge_id}")
    
    def _process_table_analysis(self, knowledge_id: str, analysis: dict) -> None:
        """处理单个表的语义分析结果"""
        table_name = analysis.get('table_name', '')
        table_description = analysis.get('table_description', '')
        
        if not table_name:
            logger.warning("表分析结果缺少 table_name，跳过")
            return
        
        # 创建 Table 节点
        self.create_table_node(knowledge_id, table_name, table_description)
        
        # 创建 Subject 节点并建立关系
        subjects = analysis.get('subjects', [])
        for subject in subjects:
            subject_name = subject.get('name', '')
            subject_desc = subject.get('description', '')
            if subject_name:
                self.create_subject_node(knowledge_id, subject_name, subject_desc)
                self.link_table_to_subject(knowledge_id, table_name, subject_name)
        
        # 创建属性列节点
        for attr in analysis.get('attributes', []):
            col_name = attr.get('column_name', '')
            col_desc = attr.get('description', '')
            if col_name:
                self.create_column_node(knowledge_id, table_name, col_name, col_desc, 'attribute')
        
        # 创建指标列节点
        for metric in analysis.get('metrics', []):
            col_name = metric.get('column_name', '')
            col_desc = metric.get('description', '')
            if col_name:
                self.create_column_node(knowledge_id, table_name, col_name, col_desc, 'metric')
        
        # 创建时间维度列节点
        for time_dim in analysis.get('time_dimensions', []):
            col_name = time_dim.get('column_name', '')
            col_desc = time_dim.get('description', '')
            if col_name:
                self.create_column_node(knowledge_id, table_name, col_name, col_desc, 'time')
        
        # 创建空间维度列节点
        for spatial_dim in analysis.get('spatial_dimensions', []):
            col_name = spatial_dim.get('column_name', '')
            col_desc = spatial_dim.get('description', '')
            if col_name:
                self.create_column_node(knowledge_id, table_name, col_name, col_desc, 'spatial')
        
        # 处理表内主体关系
        for rel in analysis.get('relationships', []):
            from_subj = rel.get('from_subject', '')
            to_subj = rel.get('to_subject', '')
            rel_type = rel.get('relation_type', 'related')
            rel_desc = rel.get('description', '')
            if from_subj and to_subj:
                self.link_subjects(knowledge_id, from_subj, to_subj, rel_type, rel_desc)
        
        logger.info(f"表 {table_name} 的图谱节点创建完成")
    
    def _process_cross_table_relations(self, knowledge_id: str, 
                                       relations: list[dict]) -> None:
        """处理跨表关系"""
        for rel in relations:
            shared_subject = rel.get('shared_subject', '')
            from_table = rel.get('from_table', '')
            to_table = rel.get('to_table', '')
            rel_desc = rel.get('relation_description', '')
            
            # 如果有共享主体，建立表与主体的关系
            if shared_subject:
                # 确保 Subject 节点存在
                self.create_subject_node(knowledge_id, shared_subject, f"跨表共享主体: {from_table}, {to_table}")
                
                # 建立两个表与共享主体的关系
                if from_table:
                    self.link_table_to_subject(knowledge_id, from_table, shared_subject)
                if to_table:
                    self.link_table_to_subject(knowledge_id, to_table, shared_subject)
        
        logger.info(f"跨表关系处理完成，关系数量: {len(relations)}")
    
    def query_tables_by_subject(self, knowledge_id: str, subject_name: str) -> list[dict]:
        """
        通过主体查询关联的所有表
        
        返回: [{"table_name": str, "table_description": str}]
        """
        driver = self._get_driver()
        
        cypher = """
        MATCH (s:Subject {name: $subject_name, knowledge_id: $knowledge_id})
              <-[:ABOUT_SUBJECT]-(t:Table)
        RETURN t.name AS table_name, t.description AS table_description
        """
        
        results = []
        with driver.session() as session:
            result = session.run(
                cypher,
                knowledge_id=knowledge_id,
                subject_name=subject_name
            )
            for record in result:
                results.append({
                    "table_name": record["table_name"],
                    "table_description": record["table_description"]
                })
        
        logger.info(f"通过主体 {subject_name} 查询到 {len(results)} 张关联表")
        return results
    
    def query_subject_relations(self, knowledge_id: str, subject_name: str) -> list[dict]:
        """
        查询主体的关联主体及关系
        
        返回: [{"related_subject": str, "relation_type": str, "tables": [str]}]
        """
        driver = self._get_driver()
        
        cypher = """
        MATCH (s1:Subject {name: $subject_name, knowledge_id: $knowledge_id})
              -[r:RELATED_TO]-(s2:Subject)
        OPTIONAL MATCH (s2)<-[:ABOUT_SUBJECT]-(t:Table)
        RETURN s2.name AS related_subject, 
               r.relation_type AS relation_type,
               COLLECT(DISTINCT t.name) AS tables
        """
        
        results = []
        with driver.session() as session:
            result = session.run(
                cypher,
                knowledge_id=knowledge_id,
                subject_name=subject_name
            )
            for record in result:
                results.append({
                    "related_subject": record["related_subject"],
                    "relation_type": record["relation_type"],
                    "tables": [t for t in record["tables"] if t is not None]
                })
        
        logger.info(f"主体 {subject_name} 有 {len(results)} 个关联主体")
        return results
    
    def delete_knowledge_base_graph(self, knowledge_id: str) -> None:
        """
        删除指定知识库的所有图谱数据
        
        参数:
            knowledge_id: 知识库 ID
        """
        driver = self._get_driver()
        
        # 删除所有相关节点和关系
        cypher = """
        MATCH (n {knowledge_id: $knowledge_id})
        DETACH DELETE n
        """
        
        with driver.session() as session:
            session.run(cypher, knowledge_id=knowledge_id)
        
        # 删除 KnowledgeBase 节点
        cypher_kb = """
        MATCH (kb:KnowledgeBase {kb_id: $knowledge_id})
        DETACH DELETE kb
        """
        
        with driver.session() as session:
            session.run(cypher_kb, knowledge_id=knowledge_id)
        
        logger.info(f"知识库 {knowledge_id} 的图谱数据已删除")
    
    def get_graph_statistics(self, knowledge_id: str) -> dict:
        """
        获取知识库图谱的统计信息
        
        返回:
            {
                "table_count": int,
                "subject_count": int,
                "column_count": int,
                "relationship_count": int
            }
        """
        driver = self._get_driver()
        
        cypher = """
        MATCH (kb:KnowledgeBase {kb_id: $knowledge_id})
        OPTIONAL MATCH (kb)-[:HAS_TABLE]->(t:Table)
        OPTIONAL MATCH (t)-[:HAS_COLUMN]->(c:Column)
        OPTIONAL MATCH (t)-[:ABOUT_SUBJECT]->(s:Subject)
        OPTIONAL MATCH (s)-[r:RELATED_TO]->()
        RETURN COUNT(DISTINCT t) AS table_count,
               COUNT(DISTINCT s) AS subject_count,
               COUNT(DISTINCT c) AS column_count,
               COUNT(DISTINCT r) AS relationship_count
        """
        
        with driver.session() as session:
            result = session.run(cypher, knowledge_id=knowledge_id)
            record = result.single()
            
            if record:
                stats = {
                    "table_count": record["table_count"],
                    "subject_count": record["subject_count"],
                    "column_count": record["column_count"],
                    "relationship_count": record["relationship_count"]
                }
            else:
                stats = {
                    "table_count": 0,
                    "subject_count": 0,
                    "column_count": 0,
                    "relationship_count": 0
                }
        
        logger.info(f"知识库 {knowledge_id} 图谱统计: {stats}")
        return stats


# 模块级单例
_neo4j_service: Optional[Neo4jService] = None


def get_neo4j_service() -> Neo4jService:
    """获取 Neo4j 服务单例"""
    global _neo4j_service
    if _neo4j_service is None:
        _neo4j_service = Neo4jService()
    return _neo4j_service
