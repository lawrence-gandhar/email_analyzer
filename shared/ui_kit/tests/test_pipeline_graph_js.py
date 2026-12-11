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


FAILING = """<!doctype html><meta charset="utf-8"><body><div id="panel-body">
<div class="ui-run" data-stream="/s"><div class="ui-run__alert" hidden></div><svg>
<g data-node="classify" class="ui-run__node"><foreignObject><div><strong class="ui-run__label">Category</strong><span class="ui-run__caption"></span><span class="ui-run__time"></span></div></foreignObject></g>
<g data-node="read" class="ui-run__node"><foreignObject><div><strong class="ui-run__label">Read</strong><span class="ui-run__caption"></span><span class="ui-run__time"></span></div></foreignObject></g>
</svg><div class="ui-run__details" hidden></div><span class="ui-run__total"></span><span class="ui-run__status"></span><ol class="ui-run__log"></ol></div></div>
<script>
  const at = "2026-01-01T12:00:00Z";
  const events = [
    {ts: at, node: "read", state: "done", text: "Read 5 characters.", item: "Refund", node_state: "done", caption: "1 of 1 done"},
    {ts: at, node: "classify", state: "failed", text: "Failed: the model answered \\"billing\\", after 1 try (model_bad_reply).",
     item: "Refund <b>", node_state: "failed", caption: "0 of 1 done, 1 failed",
     failure: {code: "model_bad_reply", reason: "the model answered \\"billing\\"", tries: 1, subject: "Refund <b>",
               sender: "bob@example.com", href: "/results/abc"}},
    {ts: at, node: "read", state: "failed", text: "", item: "", node_state: "done", caption: "1 of 1 done"},
  ];
  class FakeSource {
    constructor() { this.listeners = {}; setTimeout(() => {
      events.forEach((e) => this.onmessage({data: JSON.stringify(e)}));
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
    const click = (sel) => document.querySelector(sel).dispatchEvent(new MouseEvent("click", {bubbles: true}));
    document.body.dataset.banner = document.querySelector(".ui-run__alert").textContent;
    document.body.dataset.status = document.querySelector(".ui-run__status").textContent;
    click('[data-node="read"]');
    document.body.dataset.quiet = document.querySelector(".ui-run__details").hidden;
    click('[data-node="classify"] .ui-run__caption');
    const details = document.querySelector(".ui-run__details");
    document.body.dataset.details = details.textContent;
    document.body.dataset.link = details.querySelector("a").getAttribute("href");
    document.body.dataset.picked = document.querySelectorAll(".ui-run__log li.is-picked").length;
    document.body.dataset.tags = details.querySelectorAll("b").length;
  }, 1000);
</script></body>"""


@pytest.mark.skipif(not BROWSER, reason="no headless browser")
def test_a_failed_box_says_what_happened_when_clicked(tmp_path):
    script = (COMPONENT_DIR / "pipeline_graph" / "pipeline_graph.js").read_text()
    page = tmp_path / "page.html"
    page.write_text(FAILING.replace("{script}", script))
    shown = subprocess.run([BROWSER, "--headless", "--disable-gpu", "--virtual-time-budget=4000",
                            f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom", page.as_uri()],
                           capture_output=True, text=True, timeout=60, check=True).stdout
    assert 'data-banner="Category: 1 failed' in shown and 'data-status="Finished with a problem"' in shown
    assert 'data-quiet="true"' in shown and 'data-link="/results/abc"' in shown
    assert 'data-picked="1"' in shown and 'data-tags="0"' in shown
    said = shown.split('data-details="')[1].split('data-link=')[0]
    for part in ("Category: what went wrong", "bob@example.com", "the model answered", "1 try · model_bad_reply"):
        assert part in said
