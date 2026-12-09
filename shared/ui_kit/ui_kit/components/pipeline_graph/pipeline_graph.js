// Follows a run's server-sent events: colours the boxes, writes their captions and appends the log.
(function () {
  const streams = new WeakMap();

  function text(tag, className, value) {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = value;
    return element;
  }

  function apply(root, event) {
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
    const stamp = text("time", "", new Date(event.ts).toLocaleTimeString());
    const body = text("span", "ui-run__text", event.text);
    if (event.item) body.append(" ", text("span", "ui-run__item", `— ${event.item}`));
    line.append(stamp, text("span", "ui-run__tag", event.node), body);
    log.append(line);
    if (stuck) log.scrollTop = log.scrollHeight;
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
      status.textContent = result.status === "failed" ? "Finished with a problem" : "Finished";
      source.close();
    });
  }

  function stopAll() {
    document.querySelectorAll(".ui-run").forEach((root) => {
      const source = streams.get(root);
      if (source) source.close();
      streams.delete(root);
    });
  }

  document.addEventListener("htmx:afterSwap", (event) => {
    if (event.detail.target.id === "panel-body") {
      stopAll();
      event.detail.target.querySelectorAll(".ui-run").forEach(follow);
    }
  });
  document.addEventListener("hidden.bs.offcanvas", stopAll);
})();
