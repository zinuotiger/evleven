# WEB-PANEL-SPEC: Web 管理面板 UI 规格
> evleven | 版本: v1.0 | 日期: 2026-07-31

## 概述
Web面板提供四页面浏览器界面: Dashboard(仪表板)、Review Queue(审查队列)、Memory Explorer(记忆浏览器)、Entity Management(实体管理)。使用响应式设计(320px-2560px)，支持亮色/暗色主题。所有数据通过REST API获取，实时更新通过WebSocket推送。

## Page 1: Dashboard 仪表板

### 组件树
Dashboard页面由以下组件构成(从上到下):
- 系统健康指示器(HealthIndicator): 绿色/黄色/红色状态卡片，点击展开详细健康信息(DB/CLIP/Whisper/LLM状态)
- 指标行(MetricRow): 4个Key-Value卡片——总记忆数、总实体数、队列深度、活跃Agent数
- 记忆增长趋势图(GrowthChart): 近30天每日新增记忆的折线图(使用Canvas/SVG)
- 重要性分布(ImportancePie): 饼图显示confidence在[0-0.25]/[0.25-0.5]/[0.5-0.75]/[0.75-1.0]四个区间的分布
- 状态分布(StateBar): 柱状图显示HOT/WARM/COLD/EXPIRED/MERGED五种状态的记忆数
- 最近活动流(ActivityFeed): 最近20条操作的列表(含时间戳/操作类型/Agent/记忆预览)
- 队列健康(QueueWidget): 各优先级的待处理数+处理速率
- 学习管道状态(LearningStatus): L3/L4/L5最近运行时间和结果统计

### 交互流程
页面加载→GET /api/v1/stats获取初始数据→渲染所有组件→每30秒自动刷新(仅更新变化的数据，不重新渲染整个页面)→WebSocket接收stats.changed事件时立即增量更新。点击健康指示器→展开详细面板→调用/health获取各组件状态。点击活动流条目→跳转到Memory Explorer并定位到该记忆。

### 状态管理
前端使用简单的状态对象: {stats, health, activities, queue, learning}。30秒轮询GET /api/v1/stats更新stats和queue。WebSocket事件更新activities和learning。health通过独立GET /health获取(缓存60秒)。

## Page 2: Review Queue 审查队列

### 组件树
- 工具栏(Toolbar): 优先级过滤器(checkboxes: urgent/high/normal/low)、实体过滤器(dropdown)、重要性范围滑块、全选/批量操作按钮(Review All/Skip All/Defer All)
- 队列表(QueueTable): 可排序的表格。列: 优先级(色点)、记忆片段(前200字符)、实体名、重要性(迷你进度条)、衰减值(进度条)、逾期天数、入队时间、操作按钮(Review/Skip/Defer/Delete)
- 分页器(Paginator): 25/50/100条每页，页码导航
- 内联审查面板(ReviewPanel): 点击Review时展开——显示完整记忆内容+0-5评分+可选备注+提交按钮

### 交互流程
加载→GET /api/v1/queue获取所有待审查项→渲染表格。点击Review→展开ReviewPanel→显示完整记忆→用户评分→POST review结果→关闭面板→自动前进到下一条。Skip→标记跳过(不评分)。Defer→选择延期日期。批量操作→选中多行→点击批量按钮→一次API调用处理全部。

## Page 3: Memory Explorer 记忆浏览器

### 组件树
- 搜索栏(SearchBar): 全文搜索输入框(300ms防抖)+模态选择器(text/image/audio/code/all)
- 高级过滤器(FilterPanel): 重要性范围/衰减范围/日期范围/实体过滤/标签过滤/有链接toggle
- 排序器(SortDropdown): relevance/newest/oldest/importance/decay
- 视图切换(ViewToggle): grid/card/list三种视图
- 记忆网格/卡片/列表(MemoryGrid): 响应式布局(1-4列)。每卡片显示: 前150字符(可展开)、重要性徽章(色码)、衰减进度条、关联实体chips、标签chips、创建时间(相对时间)、操作按钮(Edit/Delete/Add to Queue/Link Entity)
- 详情浮层(DetailOverlay): 点击卡片打开——显示完整内容、所有元数据、关联实体和记忆、审计日志(最近10条)、审查历史。支持在线编辑(内容/标签/重要性)

### 交互流程
初始加载→GET /api/v1/memories(默认排序+分页)→渲染网格。搜索→输入300ms后自动发送GET搜索。过滤器变更→即时重新查询。点击卡片→GET /api/v1/memories/{id}获取完整数据→渲染DetailOverlay。编辑→PATCH更新→关闭overlay→刷新网格。

## Page 4: Entity Management 实体管理

### 组件树
- 左侧面板(EntitySidebar): 按类型分组的可折叠树形列表。支持搜索过滤、拖拽重排层级、右键菜单(Edit/Delete/Create Child/Link to Memory)、实体数徽章
- 右侧详情面板(EntityDetail): 实体名称(可编辑)、类型(dropdown)、描述(可编辑textarea)、元数据(JSON编辑器含语法校验)、父实体(可搜索选择)、子实体列表(含解除关联按钮)、关联记忆(分页列表含解除关联按钮)、关系图(可视化力导向图)、创建/修改时间、操作按钮(Save/Delete/Export)

### 交互流程
左侧树点击实体→GET /api/v1/entities/{name}→渲染右侧详情。拖拽树节点→PATCH更新parent_entity→刷新树。编辑字段→Save→PATCH更新。Delete→确认对话框→级联选项→DELETE。关系图→使用D3.js力导向布局渲染entity及其关联实体/记忆。

## 响应式设计
移动端(<768px): 单列布局——Dashboard卡片堆叠、Memory Explorer切换为list视图、Entity Management变为单面板(树在上，详情在下)。平板(768-1024px): 双列网格。桌面(>1024px): 3-4列网格。主题: 亮色模式(白底+深色文字，对比度≥4.5:1)，暗色模式(深灰底+浅色文字，对比度≥4.5:1)。
