"""
evleven - Whisper 音频转录模块
基于 Whisper 模型的音频转录。支持 WAV/MP3/FLAC/M4A 格式。
使用 tiny 模型（39MB）在 CPU 上执行推理。
转录结果包含文本、分段信息、语言检测、置信度。
"""

import os
import logging
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger("evleven.whisper")

# 错误码
ERR_MOD_004 = "ERR-MOD-004"  # Whisper model not loaded
ERR_MOD_005 = "ERR-MOD-005"  # Unsupported audio format
ERR_MOD_006 = "ERR-MOD-006"  # Audio exceeds maximum duration
ERR_MOD_013 = "ERR-MOD-013"  # Whisper transcription rate limit

# 支持的音频格式
SUPPORTED_FORMATS = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".webm"}


class WhisperError(Exception):
    """Whisper 模块异常"""
    def __init__(self, code: str, message: str, http_status: int = 400):
        self.code = code
        self.message = message
        self.http_status = http_status
        super().__init__(f"{code}: {message}")


@dataclass
class TranscriptSegment:
    """转录分段"""
    id: int
    start: float  # 秒
    end: float  # 秒
    text: str
    avg_logprob: float = 0.0
    no_speech_prob: float = 0.0


@dataclass
class Transcript:
    """完整转录结果"""
    text: str
    segments: List[TranscriptSegment] = field(default_factory=list)
    language: str = "unknown"
    confidence: float = 0.0
    duration: float = 0.0
    model: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "segments": [
                {
                    "id": s.id,
                    "start": round(s.start, 3),
                    "end": round(s.end, 3),
                    "text": s.text.strip(),
                    "avg_logprob": round(s.avg_logprob, 4),
                    "no_speech_prob": round(s.no_speech_prob, 4),
                }
                for s in self.segments
            ],
            "language": self.language,
            "confidence": round(self.confidence, 4),
            "duration": round(self.duration, 3),
            "model": self.model,
        }


class WhisperTranscriber:
    """
    Whisper 音频转录器。

    使用 openai-whisper 库，支持多种模型大小：
    - tiny: ~39MB 参数，最快，精度一般
    - base: ~74MB 参数
    - small: ~244MB 参数
    - medium: ~769MB 参数
    - large: ~1550MB 参数，最准

    支持格式: WAV/MP3/FLAC/M4A/OGG/WebM
    最大时长: 30 分钟
    """

    def __init__(self, model_size: str = "tiny", device: str = None):
        """
        初始化 Whisper 转录器。

        Args:
            model_size: 模型大小 (tiny/base/small/medium/large)
            device: 设备（cpu/cuda），None 自动选择
        """
        self.model_size = model_size
        self.device = device
        self._model = None
        self._state = "UNINITIALIZED"
        self._transcribe_count = 0

        # 自动检测设备
        if self.device is None:
            try:
                import torch
                self.device = "cuda" if torch.cuda.is_available() else "cpu"
            except ImportError:
                self.device = "cpu"

        logger.info(f"WhisperTranscriber initialized, device={self.device}, model={model_size}")

    def load_model(self, model_size: str = None) -> None:
        """
        加载 Whisper 模型。

        Args:
            model_size: 模型大小，None 则使用初始化时指定的

        Raises:
            WhisperError: 模型加载失败
        """
        if self._state == "READY" and model_size is None:
            return

        if model_size:
            self.model_size = model_size

        self._state = "LOADING"
        logger.info(f"Loading Whisper model: {self.model_size}")

        try:
            import whisper

            self._model = whisper.load_model(self.model_size, device=self.device)
            self._state = "READY"
            logger.info(f"Whisper model loaded successfully, size={self.model_size}, device={self.device}")

        except ImportError as e:
            self._state = "FAILED"
            raise WhisperError(
                ERR_MOD_004,
                f"Whisper not installed: {e}. "
                f"Please install with: pip install openai-whisper"
            )
        except Exception as e:
            self._state = "FAILED"
            raise WhisperError(
                ERR_MOD_004,
                f"Failed to load Whisper model: {e}"
            )

    def _ensure_model(self):
        """确保模型已加载"""
        if self._state != "READY":
            self.load_model()

    def _validate_audio(self, audio_path: str) -> None:
        """验证音频文件"""
        if not os.path.exists(audio_path):
            raise WhisperError(ERR_MOD_005, f"Audio file not found: {audio_path}")

        # 检查格式
        ext = os.path.splitext(audio_path)[1].lower()
        if ext not in SUPPORTED_FORMATS:
            raise WhisperError(
                ERR_MOD_005,
                f"Unsupported audio format: {ext}. "
                f"Supported: {', '.join(sorted(SUPPORTED_FORMATS))}"
            )

        # 检查文件大小（粗略估计时长）
        file_size = os.path.getsize(audio_path)
        # 假设 128kbps MP3，30 分钟约 28MB
        if file_size > 50 * 1024 * 1024:  # 50MB
            logger.warning(f"Large audio file: {file_size / 1024 / 1024:.1f}MB")

    def _estimate_duration(self, audio_path: str) -> float:
        """估算音频时长（秒）"""
        try:
            # 尝试用 ffprobe 获取精确时长
            import subprocess
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", audio_path],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                return float(result.stdout.strip())
        except Exception:
            pass

        # 粗略估算：假设 128kbps
        file_size = os.path.getsize(audio_path)
        return file_size / (128 * 1024 / 8)  # 秒

    def transcribe(self, audio_path: str, language: str = None) -> Transcript:
        """
        转录音频为文本。

        Args:
            audio_path: 音频文件路径
            language: 指定语言（如 'en', 'zh'），None 自动检测

        Returns:
            Transcript 对象

        Raises:
            WhisperError: 转录失败
        """
        self._ensure_model()
        self._validate_audio(audio_path)

        # 检查时长
        duration = self._estimate_duration(audio_path)
        if duration > 1800:  # 30 分钟
            raise WhisperError(
                ERR_MOD_006,
                f"Audio exceeds maximum duration (30 min): {duration:.1f}s"
            )

        logger.info(f"Transcribing audio: {os.path.basename(audio_path)}, "
                    f"duration≈{duration:.1f}s, language={language or 'auto'}")

        try:
            # 加载音频
            import whisper
            audio = whisper.load_audio(audio_path)

            # 转录
            result = self._model.transcribe(
                audio,
                language=language,
                fp16=False,  # CPU 模式下用 FP32
                verbose=False,
            )

            # 构建结果
            segments = []
            total_logprob = 0.0
            for seg in result.get("segments", []):
                segment = TranscriptSegment(
                    id=seg.get("id", 0),
                    start=seg.get("start", 0.0),
                    end=seg.get("end", 0.0),
                    text=seg.get("text", "").strip(),
                    avg_logprob=seg.get("avg_logprob", 0.0),
                    no_speech_prob=seg.get("no_speech_prob", 0.0),
                )
                segments.append(segment)
                total_logprob += segment.avg_logprob

            # 计算置信度（基于平均 log 概率）
            avg_logprob = total_logprob / len(segments) if segments else 0.0
            confidence = max(0.0, min(1.0, (avg_logprob + 1.0) / 1.0))

            transcript = Transcript(
                text=result.get("text", "").strip(),
                segments=segments,
                language=result.get("language", "unknown"),
                confidence=confidence,
                duration=duration,
                model=self.model_size,
            )

            self._transcribe_count += 1
            logger.info(f"Transcription complete: {len(transcript.text)} chars, "
                        f"language={transcript.language}, confidence={transcript.confidence:.2f}")

            return transcript

        except WhisperError:
            raise
        except Exception as e:
            raise WhisperError(ERR_MOD_004, f"Transcription failed: {e}")

    def transcribe_and_embed(self, audio_path: str,
                             embedding_model=None) -> Tuple[Transcript, Optional[np.ndarray]]:
        """
        转录并生成文本嵌入用于语义检索。

        Args:
            audio_path: 音频文件路径
            embedding_model: 嵌入模型对象（可选）

        Returns:
            (Transcript, embedding_vector)
        """
        transcript = self.transcribe(audio_path)

        embedding = None
        if embedding_model is not None and transcript.text:
            try:
                if hasattr(embedding_model, "encode"):
                    embedding = embedding_model.encode(transcript.text, normalize_embeddings=True)
                elif hasattr(embedding_model, "encode_text"):
                    embedding = embedding_model.encode_text(transcript.text)
            except Exception as e:
                logger.warning(f"Failed to generate embedding for transcript: {e}")

        return transcript, embedding

    def detect_language(self, audio_path: str) -> Dict[str, Any]:
        """
        检测音频语言。

        Args:
            audio_path: 音频文件路径

        Returns:
            {language, probability, all_probs}
        """
        self._ensure_model()
        self._validate_audio(audio_path)

        try:
            import whisper
            audio = whisper.load_audio(audio_path)
            audio = whisper.pad_or_trim(audio)

            mel = whisper.log_mel_spectrogram(audio).to(self._model.device)

            # 检测语言
            _, probs = self._model.detect_language(mel)

            # 获取概率最高的语言
            sorted_probs = sorted(probs.items(), key=lambda x: x[1], reverse=True)
            top_lang, top_prob = sorted_probs[0]

            return {
                "language": top_lang,
                "probability": round(top_prob, 4),
                "top_5": [
                    {"lang": lang, "prob": round(prob, 4)}
                    for lang, prob in sorted_probs[:5]
                ],
            }

        except Exception as e:
            raise WhisperError(ERR_MOD_004, f"Language detection failed: {e}")

    def get_stats(self) -> Dict[str, Any]:
        """获取统计信息"""
        return {
            "state": self._state,
            "model_size": self.model_size,
            "device": self.device,
            "total_transcribed": self._transcribe_count,
            "supported_formats": sorted(list(SUPPORTED_FORMATS)),
            "max_duration_minutes": 30,
        }

    @property
    def state(self):
        return self._state

    @property
    def model(self):
        return self._model
