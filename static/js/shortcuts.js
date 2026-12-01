/* Keyboard navigation shortcuts: g+d, g+v, g+s, g+p, g+c, g+m, g+a, / */
(function () {
  var routes = {
    d: "/",
    v: "/voyage/",
    s: "/strategy/",
    p: "/procurement/",
    c: "/scenarios/",
    m: "/model/",
    a: "/data/",
  };
  var pendingG = false;
  var timer = null;

  document.addEventListener("keydown", function (e) {
    var tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : "";
    if (tag === "input" || tag === "textarea" || tag === "select") return;

    if (e.key === "/") {
      var search = document.querySelector("[data-shortcut-search]");
      if (search) {
        e.preventDefault();
        search.focus();
      }
      return;
    }

    if (e.key.toLowerCase() === "g") {
      pendingG = true;
      clearTimeout(timer);
      timer = setTimeout(function () { pendingG = false; }, 900);
      return;
    }

    if (pendingG) {
      pendingG = false;
      var target = routes[e.key.toLowerCase()];
      if (target) {
        e.preventDefault();
        window.location.href = target;
      }
    }
  });
})();
