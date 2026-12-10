// Ticking rows: the header box ticks every row, and buttons marked data-needs-selection="<table id>"
// are pressable only while something in that table is ticked.
(() => {
  const rows = (table) => [...table.querySelectorAll(".ui-table__check:not(:disabled)")];
  const sync = () => {
    document.querySelectorAll(".ui-table").forEach((table) => {
      const found = rows(table), ticked = found.filter((box) => box.checked).length;
      const all = table.querySelector(".ui-table__select-all");
      if (all) {
        all.disabled = found.length === 0;
        all.checked = ticked > 0 && ticked === found.length;
        all.indeterminate = ticked > 0 && ticked < found.length;
      }
      document.querySelectorAll(`[data-needs-selection="${table.id}"]`).forEach((button) => {
        button.disabled = ticked === 0;
      });
    });
  };
  document.addEventListener("change", (event) => {
    if (event.target.matches(".ui-table__select-all")) {
      rows(event.target.closest(".ui-table")).forEach((box) => { box.checked = event.target.checked; });
    }
    if (event.target.matches(".ui-table__select-all, .ui-table__check")) sync();
  });
  document.addEventListener("htmx:afterSettle", sync);
  window.addEventListener("pageshow", sync);  // a page restored by Back keeps its ticks
})();
