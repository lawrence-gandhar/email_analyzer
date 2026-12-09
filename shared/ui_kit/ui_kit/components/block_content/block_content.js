// Copies a code block to the clipboard.
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-copy-code]");
  if (button) navigator.clipboard.writeText(button.parentElement.querySelector("code").textContent);
});
