// Drag and drop onto the upload area, and clears the chosen files after an upload.
(() => {
  const zone = (event) => event.target.closest?.(".ui-upload__drop");
  document.addEventListener("dragover", (event) => {
    if (!zone(event)) return;
    event.preventDefault();
    zone(event).classList.add("ui-upload__drop--over");
  });
  document.addEventListener("dragleave", (event) => zone(event)?.classList.remove("ui-upload__drop--over"));
  document.addEventListener("drop", (event) => {
    const area = zone(event);
    if (!area) return;
    event.preventDefault();
    area.classList.remove("ui-upload__drop--over");
    area.querySelector("input[type=file]").files = event.dataTransfer.files;
  });
  document.addEventListener("htmx:afterRequest", (event) => {
    if (event.detail.successful && event.detail.elt.classList.contains("ui-upload")) event.detail.elt.reset();
  });
})();
