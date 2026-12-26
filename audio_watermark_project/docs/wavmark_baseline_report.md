# 阶段 2：WavMark Baseline 集成与首轮真实实验记录

- 实验日期：2026-12-26（Asia/Shanghai）
- 版权编号：`MUSIC001`
- 范围：阶段 2“Baseline 算法验证”的嵌入、盲提取、MP3 重编码与速度变化初步测试
- **归属声明：水印算法、预训练模型、同步和冗余机制属于第三方 WavMark；本项目只完成编号适配、工程封装、FFmpeg 干扰编排和真实测试，不将其包装成自主算法。**

## 1. 第三方来源、许可证与模型

| 项目 | 记录 |
|---|---|
| 算法/项目 | WavMark（AI-based Audio Watermarking Tool） |
| GitHub | https://github.com/wavmark/wavmark |
| 阅读的源码提交 | `6ab3bf7ce0679e5b5cfeff3a62e8df9cd2024b37`（main，2024-01-07） |
| PyPI 安装版本 | `wavmark==0.0.3`（官方安装方式 `pip install wavmark`） |
| 许可证 | MIT（仓库及 wheel 元数据 `License :: OSI Approved :: MIT License`） |
| 论文 | Guangyu Chen, Yu Wu, Shujie Liu, Tao Liu, Xiaoyong Du, Furu Wei. *WavMark: Watermarking for Audio Generation*. arXiv:2308.12770, 2023 |
| 模型仓库 | Hugging Face `M4869/WavMark`，仓库 revision `0ad3c7b74f641bddb61f6b85cdf2de0d93a5bfef` |
| 使用的官方权重 | `step59000_snr39.99_pesq4.35_BERP_none0.30_mean1.81_std1.81.model.pkl`，10,019,039 字节 |
| 权重 SHA-256 | `7a3d873d115c2c644685fb4cf109bdb299718296b88c871d3cf1c8e4cbc13144`（Hugging Face LFS 元数据与本机实测一致） |
| 本地缓存 | `.tools/huggingface/hub/models--M4869--WavMark/`（不提交到 Git） |

阅读的官方源码（源码目录的 Git 克隆只保存在本机 `.tools` 供研究，没有复制进项目源代码）：

- `src/wavmark/__init__.py`：`load_model`、`encode_watermark`、`decode_watermark` 三个公开 API；
- `src/wavmark/utils/wm_add_util.py`：嵌入分块、SNR 检查、重复嵌入；
- `src/wavmark/utils/wm_decode_util.py`：滑窗检测、固定模式过滤、负载平均；
- `src/wavmark/utils/file_reader.py`：仅支持单声道 16 kHz 的思路，多声道取第一声道、用 resampy 重采样；
- `src/wavmark/models/`：`Model`、`Hinet` 等 PyTorch 网络结构，均由第三方提供；
- `pyproject.toml`、`LICENSE`、`README.md`：依赖、MIT 许可、官方 Basic Usage。

仓库附带的官方示例 `example.wav`（MIT 仓库素材）已保存为项目固定测试夹具 `tests/assets/wavmark_example.wav`，来源、提交和 SHA-256 见 `tests/assets/README.md`。它是第三方公开素材，不是本项目录制。

## 2. 安装环境与模型加载

实际安装（在阶段 1 同一个 `.venv` 中，重新执行并按实测可行版本固定）：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

WavMark 及其声明依赖在 Windows / Python 3.11.9 下解析并安装的版本：

| 包 | 实际版本 | 说明 |
|---|---|---|
| wavmark | 0.0.3 | 官方 PyPI 包；官方模型和核心 API |
| torch | 2.11.0+cpu | WavMark 运行所需；本次实际使用 CPU |
| torchaudio | 2.11.1+cpu | WavMark 声明的依赖；本 Baseline 核心路径未直接调用 |
| librosa / resampy | 0.11.0 / 0.4.3 | 官方依赖；非 16 kHz 预处理使用 resampy |
| huggingface-hub | 2.8.0 | 下载并缓存官方权重 |
| tqdm | 4.70.2 | 官方进度条依赖 |
| numpy / scipy / numba | 2.2.6 / 1.17.1 / 0.68.1 | 由安装/现有环境解析并锁定 |

`pip check` 实测 `No broken requirements found.`。完整传递锁定见 `requirements-lock.txt`。

本机有 NVIDIA GeForce RTX 4060 Laptop GPU（驱动可用），但本次从 PyPI 安装的 `torch 2.11.0+cpu` 为 CPU 构建，`torch.cuda.is_available()` 实测为 `False`。因此本报告的耗时均为 CPU 实测；没有伪称 GPU 加速结果。若后续需要加速，可另装匹配的 CUDA 版 PyTorch 并复测，不能把 CPU 耗时当作最终性能上限。

实测模型加载（`WavMarkBaseline.load()` → 官方 `wavmark.load_model(path=...)`）：

- 官方 `load_model` 默认通过 `hf_hub_download` 下载上述权重，用 `torch.load(..., map_location="cpu")` 读取 state_dict，构建 `Model(16000, num_bit=32, n_fft=1000, hop_length=400, num_layers=8)` 并 `eval()`；
- 本项目先把权重下载到 `.tools` 缓存并校验 SHA-256，再把本地路径传给官方 `load_model(path=本地文件)`，避免每次重新下载；
- 实际加载模型 2,481,712 个参数，设备 `cpu`，已完成 `eval`；进程内加载约 0.624 秒。

## 3. 官方算法接口的事实（仅说明第三方实现）

以下来自上述 WavMark 0.0.3 源码，不是本项目的创新点：

1. **负载容量**：官方 `encode_watermark(model, signal, payload)` 接收 16 bit `payload`；内部把 `fix_pattern` 的前 16 bit 固定识别模式与 16 bit 自定义负载拼成 32 bit。`decode_watermark` 默认只返回后 16 bit 自定义负载。
2. **分块重复嵌入**：官方 `encode_watermark` 使用 `num_point=16000`、`shift_range=0.1`，每块共 `16000 + int(16000×0.1)=17600` 个采样；只改每块前 16000 点，后 1600 点为偏移区，保持原样。最后不足 17600 点的尾部原样保留。相同水印重复嵌入各有效段。
3. **官方 SNR 约束**：`min_snr=20`、`max_snr=38`。分段首次编码后的 SNR < min_snr 时跳过该段；否则迭代嵌入直到 SNR < max_snr，或超过 10 次。官方返回值 `info` 包含 `time_cost`、`encoded_sections`、`skip_sections`，API 外层再计算整段 `info["snr"]`。
4. **官方滑窗盲检测**：`decode_watermark` 的默认 `decode_batch_size=10`；`shift_step=int(0.1×16000×0.5)=800` 个采样（50 ms），在待检测音频上以 16000 点为窗、800 点为步长批量检测。只有恢复的前 16 bit 与固定模式完全相同的窗口才进入候选；然后对候选窗口的后 16 bit 按 0.5 阈值求平均。若没有候选返回 `None`，`info["results"]` 为空。
5. **官方音频要求**：README 要求单声道 16 kHz WAV；自带 `file_reader` 在多声道时只取第一声道，其他采样率用 resampy 重采样。本集成遵循这一事实，没有另造同步算法。

本项目自己的适配只有：

- `src/watermark/copyright_id.py`：把 `MUSIC000~MUSIC999` 的三位数字编号映射成 0~999 的无符号整数，再写成长度 16 的大端 bit 数组。`MUSIC001 → 1 → 0000000000000001`。这是有限编号适配，不是通用文本编码；任意字符串需未来数据库用已登记代码查表。
- `src/watermark/wavmark_baseline.py`：只调用官方 `load_model/encode_watermark/decode_watermark`，做输入格式校验、缓存/哈希校验、调用适配、输出保存与结果整理；没有复制或改写 WavMark 核心代码。
- `scripts/stage2_wavmark_experiment.py`：真实嵌入/提取和 FFmpeg 干扰实验编排、结果落盘；不是正式自主算法模块。

## 4. 集成后的可运行 API

```python
from src.watermark import WavMarkBaseline

baseline = WavMarkBaseline()                 # 构造时不加载模型
embed = baseline.embed_file(
    "input.wav", "watermarked.wav", "MUSIC001"
)                                            # 官方 encode_watermark -> PCM_16 WAV

extracted = baseline.extract_file("watermarked.wav")
# 仅接收待检测 WAV；不接收原始音频、预期编码或预期负载。
# extracted.status / detected / copyright_id / payload / matched_windows / elapsed_seconds
```

边界行为：

- WavMark 默认分块要求至少 17600 个 16 kHz 采样（1.100 s）；更短音频在加载模型前抛出中文 ValueError，避免官方 `assert len(output_chunks)>0` 的晦涩错误。
- 输入多声道取第一声道；非 16 kHz 会用 resampy 转成 16 kHz；输出统一是单声道 16 kHz PCM_16 WAV。原始文件不被覆盖。
- WavMark 写入后的峰值若超过 PCM_16 的 [-1,1]，封装层会报错而不是偷偷削波；本次官方样例原峰值 0.440796，输出 0.443024，无需削波。
- 提取到的位无法映射到允许的 MUSIC 编号时返回 `status="invalid_code"`；没有固定模式候选时 `detected=False`、`copyright_id=None`，不会伪造字符串。
- `ExtractionResult` 的 `raw_info["results"]` 保留第三方原始候选窗口；落盘 JSON 只选必要字段，避免把 numpy 对象写成不合法的 JSON。

## 5. 真实实验设计

命令：

```powershell
.\.venv\Scripts\python.exe .\scripts\stage2_wavmark_experiment.py
```

输入基线：WavMark 官方仓库 `example.wav`，本地 `tests/assets/wavmark_example.wav`。实测属性：16000 Hz，1 声道，128320 帧，8.020 s，PCM_16，峰值 0.440796，SHA-256 `4135e6329b4e83938a8f1aec4e18607ce9c198a582c59af771fd5531dacf01f3`。本次只使用这一条公开样例；未把它说成音乐、语音识别数据或自主录制数据。

条件：

1. `unwatermarked_control`：原始未加水印音频，作为阴性对照，目标是“不检测到”；
2. `clean`：WavMark 水印 WAV，不做攻击；
3. `mp3_128kbps`：FFmpeg `libmp3lame`、CBR 128 kbps 重编码成 `.mp3`，再用 FFmpeg 解码为 16 kHz 单声道 PCM_16 WAV 供 WavMark 读取；`ffprobe` 实测 codec=`mp3`，bit_rate=`128000`；
4. `speed_0.95x`：FFmpeg `atempo=0.95`（音量滤波类速度变化，保持音高），输出 16 kHz 单声道 PCM_16 WAV，实测 134515 帧、8.4071875 s；
5. `speed_1.05x`：FFmpeg `atempo=1.05`，实测 121741 帧、7.6088125 s。

成功判定：对含水印样本，要求 WavMark 检测到候选窗口、恢复的全部 16 bit 等于预期 16 bit，并且按编号适配得到的版权 ID 等于 `MUSIC001`；对阴性对照，要求未检测到。BER 只对“检测到并有 16 bit 恢复负载”的样本计算：错误位数 / 16×100%。未检测到时负载为空，BER 记为 `null`，不伪造 0 或 100%。提取程序只接收待检测路径；与预期 ID 的比较在提取返回之后进行。

## 6. 实际结果

### 6.1 嵌入阶段（真实 WavMark 调用）

| 指标 | 实测值 |
|---|---|
| 版权编号/负载 | MUSIC001 / 16 bit `0000000000000001` |
| 输入 → 输出格式 | PCM_16 单声道 16 kHz → PCM_16 单声道 16 kHz |
| 输入/输出帧数、时长 | 128320 帧、8.020 s → 128320 帧、8.020 s |
| 峰值 | 0.440796 → 0.443024 |
| WavMark 嵌入耗时（CPU） | 3.350302 s |
| encoded_sections / skipped_sections | 7 / 0 |
| WavMark 返回的整段 SNR | 37.0710716 dB |
| 落盘 PCM_16 后，输出相对原始输入实测 SNR | 37.0696316 dB |
| 输出 SHA-256 | `f54d840ba92d4b4d52729e71fb143ecdc27ca6adc8bdc0eca5897237d94528c6` |

SNR 只是信号失真指标，不能单独证明“听不出来”；本阶段没有 PESQ、POLQA 或主观听感评价。

### 6.2 盲提取与首轮干扰结果（真实 WavMark + FFmpeg）

| 条件 | 检测到? | 提取到的版权 ID | 恢复的 16 bit | 错误位数 | BER | 匹配窗口数 | 提取耗时(CPU) | 成功? |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 原始未加水印对照 | 否 | null | null | 不适用 | null | 0 | 35.969956 s | 是（正确未检出） |
| 正常水印 WAV | 是 | MUSIC001 | `0000000000000001` | 0 | 0% | 33 | 36.383099 s | 是 |
| MP3 128 kbps 重编码后 | 是 | MUSIC001 | `0000000000000001` | 0 | 0% | 35 | 34.389849 s | 是 |
| 速度 0.95x | 是 | MUSIC001 | `0000000000000001` | 0 | 0% | 33 | 36.363854 s | 是 |
| 速度 1.05x | 是 | MUSIC001 | `0000000000000001` | 0 | 0% | 28 | 32.533948 s | 是 |

解释与限制：

- 4 个含水印条件（正常、MP3、两个速度）本轮均恢复正确版权编号，本轮提取成功率 4/4、检测 4/4，恢复负载 BER 均为 0%；仅一条 8.02 s 样例、一个 MP3 码率、两个速度因子，不能外推为对所有音乐或更强攻击的鲁棒性保证。
- 原始未加水印样例匹配窗口数为 0，未出现误报；但只有一条阴性样本，不能据此估计稳定的误报率。
- BER 的 null 表示未通过固定 16-bit 同步模式而没有可用恢复负载，表示“检测失败”，不等同于 BER=0%，也没有用虚假的 100% 替代。
- 提取耗时是 `WavMarkBaseline.extract_file()` 内部一次官方 `decode_watermark` 的墙钟耗时（含模型推理与 Python 开销，不含脚本启动和加载模型）；每次约 32.5~36.4 s，CPU 推理明显慢于嵌入。脚本总耗时 184.636 s，含加载、嵌入、阴性对照、生成攻击、四次含水印提取和写日志。
- 速度变化使用 FFmpeg `atempo`，它保持音高、改变时长；没有测试简单重采样变速、更强速度变化或其他音频软件算法，结论不能外推到未测条件。
- 没有测试 AAC、裁剪、混音、噪声、时间偏移等其余攻击；这些属于后续阶段，不是本次“已通过”。

## 7. 保存的原始证据与复现

本轮实验产物根目录（本机，不提交 Git）：`results/stage2_wavmark/MUSIC001/`。

目录与文件：

| 路径（相对实验根目录） | 内容 |
|---|---|
| `artifacts/MUSIC001_original.wav` | 保存的输入副本（256684 字节） |
| `artifacts/MUSIC001_watermarked.wav` | WavMark 输出（256684 字节） |
| `artifacts/attacks/MUSIC001_mp3_128kbps.mp3` | 真实 MP3 攻击输出（130220 字节） |
| `artifacts/attacks/MUSIC001_mp3_128kbps_decoded.wav` | FFmpeg 解码后用于盲提取的 16k 单声道 WAV（256718 字节） |
| `artifacts/attacks/MUSIC001_speed_0.95x.wav` | atempo=0.95 攻击输出（269108 字节） |
| `artifacts/attacks/MUSIC001_speed_1.05x.wav` | atempo=1.05 攻击输出（243560 字节） |
| `embedding.json` | 编号/负载、输入输出哈希、音频属性、嵌入参数、SNR/耗时/段数 |
| `attacks.json` | FFmpeg 攻击参数、编码信息、时长/帧数、产物哈希、耗时 |
| `extractions/clean.json`、`mp3_128kbps.json`、`speed_0.95x.json`、`speed_1.05x.json` | 每个条件的提取结果、恢复位、匹配窗口位置、耗时、错误位数/BER/成功标志 |
| `extractions/unwatermarked_control.json` | 阴性对照结果 |
| `summary.csv`、`summary.json` | 以上结果的机器可读汇总 |
| `environment.json` | Python、WavMark、Torch、FFmpeg 版本、设备、官方模型身份等运行环境 |
| `run.log` | 本次实际运行逐步日志（含阶段开始/结束、时间、原始输出属性、每条件实际判定） |

这些原始输入、输出、提取 JSON 和日志均实际存在；它们因数据和结果目录规则不提交到 GitHub，GitHub 上提交本报告、代码、固定测试夹具与锁定依赖。再次运行同一脚本会按当前硬件/模型重新生成上述结果并覆盖旧文件；报告中的数值来自 2026-12-26 本轮真实输出。

复现实验与测试：

```powershell
cd E:\Project\GraduationProject\audio_watermark_project
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe .\scripts\stage2_wavmark_experiment.py
```

自动化测试汇总（最终完整输出保存在本机 `results/stage2_pytest.txt`）：

- 原有阶段 1 测试 26 项全部通过；
- 新增 `tests/test_copyright_id.py` 22 项全部通过（MUSIC000/001/042/999 往返、MUSIC001 精确位串、非法编号/长度/位值/越界拒绝等）；
- 新增 `tests/test_wavmark_baseline.py` 3 项全部通过（官方夹具哈希、非法输入不加载模型、真实官方模型对合成 1.2 s 音频的未加水印阴性对照 + MUSIC001 嵌入 + 纯接口盲提取 + 重复提取）；
- 总计 **51 passed，0 failed**（详见运行输出；这是测试集合数量，不等于鲁棒性准确率）。

真实实验运行原始控制台输出另保存在本机 `.tools/wavmark_research/experiment_console.txt`，脚本自身日志 `run.log` 含相同关键事件。未编造、未修改任何实测数值。

## 8. 当前结论与下一步边界

阶段 2 的验收“输入 WAV 和版权编号，生成水印音频，并从中恢复正确水印信息”已由真实 WavMark 0.0.3 模型和 `MUSIC001` 实测满足；正常、MP3 128 kbps、0.95x、1.05x 的首轮结果如 6.2 节。该结论仅针对第三方 Baseline，不是自主算法的鲁棒性结论。

按项目计划，下一步才进入阶段 3“自主跨帧算法”：设计本项目自己的分帧/帧同步/冗余/纠错并在裁剪、偏移等条件下测试。此阶段没有提前实现或宣称这些自主机制。WavMark 仅作为“路线 A”的公开第三方 Baseline，保留其 MIT 许可、作者、论文与模型来源；项目总计划提到的 audiowmark、AudioSeal、EchoSeal 尚未集成。
