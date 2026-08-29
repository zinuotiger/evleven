# INTEGRATION-TEST-SCENARIOS: 集成测试详细场景
> evleven | 版本: v1.0 | 日期: 2026-07-31 | 25+ 场景

## SC-01: 文本记忆完整生命周期
前置条件: DB已初始化，entity_id="agent_01"已创建。
步骤: ①create_text_memory(content="用户偏好pytest", confidence=0.8)→验证返回UUID+state=HOT ②read_memory(UUID)→验证内容一致 ③update_memory(tags=["testing","python"])→验证tags已更新 ④search_memory("pytest")→验证可检索到 ⑤forget(permanent=False)→验证state=EXPIRED ⑥forget(permanent=True)→验证物理删除。
预期: 每步按序成功，无异常。6步总耗时<200ms。

## SC-02: 图像记忆创建与跨模态检索
前置条件: CLIP模型已加载，测试图片test_arch.png(512×384 PNG，架构图)已准备。
步骤: ①create_image_memory(content="微服务架构图", image_path="test_arch.png", entity_id="agent_01")→验证返回UUID+image_type=diagram ②search_cross_modal(query="架构", modalities="image")→验证返回该图片 ③search_cross_modal(query="架构", modalities="all")→验证同时返回文本和图像结果 ④read_memory→验证含CLIP向量元数据。
预期: 跨模态检索正确返回图像结果，融合排序中相关图像排前。图像编码延迟<100ms。

## SC-03: 音频记忆创建与转录检索
前置条件: Whisper模型已加载，测试音频test_meeting.wav(5秒,16kHz,中文语音)已准备。
步骤: ①create_audio_memory(content="项目会议", audio_path="test_meeting.wav", entity_id="agent_01")→验证转录成功 ②验证transcript字段非空且包含中文文本 ③search_memory(query="会议")→验证transcript文本可被FTS5检索 ④read_audio_memory→验证含音频元数据(duration/sample_rate/language)。
预期: 转录置信度>0.5(清晰语音)，language="zh"。

## SC-04: 代码记忆创建与AST检索
前置条件: tree-sitter已初始化。
步骤: ①create_code_memory(content="def calculate(x,y): return x+y", language="python", entity_id="agent_01")→验证成功 ②验证function_signatures包含"calculate(x,y)" ③search_memory("calculate")→验证文本检索命中 ④search_code_memory→验证AST结构检索返回相似结构代码。
预期: AST解析正确提取函数签名，结构向量与同名不同实现的函数区分。

## SC-05: 多实体隔离验证
步骤: ①agent_A create 3条记忆 ②agent_B search→验证返回空 ③agent_A发起共享(share memory_id给agent_B) ④agent_B search→验证现在可读取 ⑤agent_B update尝试修改→验证被拒绝(只读共享)。
预期: 默认隔离→显式共享→只读访问。无数据泄露。

## SC-06: L3整合端到端
前置条件: scan_counter=99, l3_threshold=5。
步骤: ①连续create 100条语义记忆(含5组相似内容，每组5-15条) ②第100条写入后验证scan_counter被重置 ③查询MERGED记忆→验证每组产生1条合并摘要 ④验证原记忆state=WARM。
预期: L3自动触发，LLM合并摘要正确，整个过程<10s。

## SC-07: L4概念抽取端到端
前置条件: 30条相似向量的语义记忆(余弦距离<0.15的聚类≥20条)。
步骤: ①create 30条记忆(内容围绕同一主题但有差异) ②触发L3→自动进入L4 ③查询concept_nodes表→验证生成≥1个概念节点 ④验证concept_node的member_count≥20 ⑤验证name≤15字符, description≤50字符。
预期: 聚类正确识别主题簇，LLM命名合理。

## SC-08: L5过程蒸馏端到端
前置条件: 60条episodic记忆(event_type="decision", 有明确的outcome模式)。
步骤: ①批量create 60条情景记忆(模拟用户30天内的部署决策) ②触发L3→自动进入L5 ③查询procedural_memories表→验证生成≥1条程序记忆 ④验证supporting_episodes≥50, confidence>0.5 ⑤验证pattern_name非空且有含义。
预期: LLM从事件序列中正确提取行为模式。若LLM不可用自动跳过L5。

## SC-09: 导入导出往返
步骤: ①create 50条文本+10条图像+5条音频记忆 ②export JSON Lines格式 ③验证导出文件非空且行数=65 ④清空DB(DELETE ALL) ⑤import JSON Lines格式, conflict=skip ⑥验证65条记忆完全恢复(逐条比对content+type+confidence)。
预期: 往返零丢失。导出/导入时间<10s。

## SC-10: 并发写入压力测试
步骤: ①启动10个并发线程 ②每线程create 20条不同记忆(共200条) ③监控SQLITE_BUSY错误数 ④全部完成后验证总数=200 ⑤验证无死锁导致线程卡死。
预期: 全部200条成功写入。SQLITE_BUSY错误数<5(自动重试解决)。P99写入延迟<500ms。

## SC-11: LLM全down降级测试
步骤: ①设置DEEPSEEK_API_KEY和DASHSCOPE_API_KEY为无效值 ②触发L3扫描(write_count≥100) ③验证L3走规则降级(取最新记忆+关键词) ④验证L4走规则降级(聚类中心最近记忆) ⑤验证L5跳过 ⑥验证核心CRUD不受影响。
预期: 系统绿色运行(只是LLM学习功能暂停)。日志记录ERR-LLM-005。

## SC-12: WebSocket实时推送
步骤: ①连接WebSocket ws://127.0.0.1:8765/ws/agent_01 ②通过MCP create一条记忆 ③验证WebSocket收到memory.created事件(含memory_id+content_preview) ④通过MCP forget该记忆 ⑤验证收到memory.forgotten事件。
预期: 事件推送延迟<500ms。

## SC-13: REST API完整流程
步骤: ①GET /health→验证200返回所有组件healthy ②POST /api/v1/memories(含Authorization header)→验证201返回memory_id ③GET /api/v1/memories→验证200返回包含刚创建的记忆 ④GET /api/v1/stats→验证200返回统计信息 ⑤无token访问→验证401。
预期: 全部端点按REST规范响应。分页正确(X-Total-Count)。

## SC-14: CLIP模型不可用降级
步骤: ①删除CLIP模型文件(~/.cache/huggingface/) ②重启server(CLIP加载失败→WARNING日志) ③create_image_memory→验证返回ERR-MOD-001 ④search_cross_modal("架构","all")→验证仅返回文本结果(跳过图像) ⑤恢复CLIP模型文件 ⑥重启server→验证图像功能恢复正常。
预期: 降级优雅——图像功能不可用但不影响核心文本功能。恢复后自动重新可用。
