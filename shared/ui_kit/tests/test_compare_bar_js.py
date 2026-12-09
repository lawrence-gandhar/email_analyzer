"""Runs the compare bar script in a headless browser. Skipped where there is none."""

import shutil
import subprocess

import pytest

from ui_kit import COMPONENT_DIR

BROWSER = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)

PAGE = """<!doctype html><body>
<form id="compare-form"><button id="compare-button" disabled></button></form>
{boxes}
<script>{script}</script>
<script>
  const boxes = [...document.querySelectorAll("input.ui-match__pick")];
  const results = [];
  for (const ticked of {steps}) {{
    boxes.forEach((box, index) => {{ box.checked = index < ticked; }});
    boxes[0].dispatchEvent(new Event("change", {{bubbles: true}}));
    results.push(document.getElementById("compare-button").disabled ? "off" : "on");
  }}
  document.body.dataset.result = results.join(",");
</script></body>"""


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
def test_the_button_is_on_only_for_two_to_five_ticks(tmp_path):
    boxes = "".join('<input type="checkbox" class="ui-match__pick" form="compare-form" name="people">' for _ in range(7))
    page = tmp_path / "page.html"
    page.write_text(PAGE.format(boxes=boxes, steps=[0, 1, 2, 5, 6],
                                script=(COMPONENT_DIR / "compare_bar" / "compare_bar.js").read_text()))
    shown = subprocess.run(
        [BROWSER, "--headless", "--disable-gpu", "--no-sandbox", f"--user-data-dir={tmp_path / 'profile'}",
         "--dump-dom", page.as_uri()], capture_output=True, text=True, timeout=60).stdout
    assert 'data-result="off,off,on,on,off"' in shown
