// The compare button works only while two to five candidates are ticked.
(() => {
  const MIN = 2, MAX = 5;
  const update = () => {
    const button = document.getElementById("compare-button");
    if (!button) return;
    const ticked = document.querySelectorAll("input.ui-match__pick:checked").length;
    button.disabled = ticked < MIN || ticked > MAX;
  };
  document.addEventListener("change", (event) => { if (event.target.matches("input.ui-match__pick")) update(); });
  document.addEventListener("htmx:afterSwap", update);
  document.addEventListener("DOMContentLoaded", update);
})();
