// Opens the shared side panel whenever HTMX loads content into it.
document.addEventListener("htmx:afterSwap", (event) => {
  if (event.detail.target.id === "panel-body") {
    bootstrap.Offcanvas.getOrCreateInstance(document.getElementById("panel")).show();
  }
});
