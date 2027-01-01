from streamlit.testing.v1 import AppTest
from config import PROJECT_ROOT


def test_page_navigation_and_empty_uploads(tmp_path, monkeypatch):
    monkeypatch.setenv("WATERMARK_REGISTRY_DB", str(tmp_path / "works.db"))
    monkeypatch.delenv("WATERMARK_ENABLE_PICTURE", raising=False)
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py")).run()
    assert app.header[0].value == "登记与导出"
    assert app.button[0].disabled
    assert all("视频画面" not in radio.options for radio in app.radio)
    app.radio[0].set_value("独立检测").run()
    assert not app.exception
    assert app.header[0].value == "独立检测"
    assert app.button[0].disabled
    assert not app.success and not app.info
    assert all("视频画面" not in radio.options for radio in app.radio)


def test_picture_mode_is_available_only_when_enabled(tmp_path, monkeypatch):
    monkeypatch.setenv("WATERMARK_REGISTRY_DB", str(tmp_path / "works.db"))
    monkeypatch.setenv("WATERMARK_ENABLE_PICTURE", "1")
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py")).run()
    assert "视频画面" in app.radio(key="export_watermark_mode").options
    app.radio(key="workspace_nav").set_value("独立检测").run()
    assert "视频画面" in app.radio(key="detect_watermark_mode").options


def test_local_detection_rejects_relative_and_accepts_quoted_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("WATERMARK_REGISTRY_DB", str(tmp_path / "works.db"))
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py")).run()
    app.radio(key="workspace_nav").set_value("独立检测").run()
    app.radio(key="probe_mode").set_value("本机文件路径").run()
    field = app.text_input(key="probe_path")
    field.set_value("relative.mp4").run()
    app.button[0].click().run()
    assert "完整路径" in app.error[0].value
    source = PROJECT_ROOT / "tests" / "assets" / "wavmark_example.wav"
    app.text_input(key="probe_path").set_value(f'"{source}"').run()
    app.button[0].click().run()
    assert not app.error and not app.exception
    assert app.info[0].value == "未检出水印"
