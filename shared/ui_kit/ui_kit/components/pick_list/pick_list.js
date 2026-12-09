// "Select all", and ticks that survive HTMX refreshing the part of the page around a list.
(() => {
  const boxes = (list) => [...list.querySelectorAll('input[name="ids"]')];
  document.addEventListener("click", (event) => {
    const all = event.target.closest("[data-pick-all]");
    if (all) boxes(all.closest("form")).forEach((box) => { box.checked = all.checked; });
  });
  let ticked = [];
  document.addEventListener("htmx:beforeSwap", () => {
    ticked = [...document.querySelectorAll(".ui-pick")].flatMap((list) =>
      boxes(list).filter((box) => box.checked).map((box) => [list.id, box.value]));
  });
  document.addEventListener("htmx:afterSwap", () => ticked.forEach(([id, value]) => {
    const list = document.getElementById(id);
    if (list) boxes(list).filter((box) => box.value === value).forEach((box) => { box.checked = true; });
  }));
})();
