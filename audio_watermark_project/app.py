"""版权登记、音频水印导出与独立文件检测。"""
import os
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from time import perf_counter

import streamlit as st
from streamlit.components.v1 import html as component_html

from config import DATA_DIR
from src.audio import AudioError
from src.database.registry import DuplicateRegistration, Registry
from src.database.detection import inspect_media
from src.video import FFmpegCommandError, FFmpegError, VIDEO_INPUT_TYPES
from src.video.registered_export import DEFAULT_FORMATS, EXPORT_NAMES, register_export

st.set_page_config(page_title="音频版权工作台", layout="wide")
UI_DIR = Path(__file__).parent / "ui"
ERRORS = (OSError, ValueError, sqlite3.Error, FFmpegError, AudioError)
LOCAL_SOURCE = "本机文件路径"
DISK_EXPORT_THRESHOLD = 200 * 1024 * 1024
LARGE_MEDIA_TIMEOUT = 600
PICTURE_MODE = "视频画面"
PICTURE_EXPERIMENT_ENABLED = os.environ.get("WATERMARK_ENABLE_PICTURE") == "1"
AUDIO_INPUT_TYPES = ("wav", "mp3", "aac", "m4a", "opus", "ogg", "oga", *VIDEO_INPUT_TYPES)
PICTURE_INPUT_TYPES = VIDEO_INPUT_TYPES
EXPORT_MIME = {"wav": "audio/wav", "mp3": "audio/mpeg", "aac": "audio/aac",
               "m4a": "audio/mp4", "mp4": "video/mp4"}


def reset_output(key):
    st.session_state.pop(key, None)


def file_source(prefix, upload_label, output_key, types):
    formats = "、".join(extension.upper() for extension in types)
    changed = dict(on_change=reset_output, args=(output_key,))
    mode = st.radio("文件来源", ["浏览器上传", LOCAL_SOURCE], horizontal=True,
                    key=f"{prefix}_mode", **changed)
    if mode == LOCAL_SOURCE:
        text = st.text_input("本机文件路径", key=f"{prefix}_path",
                             placeholder=(r"例如 D:\视频\样片.mp4" if types == PICTURE_INPUT_TYPES
                                          else r"例如 D:\音频\样片.mp3"), **changed)
        st.caption(f"请粘贴本机文件的完整路径。支持 {formats}。此方式直接读盘，"
                   "不受浏览器单文件上传上限限制。")
        return text.strip(), True
    upload = st.file_uploader(upload_label, type=types, key=prefix, **changed)
    st.caption(f"支持格式：{formats}。")
    return upload, False


def resolve_source(value, local, work, types):
    if local:
        text = value.strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in ('"', "'"):
            text = text[1:-1]
        source = Path(text).expanduser()
        if not source.is_absolute():
            raise ValueError("请输入本机文件的完整路径。")
        if source.suffix.lower().removeprefix(".") not in types:
            formats = "、".join(extension.upper() for extension in types)
            raise ValueError(f"当前模式仅支持 {formats}，请选择相应文件。")
        if not source.is_file():
            raise ValueError("没有找到文件，请检查路径和文件名。")
        return source, source.name
    path = work / ("input" + Path(value.name).suffix.lower())
    path.write_bytes(value.getbuffer())
    return path, value.name


def export_file(source, source_name, work, db, identifier, title, holder, notes, disk_export, picture_text, formats):
    if not disk_export:
        return register_export(source, source_name, work, db, identifier, title, holder, notes,
                               picture_text=picture_text, formats=formats)
    exports = DATA_DIR / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    result_folder = Path(mkdtemp(prefix="watermarked_", dir=exports))
    try:
        return register_export(source, source_name, work, db, identifier, title, holder, notes,
                               output_dir=result_folder, timeout=LARGE_MEDIA_TIMEOUT,
                               picture_text=picture_text, formats=formats)
    except ERRORS:
        # This folder belongs only to the current export.
        for name in EXPORT_NAMES.values():
            (result_folder / name).unlink(missing_ok=True)
        result_folder.rmdir()
        raise


def export_page(db):
    st.header("登记与导出", anchor=False)
    st.caption("选择源文件并填写登记信息，按所选格式生成带水印的文件。")
    changed = dict(on_change=reset_output, args=("product",))
    mode = "音频音轨"
    if PICTURE_EXPERIMENT_ENABLED:
        mode = st.radio("水印写入位置", [mode, PICTURE_MODE], horizontal=True,
                        key="export_watermark_mode", **changed)
    picture_text = None
    if mode == PICTURE_MODE:
        st.caption("支持有声或无声的 MP4、MOV 和 WebM。水印写入画面细节，不叠加可见文字。")
        st.caption("支持 10 位 HDR10 和 HLG，导出保留 HDR 色域和亮度曲线。")
        picture_text = st.text_input("自定义画面水印（选填）", placeholder="例如 青岛·校园影像",
                                     help="最多 48 字节，通常相当于 16 个汉字。版权编号始终一同写入。",
                                     **changed)
    types = PICTURE_INPUT_TYPES if mode == PICTURE_MODE else AUDIO_INPUT_TYPES
    value, local = file_source("source", "源音频或视频", "product", types)
    number_column, title_column = st.columns((2, 3))
    with number_column:
        identifier = st.text_input("版权编号", placeholder="例如 MUSIC001", **changed)
    with title_column:
        title = st.text_input("作品名", placeholder="请输入作品名", **changed)
    holder = st.text_input("登记持有人", placeholder="请输入个人或机构名称", **changed)
    with st.expander("添加备注（可选）"):
        notes = st.text_area("备注", placeholder="填写需要随登记保存的信息", **changed)
    if mode == PICTURE_MODE:
        formats = ("mp4",)
        st.caption("画面水印成品格式：MP4。")
    else:
        formats = st.pills("输出格式", tuple(EXPORT_NAMES), selection_mode="multi",
                           default=DEFAULT_FORMATS, format_func=str.upper,
                           key="export_formats", **changed)
        st.caption("WAV 为无损音频，MP3、AAC、M4A 为压缩音频，MP4 为视频。")
    if st.button("登记并导出", type="primary", disabled=not value or not formats):
        reset_output("product")
        with TemporaryDirectory() as tmp, st.spinner("正在嵌入水印并生成成品"):
            work = Path(tmp)
            source, source_name = resolve_source(value, local, work, types)
            disk_export = local or value.size > DISK_EXPORT_THRESHOLD
            st.session_state.product = export_file(source, source_name, work, db, identifier,
                                                   title, holder, notes, disk_export, picture_text, formats)
    if "product" in st.session_state:
        record, outputs = st.session_state.product
        code = record["copyright_id"]
        st.success(f"{code} 已登记并导出")
        if isinstance(next(iter(outputs.values())), Path):
            st.caption("成品已保存到本机。可复制路径，在文件资源管理器中打开。")
            for kind, path in outputs.items():
                label = "含水印视频" if kind == "mp4" else f"含水印音频（{kind.upper()}）"
                st.text(f"{label}：{path}")
        else:
            if "wav" in outputs:
                st.caption("试听带水印的音轨")
                st.audio(outputs["wav"], format="audio/wav")
            for kind, content in outputs.items():
                st.download_button(f"下载含水印 {kind.upper()}", content,
                                   f"{code}.{kind}", EXPORT_MIME[kind])


def detect_page(db):
    st.header("独立检测", anchor=False)
    st.caption("从音轨盲提取版权编号，并查询本地登记记录。")
    mode = "音频音轨"
    if PICTURE_EXPERIMENT_ENABLED:
        mode = st.radio("检测位置", [mode, PICTURE_MODE], horizontal=True,
                        key="detect_watermark_mode", on_change=reset_output, args=("finding",))
    if mode == PICTURE_MODE:
        st.caption("从视频画面读取版权编号和自定义文本，视频可以没有音轨。")
    types = PICTURE_INPUT_TYPES if mode == PICTURE_MODE else AUDIO_INPUT_TYPES
    value, local = file_source("probe", "上传待检测文件", "finding", types)
    if st.button("开始检测", type="primary", disabled=not value):
        reset_output("finding")
        start = perf_counter()
        with TemporaryDirectory() as tmp, st.spinner("正在检测水印并查询登记"):
            source, _ = resolve_source(value, local, Path(tmp), types)
            if mode == PICTURE_MODE:
                result = inspect_media(source, db, picture=True, timeout=LARGE_MEDIA_TIMEOUT)
            elif local or value.size > DISK_EXPORT_THRESHOLD:
                result = inspect_media(source, db, timeout=LARGE_MEDIA_TIMEOUT)
            else:
                result = inspect_media(source, db)
            st.session_state.finding = (result, perf_counter() - start)
    if not value or "finding" not in st.session_state:
        return
    result, elapsed = st.session_state.finding
    if result["status"] == "registered":
        st.success("检测到水印 · 已登记")
        record = result["record"]
        for label, field in [("版权编号", "copyright_id"), ("作品名", "title"),
                             ("登记持有人", "holder"), ("源文件", "source_name"),
                             ("算法版本", "algorithm"), ("登记时间（世界协调时）", "registered_utc"),
                             ("备注", "notes")]:
            value = record[field]
            if field == "algorithm" and value.startswith("cross_frame@"):
                value = "跨帧水印 · " + value.split("@", 1)[1]
            if field == "algorithm" and value.startswith("picture@"):
                value = "视频画面水印 · 版本 " + value.split("@", 1)[1]
            st.text(f"{label}：{value or '未填写'}")
    elif result["status"] == "unregistered":
        st.warning(f"检测到水印 · 编号 {result['copyright_id']} 未登记")
    else:
        st.info(result.get("reason", "未检出水印"))
    if result.get("custom_text") is not None:
        st.text(f"自定义画面水印：{result['custom_text'] or '未填写'}")
    st.caption(f"检测与查询耗时 {elapsed:.2f} 秒")


def show_context(page):
    if page == "登记与导出":
        items = (
            ("支持的文件", "可使用 WAV、MP3、AAC、M4A、Opus、Ogg，或带音轨的 MP4、MOV 和 WebM。"),
            ("编号格式", "输入 MUSIC 加三位数字，例如 MUSIC001。每个编号只能登记一次。"),
            ("导出位置", "本机路径模式或超过 200 MB 的上传文件，成品直接保存到本机。"
             "较小的上传文件可在页面下载。"),
        )
        heading = "导出说明"
    else:
        items = (
            ("已登记", "恢复了版权编号，并找到对应的本地登记资料。"),
            ("未登记", "恢复了版权编号，登记库里暂时没有对应记录。"),
            ("未检出", "当前文件没有读出有效水印。可换用更完整或更清晰的文件重试。"),
        )
        heading = "如何看结果"
    content = "".join(f'<div class="context-item"><b>{title}</b><span>{detail}</span></div>'
                      for title, detail in items)
    st.html(f'<aside><h3 class="context-title">{heading}</h3>{content}</aside>')


def describe_error(exc):
    if isinstance(exc, DuplicateRegistration):
        return f"{exc}，请换一个版权编号。"
    if isinstance(exc, FFmpegCommandError) and "Stream map '0:a:0' matches no streams" in exc.stderr:
        return "这个视频没有音轨。请选择带音轨的视频，或上传音频文件。"
    if isinstance(exc, FFmpegError):
        return "音视频处理失败。请确认文件可以正常播放，并检查文件格式后重试。"
    if isinstance(exc, AudioError):
        return "无法读取或保存音频，请检查文件格式后重试。"
    if isinstance(exc, sqlite3.Error):
        return "暂时无法访问登记库，请稍后重试。"
    if isinstance(exc, OSError):
        return "文件读取或保存失败，请检查存储空间和访问权限。"
    return str(exc)


st.html(UI_DIR / "workspace.css")
st.html('<div class="workspace-brand"><span class="workspace-icon" aria-hidden="true">'
        '<i></i><i></i><i></i><i></i><i></i></span>V0.5 · 跨帧音频水印</div>')
st.title("音频版权工作台", anchor=False)
st.html('<p class="hero-description">登记作品、为音轨嵌入水印，或从待测文件中查询版权登记。</p>')
page = st.radio("操作入口", ["登记与导出", "独立检测"], key="workspace_nav",
                horizontal=True, label_visibility="collapsed")
main, context = st.columns((2.4, 1), gap="medium")
with main, st.container(key="work_panel"):
    try:
        registry = Registry(Path(os.environ.get("WATERMARK_REGISTRY_DB", DATA_DIR / "registry/works.sqlite3")))
        if page == "登记与导出":
            reset_output("finding")
            export_page(registry)
        else:
            reset_output("product")
            detect_page(registry)
    except ERRORS as exc:
        st.error(f"操作失败：{describe_error(exc)}")
with context, st.container(key="context_panel"):
    show_context(page)
component_html((UI_DIR / "localize.html").read_text(encoding="utf-8-sig"), height=0, scrolling=False)
