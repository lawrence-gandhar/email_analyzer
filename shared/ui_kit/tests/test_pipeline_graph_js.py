"""Runs the pipeline graph script in a headless browser: the time of each box and of the whole run."""

import shutil
import subprocess

import pytest

from ui_kit import COMPONENT_DIR

BROWSER = next(filter(None, map(shutil.which, ("google-chrome", "chromium", "chromium-browser"))), None)

PAGE = """<!doctype html><meta charset="utf-8"><body><div id="panel-body">
<div class="ui-run" data-stream="/s"><svg>
<g data-node="fetch" class="ui-run__node"><foreignObject><div><span class="ui-run__caption"></span><span class="ui-run__time"></span></div></foreignObject></g>
<g data-node="sentiment" class="ui-run__node"><foreignObject><div><span class="ui-run__caption"></span><span class="ui-run__time"></span></div></foreignObject></g>
</svg><span class="ui-run__total"></span><span class="ui-run__status"></span><ol class="ui-run__log"></ol></div></div>
<script>
  let refreshed = 0;
  document.body.addEventListener("refresh-list", () => { refreshed += 1; document.body.dataset.refreshed = refreshed; });
  const at = (s) => new Date(Date.UTC(2026, 0, 1, 12, 0, s)).toISOString();
  const events = [
    {ts: at(0), node: "run", state: "running", text: "Run started.", item: ""},
    {ts: at(1), node: "fetch", state: "running", text: "", item: "", node_state: "running", caption: ""},
    {ts: at(9), node: "fetch", state: "done", text: "", item: "", node_state: "done", caption: "Fetched 1."},
    {ts: at(10), node: "sentiment", state: "running", text: "", item: "", node_state: "running", caption: "0 of 1 done"},
    {ts: at(70), node: "sentiment", state: "progress", text: "5 of 9 paragraphs processed.", item: "", node_state: "running", caption: "0 of 1 done · 5 of 9 paragraphs"},
    {ts: at(142), node: "sentiment", state: "done", text: "", item: "", node_state: "done", caption: "1 of 1 done · 9 of 9 paragraphs"},
    {ts: at(142), node: "run", state: "done", text: "ok", item: ""},
  ];
  class FakeSource {
    constructor() { this.listeners = {}; setTimeout(() => {
      events.forEach((e) => this.onmessage && this.onmessage({data: JSON.stringify(e)}));
      (this.listeners.done || []).forEach((f) => f({data: JSON.stringify({status: "done"})}));
    }, 10); }
    addEventListener(name, f) { (this.listeners[name] ||= []).push(f); }
    close() {}
  }
  window.EventSource = FakeSource;
</script>
<script>{script}</script>
<script>
  document.dispatchEvent(new CustomEvent("htmx:afterSwap", {detail: {target: document.getElementById("panel-body")}}));
  setTimeout(() => {
    const text = (sel) => document.querySelector(sel).textContent;
    document.body.dataset.fetch = text('[data-node="fetch"] .ui-run__time');
    document.body.dataset.sentiment = text('[data-node="sentiment"] .ui-run__time');
    document.body.dataset.total = text(".ui-run__total");
    document.body.dataset.caption = text('[data-node="sentiment"] .ui-run__caption');
  }, 1000);
</script></body>"""


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
def test_each_box_and_the_whole_run_show_how_long_they_took(tmp_path):
    script = (COMPONENT_DIR / "pipeline_graph" / "pipeline_graph.js").read_text()
    page = tmp_path / "page.html"
    page.write_text(PAGE.replace("{script}", script))
    shown = subprocess.run([BROWSER, "--headless", "--disable-gpu", "--virtual-time-budget=4000",
                            f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom", page.as_uri()],
                           capture_output=True, text=True, timeout=60, check=True).stdout
    assert 'data-fetch="8.0s"' in shown and 'data-sentiment="2m 12s"' in shown
    assert 'data-total="Total 2m 22s"' in shown and 'data-refreshed="1"' in shown
    assert "5 of 9 paragraphs processed." in shown and "9 of 9 paragraphs" in shown
