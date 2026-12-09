// Says under each question whether the choice is being saved, was saved or was not. A save that
// hangs times out and counts as not saved. A refusal means the attempt is over, so the page is
// loaded again to show what the server has.
(() => {
  const show = (question, text, failed = false) => {
    const status = question.querySelector(".ui-quiz__status");
    status.textContent = text;
    status.classList.toggle("ui-quiz__status--failed", failed);
  };
  document.addEventListener("htmx:beforeRequest", (event) => {
    const question = event.target.closest?.(".ui-quiz");
    if (question) show(question, "Saving…");
  });
  document.addEventListener("htmx:afterRequest", (event) => {
    const question = event.target.closest?.(".ui-quiz");
    if (!question) return;
    const saved = event.detail.successful === true;
    show(question, saved ? "Saved" : "Not saved. Choose it again.", !saved);
    if (event.detail.xhr?.status !== 409) return;
    const goOn = question.dispatchEvent(new CustomEvent("quiz:finished", {bubbles: true, cancelable: true}));
    if (goOn) window.location.reload();
  });
})();
