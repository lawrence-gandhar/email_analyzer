"""Runs the pick list script in a headless browser. Skipped where there is none."""

import shutil
import subprocess

import pytest

from ui_kit import COMPONENT_DIR

BROWSER = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)

LIST = '<form class="ui-pick" id="p"><input type="checkbox" data-pick-all><input type="checkbox" name="ids" value="a"><input type="checkbox" name="ids" value="b"></form>'

PAGE = """<!doctype html><body><div id="region">{list}</div>
<script>{script}</script>
<script>
  const fire = (name) => document.body.dispatchEvent(new CustomEvent(name, {{bubbles: true}}));
  const ticked = () => [...document.querySelectorAll("[name=ids]:checked")].map((el) => el.value).join("");
  document.querySelector("[data-pick-all]").click();
  document.body.dataset.all = ticked();
  document.querySelector("[value=a]").click();
  fire("htmx:beforeSwap");
  document.getElementById("region").innerHTML = '{list}';
  fire("htmx:afterSwap");
  document.body.dataset.kept = ticked();
</script></body>"""


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
def test_select_all_ticks_every_row_and_a_refresh_keeps_the_ticks(tmp_path):
    page = tmp_path / "page.html"
    script = (COMPONENT_DIR / "pick_list" / "pick_list.js").read_text()
    page.write_text(PAGE.format(list=LIST, script=script))
    shown = subprocess.run(
        [BROWSER, "--headless", "--disable-gpu", f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom",
         page.as_uri()], capture_output=True, text=True, timeout=60, check=True).stdout
    assert 'data-all="ab"' in shown and 'data-kept="b"' in shown
