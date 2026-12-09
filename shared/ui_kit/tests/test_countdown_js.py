"""Runs the countdown script in a headless browser. Skipped where there is none."""

import shutil
import subprocess

import pytest

from ui_kit import COMPONENT_DIR

BROWSER = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)

PAGE = """<!doctype html><body>
<form id="quiz"></form>
<div class="ui-countdown" data-seconds="{seconds}" data-form="quiz"><strong class="ui-countdown__time"></strong>
<button type="button" data-confirm="Sure?"><span>Submit</span></button></div>
<script>
  let sent = 0, asked = 0;
  document.getElementById("quiz").submit = () => {{ sent += 1; document.body.dataset.sent = sent; }};
  window.confirm = () => {{ asked += 1; return false; }};
  // The computer's clock jumping must not move the countdown.
  Date.now = () => 0;
</script>
<script>{script}</script>
<script>
  document.body.dataset.first = document.querySelector("strong").textContent;
  const click = new MouseEvent("click", {{bubbles: true, cancelable: true}});
  document.body.dataset.went = document.querySelector("button span").dispatchEvent(click);
  document.body.dataset.asked = asked;
  setTimeout(() => {{ document.body.dataset.last = document.querySelector("strong").textContent;
                      document.body.dataset.total = sent; }}, 6000);
</script></body>"""

def dom(tmp_path, html: str) -> str:
    page = tmp_path / "page.html"
    page.write_text(html)
    return subprocess.run(
        [BROWSER, "--headless", "--disable-gpu", "--virtual-time-budget=8000",
         f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom", page.as_uri()],
        capture_output=True, text=True, timeout=60, check=True).stdout


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
def test_it_counts_down_and_submits_once_at_zero_without_asking(tmp_path):
    script = (COMPONENT_DIR / "countdown" / "countdown.js").read_text()
    shown = dom(tmp_path, PAGE.format(script=script, seconds=3))
    assert 'data-first="00:03"' in shown and 'data-last="00:00"' in shown and 'data-total="1"' in shown
    assert 'data-went="false"' in shown and 'data-asked="1"' in shown


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
def test_it_shows_minutes_and_does_not_submit_early(tmp_path):
    script = (COMPONENT_DIR / "countdown" / "countdown.js").read_text()
    shown = dom(tmp_path, PAGE.format(script=script, seconds=605))
    assert 'data-first="10:05"' in shown and 'data-total="0"' in shown and 'data-last="09:' in shown


# The page's own clock stood still while the computer slept; the server knows better.
SYNC = """<!doctype html><meta charset="utf-8"><body>
<form id="quiz"></form>
<div class="ui-countdown" data-seconds="600" data-form="quiz" data-sync="/t/time"><strong class="ui-countdown__time"></strong></div>
<script>
  let sent = 0, answer = {answer};
  const asked = [];
  document.getElementById("quiz").submit = () => {{ sent += 1; }};
  window.fetch = async (address) => {{ asked.push(address); return answer(); }};
</script>
<script>{script}</script>
<script>
  setTimeout(() => document.dispatchEvent(new Event("visibilitychange")), 1000);
  setTimeout(() => {{ document.body.dataset.shown = document.querySelector("strong").textContent;
                      document.body.dataset.sent = sent; document.body.dataset.asked = asked[0]; }}, 3000);
</script></body>"""


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
@pytest.mark.parametrize(("answer", "shown_time", "sent"), [
    ('() => ({ok: true, json: async () => ({seconds: 100})})', "01:", "0"),
    ('() => ({ok: true, json: async () => ({seconds: 0})})', "00:00", "1"),
    ('() => { throw new TypeError("offline"); }', "09:", "0"),
    ('() => ({ok: false, json: async () => ({seconds: 0})})', "09:", "0"),
    ('() => ({ok: true, json: async () => { throw new SyntaxError("a login page"); }})', "09:", "0"),
])
def test_it_takes_the_time_left_from_the_server(tmp_path, answer, shown_time, sent):
    script = (COMPONENT_DIR / "countdown" / "countdown.js").read_text()
    shown = dom(tmp_path, SYNC.format(script=script, answer=answer))
    assert f'data-shown="{shown_time}' in shown and f'data-sent="{sent}"' in shown and 'data-asked="/t/time"' in shown
