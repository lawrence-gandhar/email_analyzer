// Opens and closes a person's detail row, and keeps opened rows open when HTMX refreshes the results.
(() => {
  const OPEN = ".ui-match__detail:not([hidden]), details.ui-match__cv[open]";
  const show = (detail, shown) => {
    detail.hidden = !shown;
    detail.previousElementSibling.querySelector(".ui-match__toggle").setAttribute("aria-expanded", shown);
  };
  document.addEventListener("click", (event) => {
    const toggle = event.target.closest(".ui-match__toggle");
    if (toggle) show(document.getElementById(toggle.getAttribute("aria-controls")), toggle.getAttribute("aria-expanded") !== "true");
  });
  let open = [];
  document.addEventListener("htmx:beforeSwap", () => {
    open = [...document.querySelectorAll(OPEN)].map((el) => el.id);
  });
  // afterSettle comes after the closed rows are drawn, which loses the scroll position.
  document.addEventListener("htmx:afterSwap", () => open.forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    if (el.matches("details")) el.open = true;
    else show(el, true);
  }));
})();
