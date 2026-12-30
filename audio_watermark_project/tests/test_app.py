from streamlit.testing.v1 import AppTest
from config import PROJECT_ROOT


def test_page_navigation_and_empty_uploads(tmp_path, monkeypatch):
    monkeypatch.setenv("WATERMARK_REGISTRY_DB", str(tmp_path / "works.db"))
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py")).run()
    assert app.header[0].value == "登记与导出"
    assert app.button[0].disabled
    app.radio[0].set_value("独立检测").run()
    assert not app.exception
    assert app.header[0].value == "独立检测"
    assert app.button[0].disabled
    assert not app.success and not app.info
