// Shows toasts present on load or swapped in by HTMX, and reports failed requests.
(() => {
  const show = () => document.querySelectorAll(".ui-toast:not(.show)").forEach((el) => bootstrap.Toast.getOrCreateInstance(el).show());
  const fail = (message) => {
    const el = document.createElement("div");
    el.className = "toast ui-toast ui-toast--danger";
    el.setAttribute("role", "alert");
    const body = document.createElement("div");
    body.className = "toast-body";
    body.textContent = message;
    el.append(body);
    document.getElementById("toasts").append(el);
    show();
  };
  document.addEventListener("htmx:afterSettle", show);
  document.addEventListener("htmx:responseError", (event) => fail(event.detail.xhr.status === 413
    ? "These files are too large to upload together. Upload fewer at a time."
    : "That did not work. Reload the page and try again."));
  document.addEventListener("htmx:sendError", () => fail("The server cannot be reached."));
  show();
})();
