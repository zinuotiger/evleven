# MIGRATION: 从 Ten/MemoryForge 迁移到 evleven
> evleven | 版本: v1.0 | 日期: 2026-07-31

## 概述

evleven 是 Ten/MemoryForge 的升级版，保持完全向后兼容。本文档指导 MemoryForge 用户将现有记忆数据迁移到 evleven，并逐步启用多模态功能。

## 兼容性声明

evleven V2.0 完全兼容 MemoryForge V1.0 的数据格式。所有 V1 的记忆（type=semantic/episodic/procedural）在 V2 中保持不变。V2 新增的 type=visual/audio/code 不会影响现有数据。升级不需要数据迁移——直接替换 server 即可。

## 升级步骤

第一步，备份现有数据——sqlite3 memory_forge.db ".backup backup_YYYYMMDD.db"。第二步，安装 evleven——pip install --upgrade evleven-mcp。第三步，启动新 server——python -m evleven.server。首次启动时自动检测 V1 数据库格式，执行 ALTER TABLE IF NOT EXISTS 添加新列。第四步，验证——通过 MCP Client 调用 memory_stats 确认所有现有记忆可访问。

## 启用多模态

多模态功能默认关闭（不需要 CLIP 和 Whisper 的用户不受影响）。启用图像记忆——pip install evleven-mcp[vision]，然后重启 server，CLIP 模型自动下载。启用音频记忆——pip install evleven-mcp[audio]，然后重启 server。两种可同时启用——pip install evleven-mcp[vision,audio]。

## 回滚方案

如果升级后遇到问题——① 停止新 server ② 恢复备份数据库 ③ pip install memoryforge-mcp==1.0 ④ 重启旧 server。数据不会丢失，因为 V2 没有修改 V1 的任何现有数据。

## 常见问题

问: 升级后原来的 MCP 配置需要改吗？答: 不需要。MCP Client 配置中的 command 和 args 保持不变，只需要确保 Python 环境中安装的是 evleven-mcp 而非 memoryforge-mcp。如果两个包共存，优先使用 evleven。
