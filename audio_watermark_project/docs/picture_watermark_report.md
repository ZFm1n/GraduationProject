# 视频画面水印原型验收

在“登记与导出”选择“视频画面”，上传有声或无声 MP4，填写版权编号及可选的自定义短文本。文本上限为 48 个 UTF-8 字节，普通汉字约 16 个，实际容量取决于字符编码。编号与文本均写入画面。独立检测也选择“视频画面”，检测器从视频帧恢复两项内容，随后按编号查 SQLite。没有音轨也走同一画面检测路径。

算法在若干亮度块的 DCT 系数间施加小幅调制，保留色度内容，不叠印文字、图案或遮挡。8 位 SDR 成品重新编码为 H.264，输入音频如有则复制到输出。可变帧率输出按平均帧率规范化。超小画面与仅靠旋转元数据呈现方向的视频由界面明确拒绝。HDR 支持范围见下文。

## 验收结果

同一个 640×360 测试视频带原音轨和通过 FFmpeg 剥离音轨后分别测试。剥离音轨使用视频流复制。自定义文本为“青岛·校园影像”。

| 输入及处理 | 输出音轨 | 盲提取结果 |
|---|---|---|
| 原始片段、有声 | 有 | 未检出 |
| 有声原片嵌入后 | 有 | MUSIC751，中文文本正确 |
| 有声原片嵌入后去音轨 | 无 | MUSIC751，中文文本正确 |
| 原始片段去音轨、尚未嵌入 | 无 | 未检出 |
| 从无声片段直接嵌入 | 无 | MUSIC752，中文文本正确 |

与各自原片对比，有声路径为 48.01 dB PSNR 和 0.9897 SSIM，无声路径为 48.04 dB 和 0.9898。FFmpeg 指标包含嵌入与重新编码产生的变化，代表这段素材的实际保真度。抽帧并排检查没有可见叠字或遮挡，平坦色块可见轻微像素差异。未进行多素材主观观看评分或平台转码强度测试。

Edge 验收通过新页面直接给无声视频嵌入，下载 MP4 后清除其音轨并上传，显示 MUSIC752、登记记录及中文水印文本。换成未加水印的无声原片显示未检出。原先的音轨登记导出与盲提取浏览器流程也通过。

[逐条数据](../results/picture_watermark/verified/evidence.json) · [画面对照，左原右水印](../results/picture_watermark/verified/frame_compare.png) · [无声视频浏览器检测](../results/streamlit/1798613524403/picture-detected.png)

在项目目录运行 scripts/verify_picture_watermark.py，传入 MP4 输入和一个新的输出目录，可复现数据。

## HDR 导出与浏览器回传验收

支持 10 位 4:2:0、BT.2020 非恒定亮度矩阵的 HDR10（PQ）与 HLG MP4。导出采用 HEVC Main 10，直接在 10 位亮度平面写入水印，保留输入的亮度传递函数、色域、范围和已有的 HDR10 静态元数据。检测到 HDR10+ 或杜比视界动态元数据时会拒绝导出，这两种格式暂不支持。

在 Edge 上传一段程序生成的 4 秒无音轨 HDR10 测试片（640×360、24 帧/秒），涵盖暗部、亮部和色彩变化。下载 MP4 成品后，在新浏览器会话上传检测，页面查到登记、正确恢复编号 `MUSIC753` 与自定义文本「青岛·高动态影像」，耗时 0.21 秒。上传无水印原片未检出水印，耗时 0.17 秒。

| 检查项 | 输入与导出成品的实测值 |
|---|---|
| 位深及编码 | HEVC Main 10，10 位 4:2:0 |
| 色域、矩阵及范围 | BT.2020、BT.2020 非恒定亮度、有限范围 |
| 亮度曲线 | PQ（SMPTE ST 2084） |
| HDR10 静态元数据 | 母版显示色度坐标相同，母版亮度 0.005～1000 cd/m²，MaxCLL 和 MaxFALL 分别为 1000 和 400 cd/m² |
| 成品相对原片的编码域 PSNR | 平均 49.44 dB，亮度 47.85 dB |

PSNR 包含水印与重编码的差异。此次对浏览器流程和编码参数作了核验，未在 HDR 显示器上做主观观看测试。HDR10 和 HLG 的编号、文本及色彩参数均通过自动化往返测试，全量 66 项通过。可用 `HDR_VIDEO_PATH` 指定输入，并运行 `scripts/verify_streamlit.cjs` 重跑浏览器测试。

[HDR10 原片](../results/hdr_picture/source.mp4) · [含水印成品](../results/streamlit/1798617788931/picture.mp4) · [浏览器检测结果](../results/streamlit/1798617788931/picture-detected.png) · [媒体参数与 PSNR](../results/hdr_picture/evidence.json)

## 实拍 HDR 与短视频格式复验

使用 [CHUG 的 Nature 样本](https://github.com/shreshthsaini/CHUG#-sample-videos-direct-playback)，实拍田野，10 秒，1280×720，30 帧/秒，无音轨。项目内按 CC BY-NC 4.0 保存测试原片。用 Edge 登记并嵌入后下载 MP4，在新浏览器会话重新上传，成功恢复 `MUSIC753` 和「青岛·高动态影像」，查库耗时包含在 0.40 秒内。原片未检出，耗时 0.57 秒。

| 导出核验 | 实测 |
|---|---|
| HDR 参数 | 导出前后均为 HEVC Main 10、10 位 4:2:0、有限范围、BT.2020 和 PQ，已有静态元数据一致 |
| 抽样线性亮度 | 每秒取一帧，共 10 帧。平均亮度 184.37 → 184.30 cd/m²，第 99 百分位 600.66 → 600.76 cd/m²，逐像素平均绝对差 2.81 cd/m² |
| 色彩与画面差异 | ΔE ITP 中位数 2.11，第 95 百分位 7.40。全片编码域 PSNR 48.42 dB |
| 抽帧对照 | 同参数映射至 SDR 后，第 4 秒画面未见明显整体变亮、变暗或偏色，局部像素存在差异。未做实体 HDR 屏观看测试 |

[样本与许可](../../测试用例/视频素材来源.md) · [含水印成品](../results/streamlit/1798618296054/picture.mp4) · [浏览器回传截图](../results/streamlit/1798618296054/picture-detected.png) · [抽帧对照图，左原片右成品](../results/hdr_real/preview.png) · [亮度与颜色逐项记录](../results/hdr_real/evidence.json)

参考抖音、TikTok 与 YouTube 的公开投稿规范，兼容性优先的投稿组合是 MP4 封装、H.264 视频和 AAC-LC 音轨。MOV 和 WebM 是其中多家平台接受的备选，YouTube 也列出 Opus 音轨。该判断基于官方推荐与支持范围。[抖音开放平台](https://open.douyin.com/platform/resource/docs/ability/content-management/douyin-publish-solution) · [TikTok 投稿要求](https://developers.tiktok.com/docs/zh-Hans/content-posting-api-media-requirements) · [YouTube 支持的格式](https://support.google.com/youtube/troubleshooter/2888402) · [YouTube 推荐编码](https://support.google.com/youtube/answer/1722171)

项目新增 MOV、WebM 视频输入与 Opus、Ogg 音频输入，支持浏览器上传及本机路径。MOV 和 WebM 可分别用于音轨水印和画面水印，Opus（.opus）及 Ogg（.ogg、.oga）用于音轨水印。视频成品继续使用 MP4。五种新增后缀均通过音轨嵌入、MP4 导出和编号恢复，并通过浏览器与本机路径直接检测对应容器内的水印。全量自动化测试 68 项通过，其中含竖屏旋转 MOV 和带 Opus 音轨的 WebM 画面水印测试。

[格式验收逐条结果](../results/hdr_real/formats/format-results.json) · [新增格式浏览器回传记录](../results/hdr_real/formats/browser-formats.json)

另见 [短视频二次转码前后盲提取对比](platform_transcode_report.md)。
