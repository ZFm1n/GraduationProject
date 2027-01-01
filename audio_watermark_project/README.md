# 面向短视频平台的跨帧音频数字水印原型

在项目目录执行 `.\.venv\Scripts\python.exe -m streamlit run app.py --server.headless true --server.address 127.0.0.1`，浏览器访问 http://127.0.0.1:8501，可使用“登记与导出”和“独立检测”。[查看中文界面及新会话验收结果](docs/streamlit_report.md)。

## V0.5 答辩运行

默认界面提供「登记与导出」和「独立检测」两个入口，水印写入音轨。WAV 可用于直接检测，带音轨的 MP4 可用于演示视频抽轨、盲提取和查库。新环境使用 Python 3.11，安装 `requirements-app.txt` 后运行 `scripts/install_ffmpeg.ps1`。答辩主线无需 WavMark 模型或登录账号。详见 [V0.5 答辩运行说明](docs/v05_defense.md)。

## 视频画面水印实验

以下为开发实验功能。在 PowerShell 设置 `$env:WATERMARK_ENABLE_PICTURE = "1"` 后重启应用，即可显示画面水印入口。用 `Remove-Item Env:WATERMARK_ENABLE_PICTURE` 清除开关并重启，即可回到 V0.5 默认界面。

在“登记与导出”选择“视频画面”，可给有声或无声的 MP4、MOV 和 WebM 嵌入版权编号及自定义短文本，成品导出为 MP4。检测时在“独立检测”同样选择“视频画面”，即使视频没有音轨也能读取编号和文本。[去音轨验收及画面保真结果](docs/picture_watermark_report.md)

HDR 画面支持带 BT.2020 标记的 10 位 4:2:0 HDR10（PQ）和 HLG，导出为 HEVC Main 10 MP4，保留原亮度曲线、色域、色彩范围及已有 HDR10 静态元数据。HDR10+ 和杜比视界动态元数据暂不支持。播放 HDR 成品需要支持 HEVC 和相应 HDR 格式的播放器与显示设备。

## 支持的音频输入

在“音频音轨”模式下，浏览器上传和本机路径都支持 WAV、MP3、AAC（.aac）、M4A、Opus（.opus）、Ogg（.ogg、.oga），以及带音轨的 MP4、MOV 和 WebM。FFmpeg 会在程序内部解码和统一采样率，源文件可直接使用。“输出格式”可同时选择 WAV、MP3、AAC、M4A 或 MP4，默认选择 WAV 和 MP4。AAC 输出为 .aac，M4A 输出为封装了 AAC-LC 的 .m4a。[压缩音频实测](docs/streamlit_report.md#压缩音频直接输入验收)

## 大文件处理

“登记与导出”和“独立检测”都可以选择“浏览器上传”或“本机文件路径”。浏览器单文件上传上限为 **1 GB**。文件更大时，请切换到本机路径并粘贴受支持文件的完整路径，支持资源管理器复制的带引号路径。路径指运行 Streamlit 的电脑上的文件。

本机路径导出的成品，以及输入超过 200 MB 时的浏览器上传导出，均保存到项目的 `data/exports/`。结果区显示 WAV 和 MP4 的完整路径，可复制到文件资源管理器打开。路径模式不受浏览器上传上限限制，仍需要足够的本机磁盘空间和内存。

本项目是本科毕业设计前置综合实训原型。阶段 3 已实现自主跨帧嵌入、盲提取与裁剪实验，见 [阶段 3 实测表与复现方法](docs/cross_frame_report.md)。变速适配与同文件复测见[新版解码器实验报告](docs/adaptive_clock_report.md)。以下为阶段 1–2 的历史记录：

- **阶段 1**：Windows 开发环境、WAV 基础读写/播放、FFmpeg/FFprobe 调用；
- **阶段 2（WavMark Baseline）**：集成第三方 **WavMark 0.0.3**，用版权编号 **MUSIC001** 真实嵌入 WAV、盲提取，并完成正常音频、MP3 128 kbps 重编码、0.95x/1.05x 速度变化的初步实验。

> **归属声明：WavMark 是第三方开源算法（MIT License），不是本项目的自主算法。** 本项目只做了编号到 16 bit 负载的适配、音频预处理/保存、结果记录和实验编排。自主跨帧水印、同步标记、纠错、视频与版权数据库尚未实现。

项目总计划、学校资料及其他含真实学校信息的文件只保存在本机，不提交到公开仓库。阶段 1 环境和测试记录见 [docs/test_report.md](docs/test_report.md)；阶段 2 的方法、实际结果、限制和复现命令见 [docs/wavmark_baseline_report.md](docs/wavmark_baseline_report.md)。

## 1. 已验证的环境

| 组件 | 本项目采用的版本/位置 |
|---|---|
| 操作系统 | Windows 11 家庭中文版，版本 10.0.26300，64 位 |
| Python | 3.11.9，虚拟环境 `.venv/` |
| NumPy / soundfile / sounddevice | 2.2.6 / 0.13.1（libsndfile 1.2.2）/ 0.5.2 |
| Streamlit / pytest | 1.45.1 / 8.4.1 |
| FFmpeg / FFprobe | 6.0 essentials build，项目私有目录 `.tools/ffmpeg/bin/` |
| WavMark | **0.0.3（第三方 Baseline，MIT）** |
| PyTorch / TorchAudio | 2.11.0+cpu / 2.11.1+cpu（本机安装的是 CPU 版；机器有 RTX 4060 但本次未使用 CUDA） |
| librosa / resampy / huggingface-hub | 0.11.0 / 0.4.3 / 2.8.0 |

WavMark 官方预训练权重来自 Hugging Face `M4869/WavMark`：

- 文件：`step59000_snr39.99_pesq4.35_BERP_none0.30_mean1.81_std1.81.model.pkl`，10,019,039 字节；
- SHA-256：`7a3d873d115c2c644685fb4cf109bdb299718296b88c871d3cf1c8e4cbc13144`；
- 自动缓存在 `.tools/huggingface/hub/`，不提交到 Git；`ensure_model_file()` 按 Hugging Face 元数据的固定 SHA-256 校验。

Python、FFmpeg、模型权重等大型文件不纳入 Git。FFmpeg 没有修改系统 PATH，项目通过 `config.py` 和 `src/video/ffmpeg_utils.py` 自动定位项目私有副本；也可用 `FFMPEG_BINARY` / `FFPROBE_BINARY` 覆盖。

## 2. 快速开始

以下命令均在 Windows PowerShell 中执行，工作目录为 `audio_watermark_project`。

```powershell
# 阶段 1 环境冒烟：WAV 读写、真实声卡播放、FFmpeg/FFprobe
.\.venv\Scripts\python.exe .\scripts\check_environment.py --play

# 阶段 2：用 WavMark 官方模型嵌入 MUSIC001、盲提取、MP3 与速度变化实验（CPU 约 3 分钟）
.\.venv\Scripts\python.exe .\scripts\stage2_wavmark_experiment.py

# 全部自动化测试（阶段 1 + 阶段 2，共 51 项；其中阶段 2 会真实加载官方模型）
.\.venv\Scripts\python.exe -m pytest -v

# 启动登记与导出、独立检测界面
.\.venv\Scripts\python.exe -m streamlit run .\app.py --server.headless true --server.address 127.0.0.1
```

WavMark 实验的输入、水印输出、攻击音频、每次提取 JSON、嵌入 JSON、汇总 CSV/JSON 与日志保存在 `results/stage2_wavmark/MUSIC001/`，被 `.gitignore` 排除，不随 Git 上传。当前实测结果摘要：

| 条件 | 提取结果 | 位错误/BER | 成功 | 匹配窗口 | 提取耗时 |
|---|---|---|---:|---:|---:|
| 原始未加水印（阴性对照） | 未检测到 | 不适用 | 是（未误报） | 0 | 35.970 s |
| 正常水印 WAV | MUSIC001 | 0 / 0% | 是 | 33 | 36.383 s |
| MP3 128 kbps 重编码后解码 | MUSIC001 | 0 / 0% | 是 | 35 | 34.390 s |
| 速度 0.95x（FFmpeg atempo） | MUSIC001 | 0 / 0% | 是 | 33 | 36.364 s |
| 速度 1.05x（FFmpeg atempo） | MUSIC001 | 0 / 0% | 是 | 28 | 32.534 s |

嵌入 8.02 s 官方样例：CPU 耗时约 3.350 s，WavMark 报告 SNR 37.0711 dB，PCM_16 保存后相对原始输入实测 SNR 37.0696 dB，编码 7 个分段、跳过 0 个。以上只是单个样例、单个 MP3 码率和两个速度因子的真实首轮结果，不代表普遍鲁棒性。

## 3. 从零恢复环境

```powershell
cd E:\Project\GraduationProject\audio_watermark_project

# 1) 创建独立虚拟环境（本机已创建，可跳过）
python -m venv .venv

# 2) 安装固定版本依赖（含 WavMark Baseline 的 CPU 版 PyTorch 栈）
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 3) 下载、校验并安装项目私有 FFmpeg
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_ffmpeg.ps1

# 4) 运行阶段 2 脚本时，官方权重会自动下载到 .tools/huggingface/hub 并校验 SHA-256
.\.venv\Scripts\python.exe .\scripts\stage2_wavmark_experiment.py
```

说明：

- `requirements.txt` 固定直接运行依赖，`requirements-dev.txt` 额外加入 pytest，`requirements-lock.txt` 是当前实际安装的完整依赖快照。
- WavMark 的官方安装方式是 `pip install wavmark`；本项目安装 PyPI 的 `wavmark==0.0.3`，并把实测可用的版本固定下来。WavMark 的声明依赖包括 torch、torchaudio、librosa、resampy、huggingface-hub、tqdm。
- `scripts/install_ffmpeg.ps1` 是 PowerShell 5.1 包装器，实际安装逻辑在 `scripts/install_ffmpeg.py`：从 PyPI 下载固定版本 `ffmpeg-binaries==1.1.0`，核对固定 SHA-256 后只提取白名单内的 `ffmpeg.exe`、`ffprobe.exe` 及许可/说明到 `.tools/ffmpeg/`。来源是 Gyan.dev 的 FFmpeg 6.0 essentials 静态构建（GPL v3）。脚本文件保持纯 ASCII，避免 Windows PowerShell 5.1 对无 BOM 中文脚本的解析问题。

## 4. 项目结构与实现

```text
audio_watermark_project/
├── app.py                              # 阶段 1 最小验证页（尚未接入 WavMark 按钮）
├── config.py                           # 路径、格式、超时、FFmpeg 与模型缓存位置
├── requirements*.txt
├── pytest.ini
├── scripts/
│   ├── install_ffmpeg.ps1/.py          # 固定版本、校验和、项目私有 FFmpeg 安装
│   ├── check_environment.py            # 阶段 1 真实读写/播放/FFmpeg 冒烟
│   └── stage2_wavmark_experiment.py    # 阶段 2 真实嵌入/盲提取/干扰实验
├── src/
│   ├── audio/audio_io.py               # WAV 读取、写入、信息查询、系统播放
│   ├── video/ffmpeg_utils.py           # 查找程序、执行命令、版本、探测、提取音轨
│   ├── watermark/
│   │   ├── copyright_id.py             # 本项目：MUSIC000~999 <-> 16 bit 负载
│   │   └── wavmark_baseline.py         # 第三方 WavMark 0.0.3 的薄集成层
│   ├── attacks/                        # 仅占位：尚未实现正式攻击模块
│   ├── database/                       # 仅占位：尚未实现版权数据库
│   └── evaluation/                     # 仅占位：尚未实现完整评价框架
├── tests/
│   ├── test_audio_io.py                # 16 项 WAV 基础测试
│   ├── test_ffmpeg_utils.py            # 9 项真实 FFmpeg/FFprobe 测试
│   ├── test_app.py                     # 1 项页面无头渲染测试
│   ├── test_copyright_id.py            # 22 项编号/负载适配测试
│   ├── test_wavmark_baseline.py        # 3 项真实 WavMark 集成测试
│   └── assets/wavmark_example.wav      # 官方 MIT 测试素材，固定提交/SHA-256
├── docs/
│   ├── test_report.md                  # 阶段 1 真实测试记录
│   └── wavmark_baseline_report.md      # 阶段 2 方法、实测、限制与归属
├── data/{originals,watermarked,attacked,videos}/  # 运行数据（媒体不提交）
└── results/                            # 测试/实验输出（文件不提交）
```

### 4.1 WAV 基础读写与播放

入口 `src/audio/audio_io.py`：

```python
from src.audio import get_wav_info, read_wav, write_wav, play_wav

info = get_wav_info("data/originals/example.wav")       # 只读文件头
samples, sample_rate = read_wav("data/originals/example.wav")
# samples: float32，默认 (帧数, 声道数)，范围约 [-1, 1]
write_wav("output.wav", samples, sample_rate, subtype="PCM_16")
duration = play_wav("output.wav", blocking=True)
```

- `read_wav` 支持单/多声道和 `always_2d=False`；`write_wav` 支持 PCM_16（默认）、PCM_24、PCM_32、FLOAT、DOUBLE，写入前校验数值并用临时文件原子替换。
- `play_wav` 用 `sounddevice` 调用系统输出设备；已实际播放 48 kHz、16 kHz 测试音。只验证设备调用成功，没有做主观听感评价。
- 阶段 1 详细结果见 [docs/test_report.md](docs/test_report.md)。

### 4.2 FFmpeg / FFprobe

入口 `src/video/ffmpeg_utils.py`：

```python
from src.video import extract_audio, get_tool_version, probe_media, run_ffmpeg

print(get_tool_version("ffmpeg"))
metadata = probe_media("input.wav")
extract_audio("input.wav", "output.wav", sample_rate=16000, channels=1)
run_ffmpeg(["-i", "input.wav", "-c:a", "pcm_s16le", "output.wav"])
```

- 查找顺序：环境变量 → 项目 `.tools/ffmpeg/bin` → 系统 PATH；不能接受整段 shell 字符串，始终用参数列表启动独立子进程；错误保留退出码/stdout/stderr。
- 阶段 2 的实验脚本在正式 `src/attacks` 模块建立前，直接用该通用封装生成本地 MP3 与速度变化文件，不代表已经完成第 4 阶段的攻击系统。

### 4.3 WavMark Baseline（第三方算法集成）

入口 `src/watermark/wavmark_baseline.py`、`src/watermark/copyright_id.py`：

```python
from src.watermark import WavMarkBaseline

baseline = WavMarkBaseline()
embed = baseline.embed_file("input.wav", "watermarked.wav", "MUSIC001")
# embed.snr_db / embed.encode_seconds / embed.encoded_sections / embed.payload ...

extracted = baseline.extract_file("watermarked.wav")
# 只传入待检测文件：extracted.detected / extracted.copyright_id / extracted.payload / extracted.elapsed_seconds
```

- **嵌入/盲提取核心全部调用 WavMark 0.0.3 的官方公开 API**：`load_model`、`encode_watermark`、`decode_watermark`；模型是官方 `M4869/WavMark` 权重，并校验固定 SHA-256。未复制其网络源码，也未把第三方算法改称自主实现。
- **编号适配是本项目小工具**：WavMark 自定义负载为 16 bit，当前只支持 `MUSIC000`~`MUSIC999`；把三位数字编号转为 0~999 的 16 位大端二进制，所以 `MUSIC001 -> 0000000000000001`。任意字符串或更大的版权库需要后续登记“16-bit 代码 → 版权 ID”的映射表/数据库，不能直接塞进 WavMark 的 16 bit 负载。
- **输入适配**：按 WavMark 官方说明使用 16 kHz 单声道。多声道取第一声道（与官方 `file_reader` 一致），其他采样率重采样到 16 kHz；输出统一保存为单声道 16 kHz PCM_16 WAV。官方默认至少需要 17600 个 16 kHz 采样（1.100 秒）才形成一段有效嵌入区，封装层会提前拒绝更短音频。
- **盲提取接口隔离**：`extract_file` 只接收待检测文件，不接收原音频、预期编号或负载；恢复文本 ID 时只反解模型输出的 16 bit 负载。脚本在提取完成以后才拿预期编号比较并计算成功/BER。
- WavMark 源码中的同步/冗余属于其官方实现；本项目阶段 3 的自主跨帧同步、冗余、纠错还未开始，不能把 Baseline 的运行结果当成自主算法成果。

## 5. 测试与限制

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe .\scripts\check_environment.py --play
.\.venv\Scripts\python.exe .\scripts\stage2_wavmark_experiment.py
```

- 最终全量自动化测试：**51 passed，0 failed，8.97 秒**（5 个测试文件，包含真实官方 WavMark 模型加载、1.2 s 合成音频实际嵌入/盲提取/阴性对照，以及合成音频和官方样例的数字版权适配）。
- 真实干扰实验（8.02 s 官方样例，CPU）：正常、MP3 128 kbps、速度 0.95x/1.05x 四种含水印条件均恢复 `MUSIC001`，16 bit 全对、BER 0%；原始未加水印样例未检测到，无本轮误报。仅一条样例，不声称统计鲁棒性。
- 当前没有实现：自主跨帧嵌入/同步/纠错算法、AAC/裁剪/混音/噪声等其余攻击评价、PESQ 或主观听感、完整 Streamlit 业务页面、SQLite 版权数据库、视频处理。WavMark 集成≠自主算法完成。
- 这些结果来自实际模型调用和实际 FFmpeg 处理；具体原始输出、日志与限制见 [docs/wavmark_baseline_report.md](docs/wavmark_baseline_report.md)。

SQLite 登记、列表、查询与 MP4 独立检测的命令和实测结果见 [阶段 4 登记与检测报告](docs/stage4_registry_report.md)。
