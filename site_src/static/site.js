// Small enhancements. The page works without this file.
(function () {
  "use strict";
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Count-up animation on stat numbers when they scroll into view.
  function fmt(v, kind) {
    if (kind === "avg") { var s = v.toFixed(3); return s.charAt(0) === "0" ? s.slice(1) : s; }
    if (kind === "era") return v.toFixed(2);
    return String(Math.round(v));
  }
  function countUp(el) {
    var target = parseFloat(el.getAttribute("data-count")), kind = el.getAttribute("data-kind");
    if (isNaN(target) || reduce || kind === "ip") return;  // innings use thirds (45.1, 45.2): no count-up
    var start = null, dur = 900, from = kind === "era" ? target * 2 + 1 : 0;
    function step(t) {
      if (!start) start = t;
      var p = Math.min((t - start) / dur, 1), e = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(from + (target - from) * e, kind);
      if (p < 1) requestAnimationFrame(step); else el.textContent = fmt(target, kind);
    }
    requestAnimationFrame(step);
  }
  var nums = document.querySelectorAll("[data-count]");
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { if (en.isIntersecting) { countUp(en.target); io.unobserve(en.target); } });
    }, { threshold: 0.4 });
    nums.forEach(function (n) { io.observe(n); });
  }

  // News filter by player.
  document.querySelectorAll(".news .filters").forEach(function (bar) {
    bar.hidden = false;
    bar.addEventListener("click", function (e) {
      var b = e.target.closest("[data-filter]"); if (!b) return;
      bar.querySelectorAll(".chip").forEach(function (c) { c.classList.toggle("is-on", c === b); });
      var f = b.getAttribute("data-filter");
      document.querySelectorAll(".feed__item").forEach(function (it) {
        it.hidden = f !== "all" && (" " + it.getAttribute("data-players") + " ").indexOf(" " + f + " ") < 0;
      });
    });
  });

  // Schedule filter on team pages.
  document.querySelectorAll(".tcard--page .filters").forEach(function (bar) {
    bar.hidden = false;
    bar.addEventListener("click", function (e) {
      var b = e.target.closest("[data-sched]"); if (!b) return;
      bar.querySelectorAll(".chip").forEach(function (c) { c.classList.toggle("is-on", c === b); });
      var f = b.getAttribute("data-sched");
      document.querySelectorAll(".games--full .game").forEach(function (g) {
        g.hidden = f !== "all" && g.getAttribute("data-kind") !== f;
      });
    });
  });

  // Tiny Tyson: a piece of Cheetahs history. He shows up on ONE standout card or
  // news item per visit (picked at random from everything that qualifies; see README).
  var tpl = document.getElementById("tt-template");
  var spots = Array.prototype.slice.call(document.querySelectorAll("[data-tt]"));
  if (tpl && spots.length) {
    var spot = spots[Math.floor(Math.random() * spots.length)];
    var tt = tpl.content.firstElementChild.cloneNode(true);
    tt.setAttribute("tabindex", "0");
    var who = spot.querySelector(".pcard__name, h3");
    tt.querySelector(".tt__bubble").textContent = "Tiny Tyson approves: " + spot.getAttribute("data-tt").split("; ")[0];
    tt.setAttribute("aria-label", "Tiny Tyson approves " + (who ? who.textContent.trim() : "") + ": " + spot.getAttribute("data-tt"));
    tt.addEventListener("click", function () { tt.classList.toggle("is-open"); });
    spot.appendChild(tt);
  }
  // Secret: the little figure in the footer sends him across the screen.
  var secret = document.querySelector("[data-tt-secret]");
  if (secret) secret.addEventListener("click", function () {
    var img = document.createElement("img");
    img.src = secret.querySelector("img").src; img.alt = ""; img.className = "tt-run";
    document.body.appendChild(img);
    setTimeout(function () { img.remove(); }, 4200);
  });
})();
