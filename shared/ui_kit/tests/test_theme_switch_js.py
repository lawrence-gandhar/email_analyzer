"""Runs the theme and menu switch in a headless browser. Skipped where there is none."""

import shutil
import subprocess

import pytest

from ui_kit import COMPONENT_DIR

BROWSER = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)

PAGE = """<!doctype html><html data-theme="dark" data-bs-theme="dark"><body>
<button data-theme-switch><i></i></button><button data-rail-switch></button>
<script>{script}</script>
<script>
  const kept = [];
  Object.defineProperty(document, "cookie", {{set: value => kept.push(value.split(";")[0])}});
  for (let n = 0; n < {presses}; n++) document.querySelector("[data-theme-switch] i").click();
  document.querySelector("[data-rail-switch]").click();
  document.body.dataset.kept = kept.join(" ");
</script></body></html>"""


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
@pytest.mark.parametrize(("presses", "theme"), [(1, "light"), (2, "dark")])
def test_each_press_flips_the_theme_and_both_choices_are_remembered(tmp_path, presses, theme):
    page = tmp_path / "page.html"
    script = (COMPONENT_DIR / "theme_switch" / "theme_switch.js").read_text()
    page.write_text(PAGE.format(script=script, presses=presses))
    shown = subprocess.run(
        [BROWSER, "--headless", "--disable-gpu", f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom",
         page.as_uri()], capture_output=True, text=True, timeout=60, check=True).stdout
    assert f'data-theme="{theme}" data-bs-theme="{theme}"' in shown
    assert "ui-layout--rail" in shown and f"theme={theme}" in shown and "rail=1" in shown
