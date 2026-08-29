# evleven — 知识库管理 (KBM.md)
> 版本: v1.0 | 日期: 2026-07-31

## 知识图谱构建

evleven 的知识图谱构建分为两个层次。第一层——实体关系图，通过 entity_create 和 entity_link 手动构建，或者通过 LLM 从记忆中自动提取实体和关系。第二层——概念网络，通过 L4 概念抽取自动发现的高层次概念节点及其关联的记忆。

## 实体管理

实体类型分类——person（个人用户）、organization（组织/团队）、project（项目）、concept（抽象概念）、document（文档）、location（位置）、event（事件）、custom（自定义）。实体可形成层级——最多 10 层嵌套。实体间关系类型——related_to（一般关联）、parent_of/child_of（层级关系）、depends_on（依赖）、produces/consumes（生产消费）、references（引用）。

## 概念节点生命周期

发现——L4 扫描发现聚类后自动创建。关联——概念节点与源记忆保持引用关系。更新——后续 L4 扫描如果发现同一聚类的概念发生变化，更新概念节点的描述。过期——如果概念节点的源记忆全部被遗忘（EXPIRED/DELETED），概念节点标记为 stale。

## 知识检索

通过 entity_resource 浏览实体图——从任一实体出发，遍历其关系和层级。通过 concept_nodes 表查询概念——获取概念下的所有记忆。通过知识图谱 URI 联合查询——entity://{name}/graph 返回该实体的邻域子图。

## 知识导出

实体图导出为 DOT 格式——可用 Graphviz 渲染为可视化图像。概念网络导出为 JSON——节点为概念，边为相似度。记忆导出为 JSON Lines——包含所有元数据和关联信息。
