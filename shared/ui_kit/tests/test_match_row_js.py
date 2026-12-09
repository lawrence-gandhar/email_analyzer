"""Runs the match row script in a headless browser. Skipped where there is none."""

import shutil
import subprocess

import pytest

from ui_kit import COMPONENT_DIR

BROWSER = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)

# htmx draws the new region right after htmx:afterSwap, and settles only later.
PAGE = """<!doctype html><body>
<div id="region"><table><tbody id="rows"><tr><td><button class="ui-match__toggle" aria-expanded="true" aria-controls="row"></button></td></tr><tr id="row" class="ui-match__detail"></tr></tbody></table></div>
<script>{script}</script>
<script>
  const fire = (name) => document.body.dispatchEvent(new CustomEvent(name, {{bubbles: true}}));
  fire("htmx:beforeSwap");
  document.getElementById("region").innerHTML = '<table><tbody><tr><td><button class="ui-match__toggle" aria-expanded="false" aria-controls="row"></button></td></tr><tr id="row" class="ui-match__detail" hidden></tr></tbody></table>';
  fire("htmx:afterSwap");
  document.body.dataset.open = !document.getElementById("row").hidden;
</script></body>"""


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
def test_an_open_row_is_open_again_before_the_swap_is_drawn(tmp_path):
    page = tmp_path / "page.html"
    page.write_text(PAGE.format(script=(COMPONENT_DIR / "match_row" / "match_row.js").read_text()))
    shown = subprocess.run(
        [BROWSER, "--headless", "--disable-gpu", f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom",
         page.as_uri()], capture_output=True, text=True, timeout=60, check=True).stdout
    assert 'data-open="true"' in shown
