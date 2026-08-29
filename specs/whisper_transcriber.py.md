# whisper_transcriber.py — 编码规格
> evleven | 模块: WhisperTranscriber | 行数估算: ~300

## 模块职责
基于 Whisper 模型的音频转录。支持 WAV/MP3/FLAC/M4A 格式。使用 tiny 模型（39MB）在 CPU 上执行推理。转录结果包含文本、分段信息、语言检测、置信度。

## 函数清单

### load_model(model_size='tiny') -> None
### transcribe(audio_path, language=None) -> Transcript
功能: 转录音频为文本。
伪代码: ① 验证格式 ② whisper.load_audio→16000Hz mono ③ 时长检查≤30min ④ model.transcribe(audio, language, fp16=False) ⑤ 构建 Transcript(text, segments, language, confidence, duration) ⑥ 返回

### transcribe_and_embed(audio_path) -> Tuple[Transcript, np.ndarray]
功能: 转录并生成文本嵌入用于语义检索。

## 关联文档: DIS.md §4, TST.md §模块C
