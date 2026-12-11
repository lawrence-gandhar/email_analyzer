// Dark and light, and the sidebar as a rail. Both are remembered in cookies so the server renders them right.
(function () {
  function remember(name, value) {
    document.cookie = name + "=" + value + "; path=/; max-age=31536000; samesite=lax";
  }
  document.addEventListener("click", function (event) {
    var root = document.documentElement;
    if (event.target.closest("[data-theme-switch]")) {
      var theme = root.getAttribute("data-theme") === "light" ? "dark" : "light";
      root.setAttribute("data-theme", theme);
      root.setAttribute("data-bs-theme", theme);
      remember("theme", theme);
    } else if (event.target.closest("[data-rail-switch]")) {
      var rail = document.body.classList.toggle("ui-layout--rail");
      remember("rail", rail ? "1" : "0");
    }
  });
})();
