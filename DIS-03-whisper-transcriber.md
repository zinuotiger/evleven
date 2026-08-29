# DIS-03: WhisperTranscriber 实现规格 (whisper_transcriber.py)
> evleven | 深度实现规格系列 | 3/10 | 版本: v2.0

## 模块职责
WhisperTranscriber负责音频转录。使用Whisper tiny模型(约39MB)，在CPU上运行。支持WAV/MP3/FLAC/M4A格式。转录结果包含完整文本、分段信息(时间戳)、语言检测、置信度。

## 状态机
UNLOADED→LOADING→READY⇄TRANSCRIBING→ERROR

## 完整方法规格

### load_model(model_size='tiny')
第1步: state='LOADING'。第2步: 尝试import whisper。若ImportError→ERR-MOD-004提示pip install openai-whisper。第3步: whisper.load_model(model_size, device=self.device, in_memory=True)。tiny模型约39MB，首次下载到~/.cache/whisper/。第4步: state='READY'。

### transcribe(audio_path, language=None, task='transcribe')
第1步: 检查state=='READY'否则ERR-MOD-004。第2步: 验证格式——扩展名在(.wav,.mp3,.flac,.m4a)中否则ERR-MOD-005。第3步: 若为mp3/m4a检查ffmpeg可用性。第4步: whisper.load_audio(audio_path)→float32数组16000Hz单声道。第5步: 时长检查——>1800秒截断并WARNING，>30秒对tiny模型建议分段。第6步: model.transcribe(audio, language=language, task=task, fp16=False, no_speech_threshold=0.6)。第7步: 构建Transcript对象——text(完整文本), segments([{start,end,text,confidence}]), language(zh/en/ja), confidence(平均), duration, speaker_count(估计), has_background_noise(低置信+时长>2s→True)。第8步: state='READY'。返回Transcript。

### transcribe_and_embed(audio_path)
第1步: 调用transcribe获取Transcript。第2步: 将transcript.text通过all-MiniLM编码为384维向量。第3步: 返回(Transcript, embedding)。

## 关键数据结构
Transcript: text(str), segments(list[dict]), language(str,ISO639-1), confidence(float,0-1), duration(float,秒), speaker_count(int), has_background_noise(bool)。WhisperConfig: model_size('tiny'), device('cpu'), compute_type('int8'), max_duration_sec(1800), language(None=auto)。

## 性能基准
tiny模型转录30秒音频P50=1.5s(CPU)。base模型(74MB)P50=3s。large模型(1.5GB)P50=30s(GPU)。中文识别WER: tiny~25%, base~15%, small~10%。

## 已知限制
tiny模型对中文识别率低；30分钟时长限制；不支持说话人分离；不支持OGG/AMR格式(需ffmpeg转换)。

## 关联文档: DIS-01(db存储), TST.md §C
