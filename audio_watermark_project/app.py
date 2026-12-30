"""版权登记、音频水印导出与独立文件检测。"""
import os
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import streamlit as st

from config import DATA_DIR
from src.audio import AudioError
from src.database.registry import Registry
from src.database.detection import inspect_media
from src.video import FFmpegError
from src.video.registered_export import register_export

st.set_page_config(page_title="音频版权水印", page_icon="🎧")
ERRORS = (OSError, ValueError, sqlite3.Error, FFmpegError, AudioError)


def reset_output(key):
    st.session_state.pop(key, None)


def save_upload(upload, work):
    path = work / ("input" + Path(upload.name).suffix.lower())
    path.write_bytes(upload.getbuffer())
    return path


def export_page(db):
    st.header("登记与导出")
    changed = dict(on_change=reset_output, args=("product",))
    upload = st.file_uploader("源音频或视频", type=["wav", "mp4"], key="source",
                              help="MP4 沿用原画面；WAV 导出时配纯色画面。", **changed)
    identifier = st.text_input("版权编号", placeholder="MUSIC001", **changed)
    title = st.text_input("作品名", **changed)
    holder = st.text_input("登记持有人", **changed)
    notes = st.text_area("备注（可选）", **changed)
    if st.button("登记并导出", type="primary", disabled=upload is None):
        reset_output("product")
        with TemporaryDirectory() as tmp, st.spinner("正在嵌入水印并导出视频"):
            work = Path(tmp)
            st.session_state.product = register_export(save_upload(upload, work), upload.name,
                                                        work, db, identifier, title, holder, notes)
    if "product" in st.session_state:
        record, audio, video = st.session_state.product
        code = record["copyright_id"]
        st.success(f"{code} 已登记并导出")
        st.audio(audio, format="audio/wav")
        st.download_button("下载含水印 WAV", audio, f"{code}.wav", "audio/wav")
        st.download_button("下载含水印 MP4", video, f"{code}.mp4", "video/mp4")


def detect_page(db):
    st.header("独立检测")
    upload = st.file_uploader("上传待检测文件", type=["mp4", "wav"], key="probe",
                              on_change=reset_output, args=("finding",))
    if st.button("开始检测", type="primary", disabled=upload is None):
        reset_output("finding")
        start = perf_counter()
        with TemporaryDirectory() as tmp, st.spinner("正在提取音轨、检测水印并查询登记"):
            result = inspect_media(save_upload(upload, Path(tmp)), db)
            st.session_state.finding = (upload.file_id, result, perf_counter() - start)
    if upload is None or "finding" not in st.session_state:
        return
    file_id, result, elapsed = st.session_state.finding
    if file_id != upload.file_id:
        return
    if result["status"] == "registered":
        st.success("检测到水印 · 已登记")
        record = result["record"]
        for label, field in [("版权编号", "copyright_id"), ("作品名", "title"),
                             ("登记持有人", "holder"), ("源文件", "source_name"),
                             ("算法版本", "algorithm"), ("登记时间（UTC）", "registered_utc"),
                             ("备注", "notes")]:
            st.text(f"{label}：{record[field]}")
    elif result["status"] == "unregistered":
        st.warning(f"检测到水印 · 编号 {result['copyright_id']} 未登记")
    else:
        st.info("未检出水印")
    st.caption(f"检测与查询耗时 {elapsed:.2f} 秒")


st.title("音频版权水印")
page = st.sidebar.radio("操作入口", ["登记与导出", "独立检测"])
try:
    registry = Registry(Path(os.environ.get("WATERMARK_REGISTRY_DB", DATA_DIR / "registry/works.sqlite3")))
    if page == "登记与导出":
        reset_output("finding")
        export_page(registry)
    else:
        reset_output("product")
        detect_page(registry)
except ERRORS as exc:
    st.error(f"操作失败：{exc}")
