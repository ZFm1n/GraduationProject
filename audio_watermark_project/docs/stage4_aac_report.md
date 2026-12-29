# 阶段 4 首次 AAC / MP4 往返验证

算法基准为本地提交 30ba001。阶段 1 环境和工具提交 ef21dc8，阶段 2 WavMark 基线提交 6a0da0e。此次全量测试 56 项通过。对原阶段 3 的 24 组正负样本再次运行固定版与自适应版，逐条与历史输出核对。阶段 1–3 的工程成果已有提交记录，学校审题、周志与材料验收需单独核实。

## 数据与结果

直接读取配对实验留存的 4 秒、16 kHz 单声道 WAV。每个素材有一份原音频和一份自主算法含水印音频。FFmpeg 将每份编码一次为 AAC-LC（M4A 容器、目标 96 kbps），再与 640×360、25 fps 的 H.264 测试画面合成 MP4，两条流均直接复制。音频提取到独立 WAV 后，检测器仅接收该文件。最后才对照预期编号评分。

| 素材 | WAV 盲提取 | AAC 解码后 | MP4 抽轨后 | 阴性误报（3 条路径） |
|---|---|---|---|---|
| example | MUSIC001 | MUSIC001 | MUSIC001 | 0/3 |
| Alarm01 | MUSIC002 | MUSIC002 | MUSIC002 | 0/3 |
| Alarm05 | MUSIC003 | MUSIC003 | MUSIC003 | 0/3 |
| Ring03 | MUSIC004 | MUSIC004 | MUSIC004 | 0/3 |
| 正确恢复 / 阳性 | 4/4 | 4/4 | 4/4 | 0/12 |

全部阳性由固定间距路径恢复。8 份 MP4 均通过双流解码检查，AAC 与对应 MP4 抽轨的 PCM 校验值 8/8 相同。音轨标称时长均为 4 秒，原 WAV 为 64000 点，AAC 解码与 MP4 抽轨均为 64512 点。FFprobe 实测速率约 59.0～78.1 kbps。此结果覆盖一次 AAC 编码和无损封装，素材来自同一回归组。画面采用程序生成，本轮未使用实拍输入或人工试听评分。

## 复现

在项目目录运行以下命令。输入为 results/paired_benchmark 中已保存的 WAV 和 trials.csv。每次执行产生独立时间戳目录。

~~~powershell
.\.venv\Scripts\python.exe scripts/stage4_aac_benchmark.py
~~~

[逐条记录](../results/stage4_aac/20261229_174004_931841/trials.csv)含实际编号、检测路径、耗时、PCM 和文件哈希。[探测信息](../results/stage4_aac/20261229_174004_931841/probe.json)含 FFmpeg 版本、算法目录 Git 对象、音视频流及起止时间。
