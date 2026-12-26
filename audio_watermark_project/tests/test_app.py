"""阶段 1 Streamlit 最小页面的无头渲染测试。"""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from config import PROJECT_ROOT


def test_stage1_page_renders_with_real_environment_status():
    app = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=30).run()

    assert not app.exception
    assert app.title[0].value == "音频水印原型"
    assert app.caption[0].value.startswith("阶段 1")
    assert any("尚未实现" in item.value for item in app.info)
    assert any("FFmpeg 已就绪" in item.value for item in app.success)
    assert any("上传并试听 WAV" in item.value for item in app.subheader)
