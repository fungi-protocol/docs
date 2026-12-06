// Replaces the audio elements contrib/narration.py puts at the top of a
// chapter with a player that floats at the bottom of the page, opened from
// the menu bar, and marks the paragraph being read. Without JavaScript the
// plain audio elements stay.
(function () {
  "use strict";

  const players = document.querySelectorAll(".narration");
  // A page without narration, like the print page, has no block.
  if (players.length !== 1) return;
  const block = players[0];

  const SPEEDS = [1, 1.25, 1.5, 2];
  // SVG path data (the d attribute) of 24×24 Material Icons, Apache-2.0:
  // https://github.com/google/material-design-icons
  const ICONS = {
    play: "M8 5v14l11-7z",
    pause: "M6 19h4V5H6v14zm8-14v14h4V5h-4z",
    previous: "M6 6h2v12H6zm3.5 6l8.5 6V6z",
    next: "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
    speaker:
      "M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z",
  };
  // Seconds into a section after which Previous restarts it.
  const RESTART = 3;
  // Slack for a position read back just before the start it was set to.
  const EPSILON = 0.05;

  // Storage may be refused, in a private window for example; the player
  // then forgets its settings with the page.
  function load(key) {
    try {
      return localStorage.getItem("narration-" + key);
    } catch (e) {
      return null;
    }
  }
  function save(key, value) {
    try {
      localStorage.setItem("narration-" + key, value);
    } catch (e) {}
  }
  function forget(key) {
    try {
      localStorage.removeItem("narration-" + key);
    } catch (e) {}
  }

  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const shape = document.createElementNS("http://www.w3.org/2000/svg", "path");
    shape.setAttribute("d", ICONS[name]);
    svg.append(shape);
    return svg;
  }

  function element(tag, className, label) {
    const node = document.createElement(tag);
    node.className = className;
    if (tag === "button") node.type = "button";
    if (label) {
      node.title = label;
      node.setAttribute("aria-label", label);
    }
    return node;
  }

  function clock(seconds) {
    if (!isFinite(seconds)) return "--:--";
    const s = Math.floor(seconds);
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  function spoken(seconds) {
    const s = Math.round(seconds);
    const unit = (n, word) => n + " " + word + (n === 1 ? "" : "s");
    const parts = [];
    if (s >= 60) parts.push(unit(Math.floor(s / 60), "minute"));
    if (s % 60 || !parts.length) parts.push(unit(s % 60, "second"));
    return parts.join(" ");
  }

  const audios = Array.from(block.querySelectorAll("audio"));
  const voices = audios.map((a) => a.dataset.voice);
  const sources = new Map(audios.map((a) => [a.dataset.voice, a.getAttribute("src")]));
  // Each voice's sections, with the start and end of each and of its units.
  const timings = new Map(audios.map((a) => [a.dataset.voice, JSON.parse(a.dataset.sections)]));
  const elements = new Map(Array.from(document.querySelectorAll("main [data-unit]"), (n) => [Number(n.dataset.unit), n]));
  // A heading's button sits beside it, out of its name, in a wrapper made
  // now: moving the heading when the player opens would drop a caret in it.
  for (const node of elements.values())
    if (/^H\d$/.test(node.tagName)) {
      const wrapper = element("div", "narration-heading");
      node.replaceWith(wrapper);
      wrapper.append(node);
    }
  const heading = document.querySelector("main h1")?.textContent.trim();
  const chapter = heading || document.title;
  const page = location.pathname;
  const savedVoice = load("voice");
  const savedSpeed = Number(load("speed"));
  let voice = voices.includes(savedVoice) ? savedVoice : voices[0];
  let speed = SPEEDS.includes(savedSpeed) ? savedSpeed : 1;
  let sections = [];
  let units = [];
  block.hidden = true;

  function useVoice(v) {
    voice = v;
    sections = timings.get(v);
    units = sections.flatMap((s) => s.paragraphs);
  }
  useVoice(voice);

  const last = (list, t) => list.findLast((x) => x.start <= t + EPSILON) || list[0];

  // A place in the text, the same in every voice: a unit and how far into it.
  function placeAt(t) {
    const unit = last(units, t);
    if (!unit) return { time: t };
    return { id: unit.id, fraction: Math.min(1, Math.max(0, (t - unit.start) / (unit.end - unit.start || 1))) };
  }
  function timeOf(place) {
    const unit = units.find((u) => u.id === place.id);
    return unit ? unit.start + place.fraction * (unit.end - unit.start) : place.time || 0;
  }

  const audio = new Audio();
  audio.preload = "metadata";
  // A start set before the audio's metadata loads, applied once it does.
  let startAt = null;
  const now = () => (startAt === null ? audio.currentTime : startAt);

  // Where the reader stopped on this page, kept with its audio's file name,
  // the same in every voice, so that it resets when the text changes. The
  // link's query, the hash of each voice's audio, is not part of it.
  const audioName = () => new URL(sources.get(voice), location.href).pathname.split("/").pop();
  function remember() {
    if (!audio.src) return;
    if (audio.ended) forget("position-" + page);
    else save("position-" + page, JSON.stringify({ audio: audioName(), ...placeAt(now()) }));
  }
  function recall() {
    try {
      const saved = JSON.parse(load("position-" + page));
      return saved?.audio === audioName() ? timeOf(saved) : 0;
    } catch (e) {
      return 0;
    }
  }

  const capsule = element("div", "narration-capsule");
  capsule.id = "narration-player";
  capsule.setAttribute("role", "region");
  capsule.setAttribute("aria-label", "Narration");
  capsule.hidden = true;

  const previous = element("button", "narration-skip", "Previous section");
  previous.append(icon("previous"));
  const play = element("button", "narration-play", "Play narration");
  const playIcon = icon("play");
  play.append(playIcon);
  const next = element("button", "narration-skip", "Next section");
  next.append(icon("next"));
  // Neither has a section to go to until follow() finds the current one.
  for (const skip of [previous, next]) skip.setAttribute("aria-disabled", "true");

  const timeline = element("input", "narration-timeline", "Seek");
  timeline.type = "range";
  timeline.min = 0;
  timeline.max = 0;
  timeline.step = "any";
  timeline.value = 0;
  timeline.setAttribute("aria-keyshortcuts", "ArrowLeft ArrowRight PageUp PageDown Home End");
  const marks = element("div", "narration-marks");
  marks.setAttribute("aria-hidden", "true");
  const track = element("div", "narration-track");
  track.append(timeline, marks);

  const time = element("span", "narration-time");
  time.setAttribute("aria-hidden", "true");
  const here = element("button", "narration-here");
  here.textContent = "From here";
  here.setAttribute("aria-label", "Play from here");
  const rate = element("select", "narration-rate", "Speed");
  for (const s of SPEEDS) {
    const option = new Option(s + "×", s, false, s === speed);
    option.setAttribute("aria-label", s === 1 ? "1, normal speed" : s + " times speed");
    rate.append(option);
  }
  // A live region without the status role, which screen readers name as
  // they read past it while it is empty.
  const status = element("span", "narration-status");
  status.setAttribute("aria-live", "polite");
  const close = element("button", "narration-close", "Close narration");
  close.textContent = "×";

  capsule.append(previous, play, next, track, time, here, rate);
  if (voices.length > 1) {
    const select = element("select", "narration-voice", "Voice");
    for (const v of voices) select.append(new Option(v, v, false, v === voice));
    select.addEventListener("change", () => {
      const place = placeAt(now());
      const resume = !audio.paused;
      useVoice(select.value);
      save("voice", voice);
      setSource(timeOf(place));
      follow();
      if (resume) start();
    });
    capsule.append(select);
  }
  capsule.append(status, close);
  document.body.append(capsule);

  const toggle = element("button", "icon-button narration-toggle", "Listen to this page");
  toggle.setAttribute("aria-expanded", "false");
  toggle.setAttribute("aria-controls", capsule.id);
  toggle.append(icon("speaker"));
  document.querySelector("#mdbook-menu-bar .left-buttons")?.append(toggle);

  function setSource(at) {
    audio.src = sources.get(voice);
    audio.defaultPlaybackRate = audio.playbackRate = speed;
    startAt = at;
  }

  function start() {
    audio.play().catch((e) => {
      if (e.name !== "AbortError") status.textContent = "The narration could not be played.";
    });
  }

  // Whether a node shows above the player, in part or wholly.
  function inView(node, wholly = false) {
    const box = node.getBoundingClientRect();
    const bottom = capsule.hidden ? innerHeight : capsule.getBoundingClientRect().top;
    return wholly ? box.top >= 0 && box.bottom <= bottom : box.bottom > 0 && box.top < bottom;
  }
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  function reveal(node) {
    node?.scrollIntoView({ block: "nearest", behavior: motion.matches ? "auto" : "smooth" });
  }

  let gutter = false;
  function addGutter() {
    if (gutter) return;
    gutter = true;
    for (const [id, node] of elements) {
      // Out of the tab order but in reach of a screen reader's cursor.
      const button = element("button", "narration-from", "Play from here");
      button.tabIndex = -1;
      button.append(icon("play"));
      button.addEventListener("click", () => playFrom(id));
      node.classList.add("narration-unit");
      if (/^H\d$/.test(node.tagName)) node.before(button);
      else node.prepend(button);
    }
  }

  // The current unit, section and timeline mark, and what follows them.
  let current = null;
  let lit = null;
  let section = null;
  let markList = [];
  function follow(jump = false) {
    const t = now();
    current = last(units, t) || null;
    const node = current && elements.get(current.id);
    if (node && node !== lit) {
      lit?.classList.remove("narration-current");
      node.classList.add("narration-current");
      // The page follows the narration while the reader can see where it was.
      if (!jump && !dragging && lit && inView(lit)) reveal(node);
      lit = node;
    }
    if (jump) reveal(node);
    const s = last(sections, t) || null;
    if (s !== section) {
      section = s;
      showSection(t);
    }
    const i = sections.indexOf(section);
    previous.setAttribute("aria-disabled", String(i < 0 || (i === 0 && t - section.start <= RESTART)));
    next.setAttribute("aria-disabled", String(i < 0 || i === sections.length - 1));
  }

  // Marks the section at t on the timeline and names it to the system's media
  // controls.
  function showSection(t) {
    const active = last(markList, t);
    for (const m of markList) m.node.classList.toggle("narration-mark-active", m === active);
    if ("mediaSession" in navigator && section)
      navigator.mediaSession.metadata = new MediaMetadata({ title: section.title || chapter, album: chapter });
  }

  // Explicit jumps bring their paragraph into view; dragging the slider
  // waits for its release.
  function seek(t, jump = true) {
    if (!isFinite(t)) return;
    t = Math.max(0, Math.min(t, audio.duration || Infinity));
    if (startAt !== null) startAt = t;
    else audio.currentTime = t;
    showTime(true);
    follow(jump);
    describe();
    positionState();
  }
  function seekBy(by) {
    seek(now() + by);
  }
  function toPrevious() {
    if (previous.getAttribute("aria-disabled") === "true") return;
    const i = sections.indexOf(section);
    seek(now() - section.start > RESTART || i === 0 ? section.start : sections[i - 1].start);
  }
  function toNext() {
    if (next.getAttribute("aria-disabled") === "true") return;
    seek(sections[sections.indexOf(section) + 1].start);
  }
  function playFrom(id) {
    seek(timeOf({ id, fraction: 0 }));
    start();
  }

  // The node a selection starts at. Chromium puts a screen reader's caret on
  // a list, at the offset of an item.
  function anchorOf(selection) {
    const anchor = selection?.anchorNode;
    return anchor?.nodeType === 1 ? anchor.childNodes[selection.anchorOffset] ?? anchor : anchor;
  }

  // The unit of a node: the first unit read inside it, as the heading at
  // the start of a list item, or else the innermost unit holding it, a
  // nested list item rather than the item around it.
  function unitOf(node) {
    const units = [...elements];
    const inside = units.filter(([, n]) => node.contains(n)).map(([id]) => id);
    if (inside.length) return Math.min(...inside);
    return units.findLast(([, n]) => n.contains(node))?.[0] ?? null;
  }

  // The unit of the caret when it last was in the text. Focus moving into
  // the player takes the caret along, and may scroll its unit out of view.
  let caret = null;
  document.addEventListener("selectionchange", () => {
    const selection = getSelection();
    const anchor = anchorOf(selection);
    if (!anchor || capsule.contains(anchor)) return;
    // A screen reader's caret on a paragraph's button focuses it, and Firefox
    // then tabs from the top of the page, so the caret moves past it.
    const button = anchor.closest?.(".narration-from");
    if (button) return selection.collapse(button.nextSibling, 0);
    caret = unitOf(anchor);
  });

  // From the keyboard or a screen reader, the unit of the caret; from a
  // pointer, the unit holding the selection if it is in view, else the
  // first one wholly in view, in the order they are read: a list item's unit
  // comes before a heading's inside it in the page, but is read after it.
  function hereId(keyboard) {
    if (keyboard && caret !== null) return caret;
    const anchor = anchorOf(getSelection());
    const holder = anchor ? unitOf(anchor) : null;
    if (holder !== null && inView(elements.get(holder))) return holder;
    const ids = [...elements.keys()].sort((a, b) => a - b);
    return ids.find((id) => inView(elements.get(id), true)) ?? current?.id;
  }

  // A mark on the timeline at the start of each of the chapter's main
  // sections, those under its two shallowest heading levels, that jumps to
  // it. A mark closer than 2% to the one before is left out, so marks never
  // cover each other, except that a heading right below the chapter's start
  // takes its mark. Readers of the slider move between sections with PageUp
  // and PageDown.
  function mark() {
    const levels = [...new Set(sections.filter((s) => s.level).map((s) => s.level))].sort((a, b) => a - b);
    const deepest = levels[1] ?? levels[0];
    markList = [];
    for (const s of sections) {
      if (s.level > deepest) continue;
      const at = (100 * s.start) / audio.duration;
      const before = markList.at(-1);
      if (before && at - before.at < 2) {
        if (before.start !== sections[0].start) continue;
        markList.pop();
      }
      const button = element("button", "narration-mark");
      button.title = s.title || heading || "Start";
      button.tabIndex = -1;
      button.style.insetInlineStart = at + "%";
      button.addEventListener("mousedown", (e) => e.preventDefault());
      button.addEventListener("click", () => seek(s.start));
      markList.push({ start: s.start, at, node: button });
    }
    marks.replaceChildren(...markList.map((m) => m.node));
    follow();
    showSection(now());
  }

  function describe() {
    const t = now();
    const of = isFinite(audio.duration) ? " of " + spoken(audio.duration) : "";
    const title = section ? section.title || chapter : "";
    timeline.setAttribute("aria-valuetext", spoken(t) + of + (title ? ", " + title : ""));
  }

  // While the slider has focus during playback only seeks move it: a screen
  // reader repeats its value at every change.
  let dragging = false;
  function showTime(seeking) {
    const t = now();
    const held = document.activeElement === timeline && !audio.paused;
    if (!dragging && (seeking || !held)) timeline.value = t;
    if (!held) describe();
    timeline.style.setProperty("--progress", ((100 * t) / audio.duration || 0) + "%");
    time.textContent = clock(t) + " / " + clock(audio.duration);
  }

  function showState() {
    const playing = !audio.paused;
    playIcon.firstChild.setAttribute("d", ICONS[playing ? "pause" : "play"]);
    play.setAttribute("aria-label", playing ? "Pause narration" : "Play narration");
    play.title = play.getAttribute("aria-label");
    toggle.classList.toggle("narration-active", playing);
  }

  function show() {
    // The audio loads when the player first opens, so a reader who never
    // opens it downloads none of it.
    if (!audio.src) setSource(recall());
    addGutter();
    capsule.hidden = false;
    document.documentElement.classList.add("narration-open");
    toggle.setAttribute("aria-expanded", "true");
    follow();
    play.focus();
  }
  function hide() {
    capsule.hidden = true;
    document.documentElement.classList.remove("narration-open");
    toggle.setAttribute("aria-expanded", "false");
    audio.pause();
    toggle.focus();
  }

  toggle.addEventListener("click", () => (capsule.hidden ? show() : hide()));
  close.addEventListener("click", hide);
  // Only while focus is in the player, so Escape still closes mdbook's
  // search, and not on a select, whose Escape closes its own list. The
  // arrows stay with the player's controls, which mdbook turns into chapter
  // navigation.
  capsule.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && event.target.tagName !== "SELECT") hide();
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") event.stopPropagation();
  });
  play.addEventListener("click", () => (audio.paused ? start() : audio.pause()));
  previous.addEventListener("click", toPrevious);
  next.addEventListener("click", toNext);
  here.addEventListener("click", (event) => {
    const id = hereId(event.detail === 0);
    if (id != null) playFrom(id);
  });
  rate.addEventListener("change", () => {
    speed = Number(rate.value);
    audio.defaultPlaybackRate = audio.playbackRate = speed;
    save("speed", speed);
  });

  timeline.addEventListener("pointerdown", () => (dragging = true));
  addEventListener("pointerup", () => (dragging = false));
  addEventListener("pointercancel", () => (dragging = false));
  timeline.addEventListener("input", () => seek(Number(timeline.value), false));
  timeline.addEventListener("change", () => follow(true));
  // The slider's keys, kept from mdbook, which turns the arrows into
  // chapter navigation.
  const keys = {
    ArrowLeft: () => seekBy(-5),
    ArrowDown: () => seekBy(-5),
    ArrowRight: () => seekBy(5),
    ArrowUp: () => seekBy(5),
    PageUp: toPrevious,
    PageDown: toNext,
    Home: () => seek(0),
    End: () => seek(audio.duration),
  };
  timeline.addEventListener("keydown", (event) => {
    const action = keys[event.key];
    if (!action || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    event.stopPropagation();
    action();
  });

  audio.addEventListener("loadedmetadata", () => {
    if (startAt !== null) audio.currentTime = startAt;
    startAt = null;
    positionState();
  });
  audio.addEventListener("durationchange", () => {
    timeline.max = audio.duration;
    mark();
    showTime();
    positionState();
  });
  audio.addEventListener("timeupdate", () => {
    follow();
    showTime();
  });
  audio.addEventListener("ratechange", positionState);
  audio.addEventListener("play", showState);
  audio.addEventListener("playing", () => (status.textContent = ""));
  audio.addEventListener("pause", () => {
    showState();
    describe();
    remember();
  });
  audio.addEventListener("error", () => (status.textContent = "The narration could not be loaded."));
  addEventListener("pagehide", remember);
  document.addEventListener("visibilitychange", () => document.hidden && remember());

  function positionState() {
    if (!("mediaSession" in navigator) || !isFinite(audio.duration)) return;
    try {
      navigator.mediaSession.setPositionState({
        duration: audio.duration,
        playbackRate: audio.playbackRate,
        position: Math.min(now(), audio.duration),
      });
    } catch (e) {}
  }

  if ("mediaSession" in navigator) {
    const actions = {
      play: start,
      pause: () => audio.pause(),
      previoustrack: toPrevious,
      nexttrack: toNext,
      seekbackward: (d) => seekBy(-(d.seekOffset || 10)),
      seekforward: (d) => seekBy(d.seekOffset || 10),
      seekto: (d) => seek(d.seekTime),
    };
    for (const [action, handler] of Object.entries(actions)) {
      try {
        navigator.mediaSession.setActionHandler(action, handler);
      } catch (e) {}
    }
  }

  showTime();
  showState();
})();
