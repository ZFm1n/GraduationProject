# 阶段 4 · Streamlit 登记导出与独立检测验收

从项目目录执行以下命令打开中文界面。

~~~powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

“登记与导出”接收含音轨的 MP4 或 WAV，按 16 kHz 单声道规格嵌入编号，再输出 WAV 和 AAC-LC 音轨的 MP4。MP4 输入沿用原画面，WAV 输入使用纯色画面。成品生成成功后写入 SQLite。“独立检测”从当次上传的文件抽轨，盲提取后查库。业务库默认在 data/registry/works.sqlite3。

## 浏览器实测

在本机 Edge 的两个独立浏览器上下文中运行。测试数据库与业务数据库隔离。采用上轮 example 的无水印 MP4 作为登记源文件和阴性对照。

| 操作 | 实测页面或文件 | 结果 |
|---|---|---|
| 登记 MUSIC731 并下载 | 页面提示已登记并导出，下载 MP4 为 430851 字节 | 通过 |
| 关闭登记会话，另开新会话上传下载件 | 页面显示已登记、MUSIC731、界面验收样例、测试登记人，检测与查询耗时 0.24 秒 | 通过 |
| 在检测会话直接换成同名无水印 export.mp4 | 新文件显示为 419.4 KB，点击检测前旧编号、作品名、持有人和已登记提示均已清除 | 通过 |
| 点击开始检测 | 页面显示未检出水印，耗时 0.59 秒，无上一条登记资料 | 通过 |

本轮为一次配对界面验收。浏览器工具为 Playwright；复测脚本 scripts/verify_streamlit.cjs 需 Node 可加载 playwright，并通过 EDGE_BINARY 指定本机 Edge 可执行文件。脚本为每轮建立新测试库和临时服务，保存导出视频、页面文本和截图。

[阳性页面截图](../results/streamlit/1798592989563/registered.png) · [替换后、检测前的页面文本](../results/streamlit/1798592989563/replaced.txt) · [阴性页面截图](../results/streamlit/1798592989563/negative.png)

首次浏览器上传曾因 Streamlit 使用统计初始化尝试写入受限的用户目录而无法取得上传地址。项目配置关闭可选使用统计后，浏览器上传与新会话验收均成功。
