# 面向短视频平台的跨帧音频数字水印原型

本项目是本科毕业设计前置综合实训的阶段 1 工程骨架。**目前只完成 Windows 环境准备、WAV 基础读写/播放和 FFmpeg 通用调用封装，尚未实现任何水印嵌入、盲提取、同步或攻击算法。**

项目总计划、学校资料及其他含真实学校信息的文件只保存在本机，不提交到公开仓库。本文件只说明当前已经落地、可以实际运行的部分。真实环境和测试结果见 [docs/test_report.md](docs/test_report.md)。

## 1. 当前已验证的环境

| 组件 | 本项目采用的版本/位置 |
|---|---|
| 操作系统 | Windows 11 家庭中文版，版本 10.0.26300，64 位 |
| Python | 3.11.9，虚拟环境 `.venv/` |
| NumPy | 2.2.6 |
| soundfile（libsndfile） | 0.13.1（1.2.2） |
| sounddevice（PortAudio） | 0.5.2（PortAudio V19.7.0-devel） |
| Streamlit | 1.45.1 |
| pytest | 8.4.1（仅开发/测试依赖） |
| FFmpeg / FFprobe | 6.0 essentials build（Gyan.dev 静态构建），安装到项目私有目录 `.tools/ffmpeg/bin/` |

Python、FFmpeg 和模型权重等大型文件不纳入 Git。FFmpeg 没有修改系统 PATH，项目通过 `config.py` 和 `src/video/ffmpeg_utils.py` 自动定位项目私有副本；也支持用环境变量 `FFMPEG_BINARY` / `FFPROBE_BINARY` 指向其他已安装的可执行文件。

## 2. 快速检查

以下命令均在 Windows PowerShell 中执行，工作目录为 `audio_watermark_project`。

```powershell
# 读取/写入 WAV，并真实播放 0.45 秒低音量测试音；随后真实调用 FFmpeg 与 FFprobe
.\.venv\Scripts\python.exe .\scripts\check_environment.py --play

# 全部自动化测试
.\.venv\Scripts\python.exe -m pytest -v

# 启动阶段 1 最小页面（在浏览器打开终端给出的本机地址，默认 8501 端口）
.\.venv\Scripts\python.exe -m streamlit run .\app.py
```

最小页面只做环境状态展示、WAV 上传校验和浏览器试听，不提供尚未实现的水印业务入口。

## 3. 从零恢复环境

```powershell
cd E:\Project\GraduationProject\audio_watermark_project

# 1) 创建独立虚拟环境（本机已创建，可跳过）
python -m venv .venv

# 2) 安装已固定版本的依赖（运行与测试）
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 3) 下载、校验并安装项目私有 FFmpeg
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_ffmpeg.ps1
```

说明：

- `requirements.txt` 固定直接运行依赖，`requirements-dev.txt` 额外加入 pytest，`requirements-lock.txt` 是本次实际安装的完整依赖快照。
- `scripts/install_ffmpeg.ps1` 是 PowerShell 5.1 包装器，实际安装逻辑在 `scripts/install_ffmpeg.py`：从 PyPI 下载固定版本 `ffmpeg-binaries==1.1.0` 的 Windows 轮子，核对固定的 SHA-256 后，只提取白名单中的 `ffmpeg.exe`、`ffprobe.exe` 及许可/说明文本到 `.tools/ffmpeg/`，不需要管理员权限。该轮子内置 Gyan.dev 的 FFmpeg 6.0 essentials 静态构建（GPL v3）；当时 GitHub Release 大文件下载反复停滞，而 PyPI 通道稳定快速，因此选用此可校验、可重复的安装路径。脚本文件保持纯 ASCII，避免 Windows PowerShell 5.1 对无 BOM 中文脚本的解析问题。

## 4. 已经实现的基础模块

```text
audio_watermark_project/
├── app.py                         # 阶段 1 最小 Streamlit 验证页
├── config.py                      # 相对路径、默认格式、超时、工具位置
├── requirements*.txt
├── pytest.ini
├── scripts/
│   ├── install_ffmpeg.ps1         # PowerShell 5.1 安装入口
│   ├── install_ffmpeg.py          # 固定版本、校验和、项目私有安装实现
│   └── check_environment.py       # 真实读写/播放/FFmpeg 冒烟脚本
├── src/
│   ├── audio/audio_io.py          # WAV 读取、写入、信息查询、系统播放
│   ├── video/ffmpeg_utils.py      # 查找程序、执行命令、版本、探测、提取音轨
│   ├── watermark/                 # 仅建立包，尚未实现算法
│   ├── attacks/                   # 仅建立包，尚未实现攻击模拟
│   ├── database/                  # 仅建立包，尚未实现版权数据库
│   └── evaluation/                # 仅建立包，尚未实现评价指标
├── tests/                         # 16 项 WAV 单元测试 + FFmpeg 集成测试 + 页面渲染测试
├── docs/test_report.md            # 实际运行结果、失败修复和当前限制
├── data/{originals,watermarked,videos}/  # 运行数据目录（媒体文件不提交）
└── results/                       # 测试输出（文件不提交）
```

### 4.1 WAV 读取与写入

入口位于 `src/audio/audio_io.py`，主要 API：

```python
from src.audio import get_wav_info, read_wav, write_wav

info = get_wav_info("data/originals/example.wav")       # 只读文件头
samples, sample_rate = read_wav("data/originals/example.wav")
# samples: np.float32，默认形状 (帧数, 声道数)，单声道为 (帧数, 1)，范围约 [-1, 1]

write_wav("output.wav", samples, sample_rate, subtype="PCM_16")
```

- `read_wav` 统一返回 float32；`always_2d=False` 时可让单声道返回一维数组。
- `get_wav_info` 返回采样率、声道数、帧数、时长、子类型等；会检查真实文件头，拒绝仅改了扩展名的 FLAC/损坏文件。
- `write_wav` 支持 PCM_16（默认）、PCM_24、PCM_32、FLOAT、DOUBLE；写入前校验浮点 dtype、有限值及 `[-1, 1]` 范围，并通过同目录临时文件原子替换，避免留下半个输出。
- 所有核心函数都带中文说明和明确异常；缺失文件、错误后缀和无效输入不会悄悄产生假成功。

### 4.2 WAV 播放

```python
from src.audio import play_wav

duration = play_wav("data/originals/example.wav", blocking=True)
```

- `play_wav` 用 `sounddevice` 把 float32 数组交给 Windows 默认输出设备；可传 `device` 指定输出设备，`blocking=False` 时只负责提交播放。
- 本机已经通过实际输出设备（Realtek 扬声器）播放 48 kHz 与 16 kHz 测试音，调用正常返回；具体日志见测试报告。
- 软件无法代替人耳评价“是否好听”；目前只验证了设备打开、音频提交与阻塞等待成功，不宣称已经做了主观听感测试。
- `app.py` 中另用 Streamlit `st.audio` 实现浏览器试听；这是给用户的播放方式，不等同于 Python 直接打开本机声卡。

### 4.3 FFmpeg / FFprobe

入口位于 `src/video/ffmpeg_utils.py`：

```python
from src.video import extract_audio, get_tool_version, probe_media, run_ffmpeg

print(get_tool_version("ffmpeg"))
metadata = probe_media("input.wav")
extract_audio("input.wav", "output.wav", sample_rate=16000, channels=1)

# 通用封装始终用参数列表启动子进程，自动加 -hide_banner -nostdin -y/-n
run_ffmpeg(["-i", "input.wav", "-c:a", "pcm_s16le", "output.wav"])
```

- 查找顺序：`FFMPEG_BINARY`/`FFPROBE_BINARY` 环境变量 → `.tools/ffmpeg/bin/` → 系统 PATH；缺失时抛出带安装命令的中文错误。
- `run_ffmpeg` 不接受整段 shell 字符串，避免路径中空格、中文或特殊字符被 shell 重新解释；设置超时，非零退出码默认转成 `FFmpegCommandError`，保留命令、退出码、stdout、stderr。
- `probe_media` 调用 FFprobe 输出 JSON；`extract_audio` 从任意含音轨的媒体提取首条音轨为 PCM_16 WAV，可选重采样/声道转换。
- 本阶段未实现 MP3/AAC 攻击、变速、混音、视频合成等业务，只保留通用调用能力。

## 5. 测试与限制

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe .\scripts\check_environment.py --play
```

自动化测试会在临时目录生成小型正弦 WAV，不依赖网络、真实作品或大型测试文件。FFmpeg 相关测试运行真实子进程，不 mock 二进制。

当前明确**没有**实现：WavMark/audiowmark/AudioSeal/EchoSeal 接入、版权 ID 编码、嵌入/提取、跨帧冗余/同步、纠错、鲁棒性评价、视频处理页面、SQLite 数据库。它们属于 `technical_plan.md` 的后续阶段，不要将本阶段环境检查当作算法验收。
