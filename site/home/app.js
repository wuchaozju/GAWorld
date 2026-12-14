
var gwURL = globalThis.GAWorldURL ? globalThis.GAWorldURL.url : function (value) { return value; };
var gwHTML = globalThis.GAWorldURL ? globalThis.GAWorldURL.html : function (value) { return value; };
/* GAWorld: an illustrated field guide, entirely local and independent of simulation. */
(function () {
  "use strict";
  var legacyView = window.location.hash.slice(1);
  var legacyViews = [
    "dashboard",
    "simviz",
    "city",
    "analytics",
    "studio",
    "organizations",
    "population",
    "play",
    "survey",
    "collaboration",
    "games",
    "external",
    "admin",
    "settings",
    "docs",
    "worlds",
  ];
  if (legacyViews.includes(legacyView)) {
    window.location.replace(
      gwURL("/console" + window.location.search + window.location.hash),
    );
    return;
  }
  var entries = Array.from(document.querySelectorAll("[data-en]")).map(
    function (el) {
      return { el: el, zh: el.innerHTML, en: el.dataset.en };
    },
  );
  var language = "zh",
    scene = 0,
    resident = 0,
    persona = "family",
    network = "family";
  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  var motionOverride = null;
  try {
    language = localStorage.getItem("gaworld-language") === "en" ? "en" : "zh";
    var savedMotion = localStorage.getItem("gaworld.landing.motion");
    if (savedMotion === "paused" || savedMotion === "running")
      motionOverride = savedMotion;
  } catch (_) {}
  // One illustrated morning, not a live feed or a sample of research results.
  var morning = [
    {
      arrival: 6,
      zh: ["林夏", "护士", "八点交班，得赶上这班车。", "我把新时刻表发给了同事。", "这下能早点到医院交班了。"],
      en: ["Lin Xia", "Nurse", "My shift starts at eight.", "I sent the times to my team.", "More time before my shift."],
    },
    {
      arrival: 12,
      zh: ["陈远", "工程师", "送完女儿，刚到车站。", "邻居约我拼车送孩子。", "晚了两分钟，还是等下一班。"],
      en: ["Chen Yuan", "Engineer", "School drop-off, then work.", "A neighbor offered a ride.", "Missed it by two minutes."],
    },
    {
      arrival: 9,
      zh: ["唐悦", "店主", "赶去开店，得比熟客先到。", "熟客说，明早会来得更早。", "赶上了，能提前开门了。"],
      en: ["Tang Yue", "Shop owner", "Time to open up the shop.", "My regulars may come early.", "I can open the shop earlier."],
    },
    {
      arrival: 16,
      zh: ["周伯", "退休教师", "散完步，坐车回家吃早饭。", "我在邻里群里看到了新班次。", "我照旧坐七点二十那班。"],
      en: ["Mr. Zhou", "Retired teacher", "A walk before the bus home.", "Neighbors shared the news.", "Still the 7:20 bus for me."],
    },
  ];
  // Minutes after 07:00. Both worlds use the very same arrival.
  var regularBus = 20, extraBus = 10;
  function waitPair(arrival) {
    var nextBus = arrival <= extraBus ? extraBus : regularBus;
    return {
      time: "07:" + String(arrival).padStart(2, "0"),
      usual: regularBus - arrival,
      extra: nextBus - arrival,
      change: nextBus - regularBus,
    };
  }
  function renderExamples() {
    var rows = morning.map(function (person) {
      var wait = waitPair(person.arrival);
      var row = document.createElement("tr");
      [person[language][0], wait.time, wait.usual, wait.extra, String(wait.change).replace("-", "−")]
        .forEach(function (value, i) {
          var cell = document.createElement(i === 0 ? "th" : "td");
          if (i === 0) cell.scope = "row";
          cell.textContent = value;
          row.appendChild(cell);
        });
      return row;
    });
    document.getElementById("morning-examples").replaceChildren(...rows);
  }
  var text = {
    zh: {
      scenes: [
        ["走进城市", "/console#city"],
        ["采访居民", "/console#survey"],
        ["比较平行世界", "/console#worlds"],
      ],
      persona: {
        family: "送孩子去幼儿园，林夏得先绕到街区另一头。她把闹钟提前了十分钟。",
        work: "上周工作交接时迟到过一次。这回，林夏决定提早一班出发。",
        change: "窗外突然下起雨。林夏收起骑行头盔，查了查最近一班公交。",
      },
      network: {
        family: "林夏赶早班车，家人接手了今天的送学安排。",
        work: "接到林夏的消息，同事把新时刻表贴在了值班室。",
        community: "消息转进邻里群。街口的唐悦看到了，开始琢磨要不要早点开门。",
      },
      pause: "暂停动画",
      play: "播放动画",
      title: "GAWorld · 从一个人，到整个世界",
    },
    en: {
      scenes: [
        ["Explore cities", "/console#city"],
        ["Interview residents", "/console#survey"],
        ["Compare worlds", "/console#worlds"],
      ],
      persona: {
        family: "A detour to kindergarten means Lin Xia sets her alarm ten minutes earlier.",
        work: "After arriving late for a shift last week, Lin Xia takes an earlier bus.",
        change:
          "Rain starts. Lin Xia puts down her bike helmet and checks the bus schedule.",
      },
      network: {
        family: "Lin Xia catches the early bus. Her family takes over the school run.",
        work: "A colleague pins the timetable Lin Xia sent on the staff noticeboard.",
        community:
          "A neighbor forwards the news to a group chat. Tang Yue considers opening her shop earlier.",
      },
      pause: "Pause animation",
      play: "Play animation",
      title: "GAWorld · From a person to a whole world",
    },
  };
  var tabs = Array.from(document.querySelectorAll("[data-scene]"));
  var canvas = document.getElementById("world-canvas");
  var viewport = document.getElementById("world-panel");
  var context = null;
  try {
    context = canvas.getContext("2d");
  } catch (_) {}
  var city = context && window.createCityScene?.(context);
  var residents = document.getElementById("residents");
  var pins = city ? morning.map(function (_, index) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "resident-pin";
    button.addEventListener("click", function () {
      resident = scene === 2 ? (resident + 1) % morning.length : index;
      updateResidents();
      draw();
    });
    residents.appendChild(button);
    return button;
  }) : [];

  function placePin(el, anchor) {
    el.style.setProperty("--pin-x", (anchor[0] / 800) * 100 + "%");
    el.style.setProperty("--pin-y", (anchor[1] / 530) * 100 + "%");
    el.style.setProperty("--pin-size", (anchor[2] * 2.25 / 800) * 100 + "cqw");
  }

  function updateResidents() {
    if (!city) return;
    var comparison = scene === 2;
    var anchors = city.anchors[scene];
    var person = morning[resident][language];
    var english = language === "en";
    pins.forEach(function (pin, i) {
      pin.hidden = !anchors[i];
      if (pin.hidden) return;
      placePin(pin, anchors[i]);
      if (comparison) {
        pin.removeAttribute("aria-pressed");
        pin.setAttribute("aria-label", english ? "Show next resident" : "换一位居民");
      } else {
        pin.setAttribute("aria-pressed", String(resident === i));
        pin.setAttribute("aria-label", morning[i][language].slice(0, 2).join(" · "));
      }
    });
    placePin(viewport, anchors[comparison ? 0 : resident]);
    viewport.classList.toggle("quote-below", !comparison && resident === 2);
    viewport.classList.toggle("quote-inset", !comparison && resident === 3);
    document.getElementById("resident-name").textContent = person[0];
    document.getElementById("resident-role").textContent = person[1];
    var wait = waitPair(morning[resident].arrival);
    document.getElementById("story-time").textContent = comparison
      ? (english ? "At stop " : "到站 ") + wait.time : wait.time;
    document.getElementById("resident-quote").textContent = person[scene + 2];
    document.getElementById("world-waits").hidden = !comparison;
    if (comparison) {
      var waitLabel = function (minutes) {
        return english ? minutes + " min wait" : "等 " + minutes + " 分钟";
      };
      document.getElementById("wait-usual").textContent = waitLabel(wait.usual);
      document.getElementById("wait-extra").textContent = waitLabel(wait.extra);
    }
    document.getElementById("scene-hint").textContent = english
      ? "Demo · Tap a portrait" : "示例 · 点头像切换居民";
  }
  var frame = null,
    previousTime = null,
    elapsed = 0,
    heroVisible = true;
  var width = 800,
    height = 530,
    pixelRatio = 1;
  function running() {
    return motionOverride ? motionOverride === "running" : !reduce.matches;
  }
  function updateDynamicText() {
    var copy = text[language],
      item = copy.scenes[scene];
    document.getElementById("scene-title").textContent = item[0];
    document.getElementById("scene-link").href = gwURL(item[1]);
    viewport.setAttribute("aria-labelledby", "tab-" + scene);
    updateResidents();
    tabs.forEach(function (tab, i) {
      tab.setAttribute("aria-selected", String(i === scene));
      tab.tabIndex = i === scene ? 0 : -1;
    });
    document.getElementById("persona-insight").textContent =
      copy.persona[persona];
    document.getElementById("network-caption").textContent =
      copy.network[network];
    updateMotionLabel();
  }
  function setLanguage() {
    document.documentElement.lang = language === "zh" ? "zh-CN" : "en";
    entries.forEach(function (entry) {
      entry.el.innerHTML = gwHTML(language === "zh" ? entry.zh : entry.en);
    });
    var button = document.getElementById("language");
    button.textContent = language === "zh" ? "EN" : "中文";
    button.setAttribute(
      "aria-label",
      language === "zh" ? "Switch to English" : "切换为中文",
    );
    [
      ["#main-nav", "主导航", "Main navigation"],
      ["#residents", "选择示例居民", "Choose an example resident"],
      [".scene-nav", "示意视角", "Illustration views"],
      [".persona-switch", "人物决策情境", "Decision contexts"],
      [".network-switch", "关系类型", "Types of connection"],
    ].forEach(function (labels) {
      document
        .querySelector(labels[0])
        .setAttribute("aria-label", labels[language === "zh" ? 1 : 2]);
    });
    document.title = text[language].title;
    renderExamples();
    updateBranch();
    updateDynamicText();
  }
  document.getElementById("language").addEventListener("click", function () {
    language = language === "zh" ? "en" : "zh";
    try {
      localStorage.setItem("gaworld-language", language);
    } catch (_) {}
    setLanguage();
  });
  function chooseScene(index) {
    scene = index;
    updateDynamicText();
    draw();
  }
  tabs.forEach(function (tab, index) {
    tab.addEventListener("click", function () {
      chooseScene(index);
    });
    tab.addEventListener("keydown", function (event) {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key))
        return;
      event.preventDefault();
      chooseScene(
        event.key === "Home"
          ? 0
          : event.key === "End"
            ? 2
            : (scene + (event.key === "ArrowRight" ? 1 : 2)) % 3,
      );
      tabs[scene].focus();
    });
  });
  document.querySelectorAll("[data-persona]").forEach(function (button) {
    button.addEventListener("click", function () {
      persona = button.dataset.persona;
      document.querySelectorAll("[data-persona]").forEach(function (other) {
        other.setAttribute("aria-pressed", String(other === button));
      });
      updateDynamicText();
    });
  });
  document.querySelectorAll("[data-network]").forEach(function (button) {
    button.addEventListener("click", function () {
      network = button.dataset.network;
      document.getElementById("social-network").dataset.layer = network;
      document.querySelectorAll("[data-network]").forEach(function (other) {
        other.setAttribute("aria-pressed", String(other === button));
      });
      updateDynamicText();
    });
  });
  var slider = document.getElementById("intervention-level");
  function updateBranch() {
    // Five rows of twenty. The filled path covers complete rows and a
    // partial row without creating 100 separate DOM nodes per input event.
    var count = Number(slider.value);
    var y = Math.floor(count / 20) * 27;
    var x = (count % 20) * 24;
    document.getElementById("intervention-curve").setAttribute(
      "d", "M0 0H480V" + y + "H" + x + "V" + (y + 27) + "H0Z",
    );
    document.getElementById("intervention-value").textContent = String(count);
    var saved = (count * (regularBus - extraBus) / 100).toFixed(1);
    document.getElementById("minutes-saved").textContent = saved;
    document.getElementById("mean-change").textContent = (count ? "−" : "") + saved;
    slider.setAttribute("aria-valuetext", language === "zh"
      ? count + " 人，人均少等 " + saved + " 分钟"
      : count + " passengers, " + saved + " minutes saved per person");
  }
  slider.addEventListener("input", updateBranch);
  document
    .getElementById("persona-insight")
    .setAttribute("aria-live", "polite");
  document
    .getElementById("network-caption")
    .setAttribute("aria-live", "polite");

  function updateMotionLabel() {
    var label = running() ? text[language].pause : text[language].play;
    document.getElementById("motion-label").textContent = label;
    document.getElementById("motion-toggle").title = label;
  }

  // The renderer only runs while it can be seen, and freezes its clock on pause.
  function syncAnimation() {
    var active = running();
    document.documentElement.dataset.motion = active ? "running" : "paused";
    document
      .getElementById("motion-toggle")
      .setAttribute("aria-pressed", String(!active));
    updateMotionLabel();
    document.querySelectorAll("svg").forEach(function (svg) {
      if (!active || document.hidden || svg.closest(".is-outside")) {
        if (svg.pauseAnimations) svg.pauseAnimations();
      } else if (svg.unpauseAnimations) svg.unpauseAnimations();
    });
    if (frame !== null) {
      cancelAnimationFrame(frame);
      frame = null;
    }
    previousTime = null;
    if (active && !document.hidden && heroVisible && city)
      frame = requestAnimationFrame(tick);
    draw();
  }
  document
    .getElementById("motion-toggle")
    .addEventListener("click", function () {
      motionOverride = running() ? "paused" : "running";
      try {
        localStorage.setItem("gaworld.landing.motion", motionOverride);
      } catch (_) {}
      syncAnimation();
    });
  reduce.addEventListener("change", syncAnimation);
  document.addEventListener("visibilitychange", function () {
    document.documentElement.classList.toggle("page-hidden", document.hidden);
    syncAnimation();
  });
  function tick(now) {
    frame = null;
    if (!running() || document.hidden || !heroVisible) return;
    if (previousTime !== null)
      elapsed += Math.min((now - previousTime) / 1000, 0.06);
    previousTime = now;
    draw();
    frame = requestAnimationFrame(tick);
  }
  function draw() {
    if (!city || !width || !height) return;
    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
    context.clearRect(0, 0, width, height);
    var scale = Math.min(width / 800, height / 530);
    context.translate(width / 2, height / 2);
    context.scale(scale, scale);
    context.translate(-400, -265);
    city.draw(scene, elapsed, document.documentElement.dataset.theme === "dark", resident);
  }
  function resize() {
    if (!context) return;
    width = viewport.clientWidth;
    height = viewport.clientHeight;
    pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.max(1, Math.round(width * pixelRatio));
    canvas.height = Math.max(1, Math.round(height * pixelRatio));
    viewport.classList.add("canvas-ready");
    draw();
  }
  if (city) {
    resize();
    new MutationObserver(draw).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme", "lang"],
    });
    if (typeof ResizeObserver !== "undefined")
      new ResizeObserver(resize).observe(viewport);
    else window.addEventListener("resize", resize);
  }
  if (typeof IntersectionObserver !== "undefined") {
    var visibility = new IntersectionObserver(
      function (items) {
        items.forEach(function (item) {
          item.target.classList.toggle("is-outside", !item.isIntersecting);
          item.target.querySelectorAll("svg").forEach(function (svg) {
            if (!item.isIntersecting || !running() || document.hidden) {
              if (svg.pauseAnimations) svg.pauseAnimations();
            } else if (svg.unpauseAnimations) svg.unpauseAnimations();
          });
          if (item.target === viewport) {
            heroVisible = item.isIntersecting;
            syncAnimation();
          }
        });
      },
      { rootMargin: "100px" },
    );
    [
      viewport,
      document.querySelector(".tools-section"),
      document.querySelector(".mind-diagram"),
      document.querySelector(".network-panel"),
      document.querySelector(".branch-diagram"),
      document.querySelector(".closing"),
    ].forEach(function (el) {
      visibility.observe(el);
    });
    if (!reduce.matches) {
      var reveal = new IntersectionObserver(
        function (items) {
          items.forEach(function (item) {
            if (item.isIntersecting) {
              item.target.classList.add("is-visible");
              reveal.unobserve(item.target);
            }
          });
        },
        { threshold: 0.08 },
      );
      document.querySelectorAll(".reveal").forEach(function (el) {
        if (el.getBoundingClientRect().top > window.innerHeight) {
          el.classList.add("will-reveal");
          reveal.observe(el);
        }
      });
    }
  }
  // A short marker follows the section being read. Leave the header neutral
  // at the top and when the reader is outside the three linked chapters.
  var chapterLinks = Array.from(document.querySelectorAll('#main-nav a[href^="#"]'));
  var chapters = chapterLinks.map(function (link) { return document.querySelector(link.hash); });
  var currentChapter = -1;
  function markChapter() {
    var line = header.offsetHeight + 32;
    var current = chapters.findIndex(function (section) {
      var rect = section.getBoundingClientRect();
      return rect.top <= line && rect.bottom > line;
    });
    var ties = document.getElementById("connections").getBoundingClientRect();
    if (ties.top <= line && ties.bottom > line)
      current = chapterLinks.findIndex(function (link) { return link.hash === "#story"; });
    if (current === currentChapter) return;
    currentChapter = current;
    chapterLinks.forEach(function (link, i) {
      if (i === current) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }
  window.addEventListener("scroll", markChapter, { passive: true });
  window.addEventListener("resize", markChapter);
  var menu = document.getElementById("menu-toggle"),
    nav = document.getElementById("main-nav"),
    navigationPanel = document.getElementById("navigation-panel"),
    homeTools = document.getElementById("homeTools"),
    header = document.querySelector(".header"),
    mobileNav = window.matchMedia("(max-width: 1100px)");
  markChapter();
  var menuBackground = Array.from(document.querySelectorAll("main, footer"));
  function closeMenu(restoreFocus) {
    var wasOpen = menu.getAttribute("aria-expanded") === "true";
    menu.setAttribute("aria-expanded", "false");
    navigationPanel.classList.remove("is-open");
    document.body.classList.remove("menu-open");
    menuBackground.forEach(function (el) { el.inert = false; });
    homeTools.open = false;
    if (restoreFocus && wasOpen) menu.focus();
  }
  menu.addEventListener("click", function () {
    if (menu.getAttribute("aria-expanded") === "true") {
      closeMenu(true);
      return;
    }
    menu.setAttribute("aria-expanded", "true");
    navigationPanel.classList.add("is-open");
    document.body.classList.add("menu-open");
    menuBackground.forEach(function (el) { el.inert = true; });
    homeTools.open = true;
    nav.querySelector("a").focus();
  });
  header.addEventListener("click", function (event) {
    if (event.target.closest("a")) closeMenu(mobileNav.matches);
  });
  document.addEventListener("click", function (event) {
    if (!header.contains(event.target)) closeMenu(false);
    else if (!mobileNav.matches && !homeTools.contains(event.target)) homeTools.open = false;
  });
  homeTools.addEventListener("focusout", function () {
    setTimeout(function () {
      if (!mobileNav.matches && !homeTools.contains(document.activeElement)) homeTools.open = false;
    }, 0);
  });
  document.addEventListener("keydown", function (event) {
    var expanded = menu.getAttribute("aria-expanded") === "true";
    if (event.key === "Escape") {
      if (expanded) { event.preventDefault(); closeMenu(true); }
      else if (homeTools.open) {
        event.preventDefault();
        homeTools.open = false;
        homeTools.querySelector("summary").focus();
      }
    }
    if (event.key === "Tab" && expanded) {
      var stops = Array.from(header.querySelectorAll("a, button, select, summary"))
        .filter(function (el) { return el.getClientRects().length && !el.disabled; });
      var first = stops[0], last = stops[stops.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
  });
  mobileNav.addEventListener("change", function () {
    var focused = navigationPanel.contains(document.activeElement);
    closeMenu(false);
    if (focused) {
      if (mobileNav.matches) menu.focus();
      else nav.querySelector("a").focus();
    }
  });
  document
    .getElementById("copy-install")
    .addEventListener("click", async function () {
      var code = document.getElementById("install-command"),
        success = false;
      try {
        await navigator.clipboard.writeText(code.textContent);
        success = true;
      } catch (_) {
        var selection = window.getSelection(),
          range = document.createRange();
        range.selectNodeContents(code);
        selection.removeAllRanges();
        selection.addRange(range);
        try {
          success = document.execCommand("copy");
        } catch (_) {}
        if (success) selection.removeAllRanges();
      }
      document.getElementById("copy-status").textContent = success
        ? language === "zh"
          ? "已复制安装与启动命令。"
          : "Installation and launch commands copied."
        : language === "zh"
          ? "命令已选中，请手动复制。"
          : "Commands selected. Please copy them manually.";
    });
  document.documentElement.classList.add("js-ready");
  setLanguage();
  syncAnimation();
})();
