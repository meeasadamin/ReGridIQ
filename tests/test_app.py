from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
VIEWS = sorted((ROOT / "app" / "views").glob("*.py"))


@pytest.mark.parametrize("view", VIEWS, ids=lambda path: path.stem)
def test_every_page_runs_without_errors(view, isolated_db):
    page = AppTest.from_file(str(view), default_timeout=60).run()
    assert not page.exception


def test_the_app_opens_on_the_home_page(isolated_db):
    app = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=60).run()
    assert not app.exception
    assert app.title[0].value == "ReGridIQ"
