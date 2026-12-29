# 阶段 4 · SQLite 登记与 MP4 独立检测

登记表以编号为主键，保存作品名、登记持有人、源文件名、算法版本、UTC 登记时间和备注。重复插入返回冲突，查单条与按编号排序的列表均从磁盘读取。检测 MP4 时实际抽取第一条音轨为 16 kHz 单声道 WAV，在临时目录执行自主盲提取，仅在恢复编号后按该编号查库。输出同时包含状态、编号、检测路径与登记记录。处理错误通过独立错误状态返回。

## 实测记录

沿用上轮 4 个阳性与 4 个阴性 MP4，逐文件校验 SHA-256。新建隔离测试库，只登记 MUSIC001、MUSIC003。持有人和作品名为测试数据。每次 CLI 操作单独启动进程。

| 场景 | 输入 | 实际结果 | 核验 |
|---|---|---|---|
| 已登记 | example、Alarm05 阳性 MP4 | 分别恢复 MUSIC001、MUSIC003，返回对应完整登记记录 | 2/2 |
| 未登记 | Alarm01、Ring03 阳性 MP4 | 分别恢复 MUSIC002、MUSIC004，登记记录为空 | 2/2 |
| 重复登记 | 更换作品名、持有人与文件名，再登记 MUSIC001 | 报冲突（退出码 2），重查原记录所有字段一致 | 1/1 |
| 未检出水印 | 四份阴性 MP4 | 均返回未检出，编号与登记记录为空 | 4/4 |
| 查询与列表 | 重新启动进程查询 MUSIC001、MUSIC002 并列出全部作品 | 命中、未登记两种查询正确；列表仅含原先两条完整记录 | 3/3 |

## 使用

在项目目录运行。默认业务库在 data/registry/works.sqlite3。用全局选项 --db 指定另一个库，置于子命令前。

~~~powershell
.\.venv\Scripts\python.exe scripts/copyright_registry.py register MUSIC001 --title "演示作品" --holder "测试持有人" --source-name example.wav
.\.venv\Scripts\python.exe scripts/copyright_registry.py lookup MUSIC001
.\.venv\Scripts\python.exe scripts/copyright_registry.py list
.\.venv\Scripts\python.exe scripts/copyright_registry.py detect results/stage4_aac/20261229_174004_931841/example/positive/export.mp4
.\.venv\Scripts\python.exe scripts/stage4_registry_benchmark.py
~~~

基准脚本在 results/stage4_registry 下每次建立独立目录。本轮目录为 20261229_174327_525388，含 works.sqlite3、trials.csv 和完整的 events.json。全量测试 57 项通过，覆盖并发登记时唯一主键生效和重开数据库后的读取。
