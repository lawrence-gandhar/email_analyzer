// Follows a run's server-sent events: colours the boxes, writes their captions and appends the log.
(function () {
  const streams = new WeakMap();
  const clocks = new WeakMap();  // per run: when each box started and ended, from the events' own times

  function clock(root) {
    if (!clocks.has(root)) clocks.set(root, { start: {}, end: {}, state: {}, from: null, to: null, live: true });
    return clocks.get(root);
  }

  function duration(ms) {
    if (ms < 1000) return `${(ms / 1000).toFixed(1)}s`;
    const seconds = Math.round(ms / 100) / 10;
    if (seconds < 60) return `${seconds.toFixed(1)}s`;
    const whole = Math.round(seconds);
    return `${Math.floor(whole / 60)}m ${String(whole % 60).padStart(2, "0")}s`;
  }

  // Writes each box's time and the run's: a box still working counts up while the run is live.
  function paint(root) {
    const c = clock(root);
    const now = Date.now();
    for (const node of root.querySelectorAll("[data-node]")) {
      const key = node.dataset.node;
      const label = node.querySelector(".ui-run__time");
      if (!label || c.start[key] === undefined) continue;
      const working = c.state[key] === "running";
      const end = working ? (c.live ? now : c.to) : c.end[key];
      label.textContent = end === undefined ? "" : duration(Math.max(end - c.start[key], 0));
    }
    const total = root.querySelector(".ui-run__total");
    if (total && c.from !== null) total.textContent = `Total ${duration(Math.max((c.live ? now : c.to) - c.from, 0))}`;
  }

  function track(root, event) {
    const c = clock(root);
    const at = Date.parse(event.ts);
    if (Number.isNaN(at)) return;
    c.from = c.from === null ? at : Math.min(c.from, at);
    c.to = c.to === null ? at : Math.max(c.to, at);
    if (event.node === "run") return;
    if (event.state === "running" && c.start[event.node] === undefined) c.start[event.node] = at;
    if (["done", "failed", "skipped"].includes(event.state)) c.end[event.node] = Math.max(c.end[event.node] || 0, at);
    if (event.node_state) c.state[event.node] = event.node_state;
  }

  function text(tag, className, value) {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = value;
    return element;
  }

  const failed = new WeakMap();  // per run: box -> the failures it reported, in order

  const labelOf = (root, key) => root.querySelector(`[data-node="${key}"] .ui-run__label`)?.textContent || key;

  // The red strip above the picture: each failing step once, with how many, why and which emails.
  function banner(root) {
    const strip = root.querySelector(".ui-run__alert");
    if (!strip) return;
    strip.replaceChildren(...[...failed.get(root)].map(([key, found]) => {
      const reasons = [...new Set(found.map((e) => e.failure?.reason || e.text))].join("; ");
      const subjects = found.map((e) => e.item).filter(Boolean);
      const line = text("button", "ui-run__alert-line",
        `${labelOf(root, key)}: ${found.length} failed — ${reasons}` + (subjects.length ? ` · ${subjects.join(", ")}` : ""));
      line.type = "button";
      line.dataset.show = key;
      return line;
    }));
    strip.hidden = !strip.childElementCount;
  }

  // What happened at one box, and its lines in the log marked.
  function details(root, key) {
    const panel = root.querySelector(".ui-run__details");
    const found = failed.get(root)?.get(key);
    if (!panel || !found) return;
    const entries = found.map((event) => {
      const entry = document.createElement("li");
      const what = event.failure;
      if (what) {
        entry.append(text("strong", "", what.subject || "(no subject)"),
          text("span", "ui-run__meta", `${what.sender} · ${new Date(event.ts).toLocaleString()}`),
          text("span", "ui-run__cause", what.reason),
          text("span", "ui-run__meta", `${what.tries} ${what.tries === 1 ? "try" : "tries"} · ${what.code}`));
        if (what.href && !clock(root).live) {  // the result is only saved when the run is over
          const link = text("a", "", "Open email");
          link.href = what.href;
          entry.append(link);
        }
      } else {
        entry.append(text("span", "ui-run__cause", event.text),
          text("span", "ui-run__meta", new Date(event.ts).toLocaleString()));
      }
      return entry;
    });
    const list = document.createElement("ul");
    list.append(...entries);
    panel.replaceChildren(text("strong", "", `${labelOf(root, key)}: what went wrong`), list);
    panel.hidden = false;
    panel.dataset.shown = key;
    const log = root.querySelector(".ui-run__log");
    let first = null;
    for (const line of log.children) {
      const picked = line.dataset.from === key && line.classList.contains("is-failed");
      line.classList.toggle("is-picked", picked);
      if (picked) first = first || line;
    }
    if (first) log.scrollTop = first.offsetTop - log.offsetTop;
  }

  function report(root, event) {
    if (event.state !== "failed" || event.node === "run" || !event.text) return;
    if (!failed.has(root)) failed.set(root, new Map());
    const found = failed.get(root);
    found.set(event.node, [...(found.get(event.node) || []), event]);
    const node = root.querySelector(`[data-node="${event.node}"]`);
    if (node) {
      node.setAttribute("data-failures", "");
      node.setAttribute("tabindex", "0");
      node.setAttribute("role", "button");
      node.setAttribute("aria-label", `${labelOf(root, event.node)}: show what went wrong`);
    }
    banner(root);
  }

  function apply(root, event) {
    track(root, event);
    if (event.node_state) {
      const node = root.querySelector(`[data-node="${event.node}"]`);
      if (node) {
        node.setAttribute("class", `ui-run__node ui-run__node--${event.node_state}`);
        node.querySelector(".ui-run__caption").textContent = event.caption || "";
      }
    }
    const log = root.querySelector(".ui-run__log");
    const stuck = log.scrollTop + log.clientHeight >= log.scrollHeight - 24;
    const line = document.createElement("li");
    line.className = `is-${event.state}`;
    line.dataset.from = event.node;
    const stamp = text("time", "", new Date(event.ts).toLocaleTimeString());
    const body = text("span", "ui-run__text", event.text);
    if (event.item) body.append(" ", text("span", "ui-run__item", `— ${event.item}`));
    line.append(stamp, text("span", "ui-run__tag", event.node), body);
    log.append(line);
    if (stuck) log.scrollTop = log.scrollHeight;
    report(root, event);
    paint(root);
  }

  function follow(root) {
    if (streams.has(root)) return;
    const status = root.querySelector(".ui-run__status");
    const source = new EventSource(root.dataset.stream);
    streams.set(root, source);
    source.onopen = () => { status.textContent = "Live"; };
    source.onmessage = (message) => apply(root, JSON.parse(message.data));
    source.addEventListener("done", (message) => {
      const result = JSON.parse(message.data);
      status.textContent = result.status === "failed" || failed.has(root) ? "Finished with a problem" : "Finished";
      clock(root).live = false;
      paint(root);
      const open = root.querySelector(".ui-run__details")?.dataset.shown;
      if (open) details(root, open);  // the email links can be offered now
      source.close();
      document.body.dispatchEvent(new CustomEvent("refresh-list"));  // pages listing results and runs update themselves
    });
  }

  setInterval(() => document.querySelectorAll(".ui-run").forEach((root) => {
    if (streams.has(root) && clock(root).live) paint(root);
  }), 500);

  function stopAll() {
    document.querySelectorAll(".ui-run").forEach((root) => {
      const source = streams.get(root);
      if (source) source.close();
      streams.delete(root);
      clocks.delete(root);
      failed.delete(root);
    });
  }

  function pick(event) {
    const target = event.target.closest?.("[data-show], [data-failures]");
    const root = target?.closest(".ui-run");
    if (!root) return false;
    details(root, target.dataset.show || target.getAttribute("data-node"));
    return true;
  }

  document.addEventListener("click", pick);
  document.addEventListener("keydown", (event) => {
    if ((event.key === "Enter" || event.key === " ") && event.target.matches?.("[data-failures]") && pick(event)) {
      event.preventDefault();
    }
  });

  document.addEventListener("htmx:afterSwap", (event) => {
    if (event.detail.target.id === "panel-body") {
      stopAll();
      event.detail.target.querySelectorAll(".ui-run").forEach(follow);
    }
  });
  document.addEventListener("hidden.bs.offcanvas", () => {
    stopAll();
    document.body.dispatchEvent(new CustomEvent("refresh-list"));  // a run may have ended while the panel was closed
  });
})();
