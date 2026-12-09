// Counts down the seconds the server gave and submits the form at zero. A sleeping computer stops
// the page's clock, so the time left is asked again when the page is shown and every half minute.
// The server decides what is in time.
(() => {
  const SYNC_EVERY = 30000;
  document.querySelectorAll(".ui-countdown").forEach((bar) => {
    let total = Number(bar.dataset.seconds), began = performance.now();
    const shown = bar.querySelector(".ui-countdown__time");
    const two = (number) => String(number).padStart(2, "0");
    let timer = null, done = false;
    const tick = () => {
      // Time elapsed, not the computer's clock, which may be changed.
      const left = Math.max(0, Math.ceil(total - (performance.now() - began) / 1000));
      shown.textContent = `${two(Math.floor(left / 60))}:${two(left % 60)}`;
      bar.classList.toggle("ui-countdown--low", left <= 60);
      if (left > 0 || done) return;
      done = true;
      clearInterval(timer);
      document.getElementById(bar.dataset.form).submit();  // without asking
    };
    const sync = async () => {
      if (done || !bar.dataset.sync) return;
      try {
        const reply = await fetch(bar.dataset.sync, {cache: "no-store"});
        const {seconds} = await reply.json();
        if (!reply.ok || !Number.isInteger(seconds)) return;
        [total, began] = [seconds, performance.now()];
        tick();
      } catch {
        // No connection, or signed out: keep counting.
      }
    };
    timer = setInterval(tick, 250);
    tick();
    if (!bar.dataset.sync) return;
    setInterval(sync, SYNC_EVERY);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) sync(); });
    window.addEventListener("pageshow", sync);
  });
  document.addEventListener("click", (event) => {
    const button = event.target.closest?.(".ui-countdown [data-confirm]");
    if (button && !window.confirm(button.dataset.confirm)) event.preventDefault();
  });
})();
