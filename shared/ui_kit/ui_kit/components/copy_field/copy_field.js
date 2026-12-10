// Copies the value beside the button. Without a clipboard (plain HTTP from another computer) it
// selects the text, so the browser's copy command or Ctrl+C can take it.
document.addEventListener("click", (event) => {
  const button = event.target.closest?.("[data-copy]");
  if (!button) return;
  const field = button.closest(".ui-copy").querySelector("input, textarea");
  const done = () => { button.querySelector("span").textContent = "Copied"; };
  const bySelection = () => {
    field.select();
    if (document.execCommand("copy")) done();
  };
  if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(field.value).then(done, bySelection);
  else bySelection();
});
