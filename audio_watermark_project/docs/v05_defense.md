# V0.5 答辩运行说明

本版演示一条跨帧音频水印业务闭环：登记作品、嵌入版权编号、导出 WAV 与带水印音轨的 MP4，再从成品盲提取编号并查询 SQLite。默认界面只有「登记与导出」和「独立检测」两个操作入口。

## 启动与样例

已安装环境时，在源码目录运行以下命令，用浏览器打开 `http://127.0.0.1:8501`。

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

在新电脑上先安装 Python 3.11，再在同一目录运行以下命令。程序无需账号，默认仅监听本机。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-app.txt
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts\install_ffmpeg.ps1
.\.venv\Scripts\python.exe -m streamlit run app.py
```

使用 `tests/assets/wavmark_example.wav` 或交付包 `samples/未加水印示例.mp4` 开始演示。MP4 示例以该 WAV 为音源，配程序生成的测试画面。素材出处见 [测试素材说明](../tests/assets/README.md)。业务登记默认保存在 `data/registry/works.sqlite3`。

## 现场演示顺序

1. 在「登记与导出」上传原片，填写未登记的编号（例如 `MUSIC731`）、作品名和持有人，下载含水印的 WAV 与 MP4。
2. 打开「独立检测」，上传下载的 MP4。可先改文件名，页面仍应从音轨读回编号和登记资料。
3. 换回未加水印的原片并检测，确认显示「未检出水印」，上一份文件的登记资料已清除。随后可上传无音轨对照片段，展示输入错误提示。

重新演示时可换一个未登记的编号。若想使用独立登记库，在启动前设置 `$env:WATERMARK_REGISTRY_DB = "data/registry/demo.sqlite3"`。

## 核心原理与本版边界

- [跨帧实现](../src/watermark/cross_frame.py)以 16 kHz 单声道处理，每帧 512 点。每个水印包由 13 位同步序列、16 位编号和 16 位校验组成，共 45 帧、1.44 秒。
- [时钟自适应](../src/watermark/frame_clock.py)在固定帧间距提取失败后尝试候选间距。1.44 秒是一个水印包的长度，从任意位置裁下同样时长不一定包含完整包。
- [登记库](../src/database/registry.py)以编号为唯一键，作品名和持有人保存在 SQLite。编号恢复和查库结果可以分别解释。
- 已有独立实验记录了强混音和部分变速漏检。答辩演示用固定样例复现已验证的主流程。[固定回归与系统用例](release_regression_report.md) · [独立初测](independent_validation.md)
