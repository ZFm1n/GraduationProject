# 阶段 1：Windows 开发环境与音频基础模块测试报告

- 测试日期：2026-12-26（Asia/Shanghai）
- 项目目录：`E:\Project\GraduationProject\audio_watermark_project`
- 对应计划：本机保留的 `technical_plan.md`（含学校信息，不进入公开仓库）阶段 1“资料分析与环境准备”
- 范围声明：本报告只验证环境、WAV 基础读写/播放和 FFmpeg 调用；**没有实现或测试任何水印算法、攻击或版权数据库功能**。

## 1. 结论

阶段 1 的基础验收已实际完成：

1. 在 Windows 上创建了项目结构、独立虚拟环境、固定版本的 Python 依赖和本地 FFmpeg/FFprobe。
2. 真实写入并读回 PCM_16 WAV；48000 Hz 测试音的 21600 个采样最大绝对误差为 `0.00003050`，符合 16 位 PCM 的量化误差范围。
3. 通过 `sounddevice` 真实提交到 Windows 默认输出设备“扬声器 (Realtek(R) Audio)”并正常返回；另对一个 16 kHz 单声道 WAV 调用播放也正常返回。未进行主观听感评分。
4. 真实启动 FFmpeg/FFprobe 子进程：生成双声道测试 WAV、用 FFprobe 读取 JSON、重采样/混音为单声道 WAV并用本项目模块读回，均成功。
5. 自动化测试最终 **26 passed，0 failed**（1.57 秒）。Streamlit 页面无头渲染无异常，实际服务 `/_stcore/health` 与根页面均返回 HTTP 200。

## 2. 开发环境快照

| 项目 | 检查结果 |
|---|---|
| 操作系统 | Microsoft Windows 11 家庭中文版，64 位；系统版本 10.0.26300 |
| PowerShell | Windows PowerShell 5.1.26100.10248 |
| Git | 2.49.0.windows.1，系统已安装 |
| 全局 Python | 3.11.9，位于用户目录下的 `AppData\Local\Programs\Python\Python311\python.exe` |
| 项目 Python | 3.11.9，位于 `.venv\Scripts\python.exe` |
| 其他已检查工具 | Node.js 26.10.0、npm 11.19.1 已存在，但本项目阶段 1 不依赖它们；VLC、mpv、Sox 未安装，本项目也不需要 |
| 项目虚拟环境 pip | 24.0；`pip check` 返回 `No broken requirements found.` |

### 2.1 Python 依赖

安装命令：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

实际直接依赖：

| 包 | 版本 | 用途 |
|---|---|---|
| numpy | 2.2.6 | 采样数组 |
| soundfile | 0.13.1（libsndfile 1.2.2） | WAV 读写 |
| sounddevice | 0.5.2（PortAudio V19.7.0-devel） | 系统输出设备播放 |
| streamlit | 1.45.1 | 阶段 1 最小验证页面 |
| pytest | 8.4.1 | 自动化测试（开发依赖） |

`requirements.txt` 和 `requirements-dev.txt` 固定直接依赖；`requirements-lock.txt` 是 `pip freeze` 得到的 45 项完整快照。阶段 1 未安装 WavMark、audiowmark、AudioSeal、EchoSeal 或 PyTorch，避免在进入对应算法阶段前引入无关的大型依赖。

### 2.2 FFmpeg / FFprobe

- 实际安装位置：`.tools\ffmpeg\bin\ffmpeg.exe`、`.tools\ffmpeg\bin\ffprobe.exe`；没有修改系统 PATH，也不需要管理员权限。
- 版本：`ffmpeg version 6.0-essentials_build-www.gyan.dev` 与 `ffprobe version 6.0-essentials_build-www.gyan.dev`。
- 来源：PyPI 的 `ffmpeg-binaries==1.1.0` Windows 64 位轮子，内置 Gyan.dev 的 FFmpeg 6.0 essentials 静态构建，含 GPL v3 组件。许可证与说明已复制到 `.tools\ffmpeg\LICENSE-ffmpeg-binaries.txt`、`README-ffmpeg.txt`。
- 安装包 SHA-256：`8d5fbaf2d28fcc72e8d2c22628977cf8863641592c9ec15358290490f9195b9e`。`scripts/install_ffmpeg.py` 在解压前核对此值，只提取 `ffmpeg.exe`、`ffprobe.exe` 和说明/许可文件。
- 安装脚本 `scripts/install_ffmpeg.ps1` 已再次执行验证幂等性：输出 `[skip] FFmpeg 6.0 / FFprobe 6.0 已安装`。

> 版本选择说明：最初尝试固定下载 Gyan.dev 的 FFmpeg 9.1 essentials 压缩包，但 GitHub Release 在本机网络下多次降到约每秒数 KB 或停滞，未完成下载。为了保证依赖可获取、可校验、可重复，改用上述通过 PyPI 获取的 6.0 静态构建。它已满足阶段 1 的真实调用；后续若某个算法/滤镜确需更高版本，可在不改业务代码的情况下替换 `.tools\ffmpeg\bin` 或用 `FFMPEG_BINARY`/`FFPROBE_BINARY` 指向其他版本。该限制不影响本报告已经通过的基础调用结论。

## 3. 自动化测试

执行命令（项目根目录）：

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

最终原始输出保存在 `results/stage1_pytest.txt`。汇总：

| 测试文件 | 通过 | 失败 | 实际覆盖内容 |
|---|---:|---:|---|
| `tests/test_audio_io.py` | 16 | 0 | float32 单声道写入/读回；文件头元数据；双声道 PCM_24 写读；单声道返回形状；父目录自动创建并替换旧文件；不存在/错误后缀；损坏文件及伪装成 WAV 的 FLAC；6 组非法写入参数；播放委托给 `sounddevice` 并等待；非阻塞播放；播放设备异常包装 |
| `tests/test_ffmpeg_utils.py` | 9 | 0 | 定位本地 ffmpeg/ffprobe 并读取版本；真实 FFmpeg 用 lavfi 生成 WAV；FFprobe JSON 探测；真实重采样并混合为单声道 WAV；非零退出码及 stderr；`check=False`；待探测文件不存在；环境变量覆盖与错误提示；缺失工具的可操作错误；拒绝整段字符串命令和空参数 |
| `tests/test_app.py` | 1 | 0 | 用 Streamlit 官方 `AppTest` 无头执行 `app.py`；无异常、标题正确、阶段说明清楚、真实检测到“FFmpeg 已就绪” |
| **合计** | **26** | **0** | 最终一次完整运行（清理临时文件后重跑）：`26 passed in 1.57s` |

测试说明：

- WAV 读写测试在 pytest 的临时目录中使用确定性生成的正弦数组；不依赖外部版权音乐或联网素材。
- FFmpeg 测试运行真实子进程，不 mock ffmpeg.exe/ffprobe.exe。用 `ffprobe` 验证生成文件为 `pcm_s16le`、44100 Hz、2 声道，随后用 `extract_audio` 处理为 16000 Hz、单声道、PCM_16 WAV，再由 `soundfile` 读回 4000 帧。
- 音频播放封装单元测试用 monkeypatch 验证参数与异常包装；真正打开 Windows 声卡的验证另见下一节的独立冒烟测试，二者没有混为一项。

### 3.1 首轮测试失败与修复记录

第一次完整运行结果为 `25 passed, 1 failed`。失败仅出现在新增的页面测试：断言把“阶段 1”误要求出现在 `st.info` 的正文中，但页面把它放在 `st.caption`，而 `st.info` 明确写了“尚未实现……”。该页面本身没有抛出异常。修正测试改为检查 `caption` 的阶段标识以及 `info` 的“尚未实现”说明后，完整重跑得到 `26 passed`。没有为了通过测试而删去页面提示。

## 4. 真实冒烟测试

执行命令：

```powershell
.\.venv\Scripts\python.exe .\scripts\check_environment.py --play
```

原始输出保存在 `results/stage1_environment_check.txt`；运行时间 2026-12-26 19:29:01 +0800。关键结果：

| 检查 | 实际结果 |
|---|---|
| WAV 写入/读回 | 48000 Hz，1 声道，21600 帧，0.450 s，PCM_16；最大绝对误差 0.00003050；生成 `data/originals/stage1_demo_tone.wav` |
| 默认输出设备 | `sounddevice.query_devices(kind="output")` 返回“扬声器 (Realtek(R) Audio)”，默认采样率 44100 Hz；Windows 的 AudioSrv、AudioEndpointBuilder 均在运行，Realtek 设备状态 OK |
| 硬件播放 | `play_wav(... blocking=True)` 真实调用输出设备，0.450 s 测试音在 0.833 s 后阻塞返回；另外对 16000 Hz、0.2 s 单声道临时 WAV 调用也成功返回 0.2 |
| FFmpeg 版本 | `ffmpeg version 6.0-essentials_build-www.gyan.dev`；`ffprobe version 6.0-essentials_build-www.gyan.dev` |
| FFmpeg 生成 | `lavfi` 的 `sine=frequency=660:sample_rate=44100:duration=0.25` 经 FFmpeg 生成 0.25 s 双声道测试 WAV |
| FFprobe 探测 | 返回 JSON 中包含 1 条 audio 流，`codec_name=pcm_s16le`、`sample_rate=44100`、`channels=2` |
| 重采样/混音并读回 | `extract_audio(... sample_rate=16000, channels=1)` 输出 PCM_16 WAV；本模块读回 16000 Hz、1 声道、4000 帧、峰值 0.0885 |
| 最终结果 | 脚本打印 `=== 全部阶段 1 冒烟检查通过 ===`，退出码 0 |

冒烟产物位于 `results/stage1_smoke/` 与 `data/originals/`，均为本次实际运行生成；按 `.gitignore` 不提交到 Git。

### 4.1 Streamlit 实测

启动命令：

```powershell
.\.venv\Scripts\python.exe -m streamlit run .\app.py --server.headless true --server.port 8501 --server.address 127.0.0.1 --browser.gatherUsageStats false
```

- `GET http://127.0.0.1:8501/_stcore/health`：HTTP 200，正文 `ok`。
- `GET http://127.0.0.1:8501/`：HTTP 200，返回 Streamlit 页面壳（1837 字节）。
- `AppTest` 已真实执行页面脚本并确认“FFmpeg 已就绪”、无异常；测试分别见 `tests/test_app.py`。
- 验证后已停止临时服务，确认 8501 端口关闭。没有用浏览器自动化去点击上传控件，所以“浏览器内实际点击上传并听到声音”属于尚未人工操作验证的部分；后端 `read_wav`/`get_wav_info`、硬件 `play_wav` 与页面脚本渲染均已分别实测。页面本身已有上传校验和 `st.audio` 播放分支，后续可在浏览器中做人工界面验收。

## 5. 环境准备中发现并处理的问题

1. **系统执行策略阻止直接运行新建的 `.ps1` 脚本**：使用 `powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\install_ffmpeg.ps1` 仅对这一次进程放宽，不改注册表或全局策略。
2. **Windows PowerShell 5.1 对 UTF-8 无 BOM 的中文脚本解析错误**：PowerShell 包装脚本改为纯 ASCII，所有中文安装逻辑放到 Python 3 UTF-8 源文件，已实际运行成功。`requirements*.txt` 的注释也改成 ASCII，因为本机 pip 24.0 读取中文备注时出现 GBK 解码错误。
3. **GitHub Release 下载不稳定**：从单连接下载、续传到分段并发均遇到停滞/限速；最终采用 PyPI 的 `ffmpeg-binaries==1.1.0` 轮子，固定版本与 SHA-256 校验，解压白名单文件并实际检查版本，解决了依赖获取问题。失败尝试的临时文件已清理，未影响最终安装。
4. **首次完整 pytest 有 1 项断言不符合页面实际结构**：已修正测试并全量重跑通过，记录见 3.1。

## 6. 已知限制与下一步

- 当前仅有环境与基础模块。`src/watermark`、`src/attacks`、`src/database`、`src/evaluation` 只是占位包，没有算法实现，也没有任何提取成功率、BER、SNR 或鲁棒性结论。
- 播放验证证明 Windows 输出设备调用成功；未进行主观听感、音量合适度或长音频播放稳定性评价。
- FFmpeg 6.0 essentials 发布于 2023 年，满足当前 WAV/常见音视频编解码与滤镜需求；未来若某依赖需要更高 API/编码器，需按 2.2 节说明替换，并重跑 FFmpeg 集成测试。
- 根据本地 `technical_plan.md` 的阶段顺序，下一步是阶段 2“Baseline 算法验证”（安装并验证 WavMark、实现最小嵌入与盲提取），不是继续在阶段 1 加入复杂算法。开始前应先确认当前环境结论，并单独处理模型权重/网络可用性。

## 7. 可重复性

```powershell
cd E:\Project\GraduationProject\audio_watermark_project
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe .\scripts\check_environment.py --play
```

如换机器，按项目 `README.md` 第 3 节创建 `.venv`、安装 `requirements-dev.txt`、运行 `install_ffmpeg.ps1`，再执行上述两条命令。所有结论均来自本机上述实际命令输出，未编造数据。
