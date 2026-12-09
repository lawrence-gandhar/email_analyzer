"""Runs the quiz question script in a headless browser. Skipped where there is none."""

import shutil
import subprocess

import pytest

from ui_kit import COMPONENT_DIR

BROWSER = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)

PAGE = """<!doctype html><meta charset="utf-8"><body>
<fieldset class="ui-quiz"><input type="radio"><p class="ui-quiz__status"></p></fieldset><button></button>
<script>{script}</script>
<script>
  const radio = document.querySelector("input"), status = document.querySelector(".ui-quiz__status");
  let finished = 0;
  document.addEventListener("quiz:finished", (event) => {{ finished += 1; event.preventDefault(); }});
  const reply = (element, detail) => element.dispatchEvent(
    new CustomEvent("htmx:afterRequest", {{bubbles: true, detail}}));
  reply(radio, {{successful: true, xhr: {{status: 204}}}});
  radio.dispatchEvent(new CustomEvent("htmx:beforeRequest", {{bubbles: true}}));
  document.body.dataset.sending = status.textContent;
  reply(radio, {{successful: true, xhr: {{status: 204}}}});
  document.body.dataset.good = status.textContent;
  reply(radio, {{successful: false, xhr: {{status: 0}}}});
  document.body.dataset.lost = status.textContent;
  document.body.dataset.early = finished;
  reply(radio, {{successful: false, xhr: {{status: 409}}}});
  reply(document.querySelector("button"), {{successful: false, xhr: {{status: 409}}}});
  document.body.dataset.finished = finished;
</script></body>"""

def dom(tmp_path, html: str) -> str:
    page = tmp_path / "page.html"
    page.write_text(html)
    return subprocess.run(
        [BROWSER, "--headless", "--disable-gpu", "--virtual-time-budget=8000",
         f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom", page.as_uri()],
        capture_output=True, text=True, timeout=60, check=True).stdout


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
def test_it_says_whether_the_answer_was_saved(tmp_path):
    script = (COMPONENT_DIR / "quiz_question" / "quiz_question.js").read_text()
    shown = dom(tmp_path, PAGE.format(script=script))
    assert 'data-sending="Saving…"' in shown
    assert 'data-good="Saved"' in shown and 'data-lost="Not saved. Choose it again."' in shown
    assert 'data-early="0"' in shown and 'data-finished="1"' in shown
