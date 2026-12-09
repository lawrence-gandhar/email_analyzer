// Clears a field's error as soon as the person changes it.
document.addEventListener("input", (event) => {
  // Look for the message, not the input's class: HTMX applies new classes a moment after swapping.
  const message = event.target.closest(".ui-field")?.querySelector(".invalid-feedback");
  if (!message) return;
  message.remove();
  event.target.classList.remove("is-invalid");
  event.target.removeAttribute("aria-invalid");
});
