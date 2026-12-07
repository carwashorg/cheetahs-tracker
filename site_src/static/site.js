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

  // News: the newest 25 items (for everyone, or for the chosen player), with
  // "Load more" for the next 25. The whole archive is in the page, so it works offline too.
  document.querySelectorAll(".news").forEach(function (box) {
    var feed = box.querySelector(".feed"); if (!feed) return;
    var bar = box.querySelector(".filters");
    var more = box.querySelector(".more-btn");
    var step = parseInt(feed.getAttribute("data-page"), 10) || 25;
    var items = Array.prototype.slice.call(feed.querySelectorAll(".feed__item"));
    var filter = "all", shown = step;
    function matches(it) {
      return filter === "all" || (" " + it.getAttribute("data-players") + " ").indexOf(" " + filter + " ") >= 0;
    }
    function draw() {
      var n = 0, total = 0;
      items.forEach(function (it) {
        var ok = matches(it);
        if (ok) total++;
        it.hidden = !ok || n >= shown;
        if (ok && n < shown) n++;
      });
      if (more) {
        more.hidden = total <= shown;
        more.textContent = "Load more (" + (total - n) + " more)";
      }
    }
    if (bar) {
      bar.hidden = false;
      bar.addEventListener("click", function (e) {
        var b = e.target.closest("[data-filter]"); if (!b) return;
        bar.querySelectorAll(".chip").forEach(function (c) { c.classList.toggle("is-on", c === b); });
        filter = b.getAttribute("data-filter");
        shown = step;
        feed.scrollTop = 0;
        draw();
      });
    }
    if (more) more.addEventListener("click", function () { shown += step; draw(); });
    draw();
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
  // Only spots a visitor can see (older news beyond "Load more" doesn't count).
  var spots = Array.prototype.slice.call(document.querySelectorAll("[data-tt]"))
    .filter(function (el) { return !el.hidden; });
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

  // Illinois Players: sort by player (last name), college or class. Clicking the
  // same choice again flips A-Z / Z-A; an arrow shows the current direction.
  var ilTable = document.querySelector("[data-il-table]");
  if (ilTable) {
    var body = ilTable.tBodies[0], curKey = null, curDir = 1;
    var sortIl = function (key) {
      curDir = key === curKey ? -curDir : 1;
      curKey = key;
      var rows = Array.prototype.slice.call(body.rows);
      rows.sort(function (a, b) {
        var pa = a.getAttribute("data-player"), pb = b.getAttribute("data-player");
        if (key === "player") return curDir * pa.localeCompare(pb);
        var ka = a.getAttribute("data-" + key), kb = b.getAttribute("data-" + key);
        return curDir * ka.localeCompare(kb) || pa.localeCompare(pb);
      });
      rows.forEach(function (r) { body.appendChild(r); });
      document.querySelectorAll(".il [data-sort]").forEach(function (b) {
        var on = b.getAttribute("data-sort") === key;
        if (b.classList.contains("chip")) b.classList.toggle("is-on", on);
        b.setAttribute("data-dir", on ? (curDir === 1 ? "asc" : "desc") : "");
        var th = b.closest("th");
        if (th) th.setAttribute("aria-sort", on ? (curDir === 1 ? "ascending" : "descending") : "none");
      });
    };
    document.querySelectorAll(".il [data-sort]").forEach(function (b) {
      b.addEventListener("click", function () { sortIl(b.getAttribute("data-sort")); });
    });
    sortIl("player");
  }

  // Throwback photos: tapping a card photo that has them opens a small gallery.
  var tbWired = {};
  document.querySelectorAll("[data-tb-open]").forEach(function (btn) {
    var id = btn.getAttribute("data-tb-open"), dlg = document.getElementById(id);
    if (!dlg || !dlg.showModal) return;
    if (tbWired[id]) { btn.addEventListener("click", tbWired[id]); return; }  // camera icon and photo share one gallery
    var slides = dlg.querySelectorAll(".tb__slide"), count = dlg.querySelector("[data-tb-count]"), i = 0;
    function show(n) {
      i = (n + slides.length) % slides.length;
      slides.forEach(function (s, k) { s.hidden = k !== i; });
      if (count) count.textContent = (i + 1) + " / " + slides.length;
    }
    tbWired[id] = function () { show(0); dlg.showModal(); };
    btn.addEventListener("click", tbWired[id]);
    dlg.querySelectorAll("[data-tb-step]").forEach(function (b) {
      b.addEventListener("click", function () { show(i + parseInt(b.getAttribute("data-tb-step"), 10)); });
    });
    dlg.querySelector("[data-tb-close]").addEventListener("click", function () { dlg.close(); });
    dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });  // tap outside closes
    dlg.addEventListener("keydown", function (e) {
      if (slides.length > 1 && (e.key === "ArrowLeft" || e.key === "ArrowRight")) show(i + (e.key === "ArrowRight" ? 1 : -1));
    });
  });

  // Cheetahnooga highlights: insert the video only when the button is pressed, so it can start playing right away.
  Array.prototype.forEach.call(document.querySelectorAll("[data-hl]"), function (stage) {
    var btn = stage.querySelector("[data-hl-play]");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var f = document.createElement("iframe");
      f.src = stage.getAttribute("data-src");
      f.title = "Cheetahnooga highlights video";
      f.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
      f.setAttribute("allowfullscreen", "");
      f.referrerPolicy = "strict-origin-when-cross-origin";
      stage.innerHTML = "";
      stage.appendChild(f);
      f.focus();
    });
  });
})();
