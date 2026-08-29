# CONSTRAINTS-11: 多模态约束
> evleven | MemoryForge MCP × 多模态记忆引擎

## 模态支持矩阵
文本——始终可用（核心模态，无额外依赖）。图像——需要 CLIP ViT-B/32（150MB），通过 pip install transformers torch pillow 获取。音频——需要 Whisper tiny（39MB），通过 pip install openai-whisper 获取。代码——需要 tree-sitter，通过 pip install tree-sitter tree-sitter-languages 获取。所有多模态依赖均为可选——未安装时对应功能不可用但不影响文本核心功能。

## 图像处理约束
支持格式——PNG、JPEG、WebP、BMP、GIF（GIF 只取第一帧）。不支持——SVG、TIFF、RAW 格式。分辨率——自动缩放到 224×224（CLIP 输入要求）。文件大小——最大 10MB（base64 编码前）。去重——SHA256 哈希检测重复图像。

## 音频处理约束
支持格式——WAV（16kHz 单声道 16bit PCM，Whisper 原生格式）、MP3、FLAC、M4A（后三者通过 ffmpeg 自动转换）。不支持——OGG Vorbis、WMA、AMR。时长——最大 30 分钟（超过截断并警告）。语言——自动检测（zh/en/ja 等），也可显式指定 language 参数。

## 代码处理约束
支持语言——Python、JavaScript、TypeScript、Go、Rust、SQL（通过 tree-sitter 语法包）。不支持——C/C++、Java、Ruby、PHP、Haskell 等（这些语言降级为纯文本嵌入）。代码长度——最大 5000 字符。语法错误——轻微错误返回 partial AST + warning，严重错误返回 ERR-MOD-008。

## 如果多模态模型下载失败怎么办
HuggingFace Hub 在中国大陆可能访问不稳定。解决——HF-Mirror 镜像: export HF_ENDPOINT=https://hf-mirror.com。或 ModelScope: pip install modelscope && python -c "from modelscope import snapshot_download; snapshot_download('clip-vit-base-patch32')"。或手动下载模型文件到 ~/.cache/ 目录。
