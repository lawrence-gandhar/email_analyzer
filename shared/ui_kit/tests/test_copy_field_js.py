"""Runs the copy script in a headless browser. Skipped where there is none."""

import shutil
import subprocess

import pytest

from ui_kit import COMPONENT_DIR

BROWSER = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)

FIELD = ('<div class="ui-copy"><input readonly value="the-link">'
         '<button type="button" data-copy><i></i><span>Copy</span></button></div>')

# Without a clipboard, as on a page served over plain HTTP from another computer.
PAGE = """<!doctype html><body>{field}
<script>{script}</script>
<script>
  Object.defineProperty(navigator, "clipboard", {{value: undefined}});
  document.execCommand = () => {{
    const input = document.querySelector("input");
    document.body.dataset.copied = input.value.slice(input.selectionStart, input.selectionEnd);
    return {works};
  }};
  document.querySelector("[data-copy] span").click();
  document.body.dataset.label = document.querySelector("span").textContent;
</script></body>"""


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
@pytest.mark.parametrize(("works", "label"), [("true", "Copied"), ("false", "Copy")])
def test_the_button_copies_the_value_and_says_so_only_if_it_did(tmp_path, works, label):
    page = tmp_path / "page.html"
    script = (COMPONENT_DIR / "copy_field" / "copy_field.js").read_text()
    page.write_text(PAGE.format(field=FIELD, script=script, works=works))
    shown = subprocess.run(
        [BROWSER, "--headless", "--disable-gpu", f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom",
         page.as_uri()], capture_output=True, text=True, timeout=60, check=True).stdout
    assert 'data-copied="the-link"' in shown and f'data-label="{label}"' in shown
