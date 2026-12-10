"""Runs the table script in a headless browser. Skipped where there is none."""

import shutil
import subprocess

import pytest

from ui_kit import COMPONENT_DIR

BROWSER = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)

PAGE = """<!doctype html><body>
<button data-needs-selection="things" disabled>Delete selected</button>
<div class="ui-table" id="things"><input type="checkbox" class="ui-table__select-all">
<input type="checkbox" class="ui-table__check"><input type="checkbox" class="ui-table__check"></div>
<script>{script}</script>
<script>
  const all = document.querySelector(".ui-table__select-all"), button = document.querySelector("button");
  const [first] = document.querySelectorAll(".ui-table__check"), seen = [button.disabled];
  all.click();
  seen.push(button.disabled, document.querySelectorAll(".ui-table__check:checked").length);
  first.click();
  seen.push(button.disabled, all.indeterminate);
  all.click();
  all.click();
  seen.push(button.disabled);
  document.body.dataset.seen = seen.join(",");
</script></body>"""


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
def test_ticking_rows_enables_the_button(tmp_path):
    page = tmp_path / "page.html"
    page.write_text(PAGE.format(script=(COMPONENT_DIR / "table" / "table.js").read_text()))
    out = subprocess.run([BROWSER, "--headless", "--no-sandbox", "--disable-gpu", "--dump-dom", page.as_uri()],
                         capture_output=True, text=True, timeout=60).stdout
    assert 'data-seen="true,false,2,false,true,true"' in out
