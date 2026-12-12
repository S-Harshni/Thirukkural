// Chapter page: Tamil narration with word-by-word highlighting, commentary picker, keyboard navigation.
(() => {
  const data = JSON.parse(document.getElementById("page-data")?.textContent || "{}");
  const rate = parseFloat(document.body.dataset.speechRate || "1") || 1;
  const audio = new Audio();
  const player = document.getElementById("player");
  const statusEl = document.getElementById("player-status");
  const wordEl = document.getElementById("player-word");
  const stopBtn = document.getElementById("player-stop");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let seq = 0;
  let state = null; // { words, timeline, active, cards, button }
  let timer = null;

  function setRate() {
    audio.defaultPlaybackRate = rate;
    audio.playbackRate = rate;
    audio.preservesPitch = true;
  }

  function setStatus(mode, text) {
    player.dataset.state = mode;
    statusEl.textContent = text;
    stopBtn.disabled = mode === "idle";
  }

  // Wrap each Tamil word of a couplet in a span once, so it can be highlighted.
  function words(card) {
    const p = card.querySelector(".couplet");
    if (!p.dataset.wrapped) {
      p.querySelectorAll(".line").forEach((line, li) => {
        const parts = line.textContent.split(/(\s+)/).filter(Boolean);
        line.textContent = "";
        parts.forEach((part) => {
          if (/^\s+$/.test(part)) { line.append(part); return; }
          const s = document.createElement("span");
          s.className = "w";
          s.dataset.line = String(li);
          s.textContent = part;
          line.append(s);
        });
      });
      p.dataset.wrapped = "1";
    }
    return [...p.querySelectorAll(".w")];
  }

  // Estimate when each word is spoken: longer words and line/couplet breaks take longer.
  function timeline(spans) {
    let total = 1.2;
    const ends = spans.map((s, i) => {
      const len = Array.from(s.textContent.replace(/[.,;:!?]/g, "")).length;
      let u = Math.max(1.2, Math.min(4.8, 0.9 + len * 0.16));
      if (/[.!?]$/.test(s.textContent)) u += 0.8;
      const next = spans[i + 1];
      if (!next) u += 1.4;
      else if (next.closest(".kural") !== s.closest(".kural")) u += 2.2;
      else if (next.dataset.line !== s.dataset.line) u += 1.1;
      total += u;
      return total;
    });
    return ends.map((e) => e / total);
  }

  function clear() {
    if (timer) { clearInterval(timer); timer = null; }
    if (state) {
      state.words[state.active]?.classList.remove("on");
      state.cards.forEach((c) => c.classList.remove("is-playing"));
      state.button?.classList.remove("is-playing");
    }
    state = null;
    wordEl.textContent = "—";
  }

  function tick() {
    if (!state || !audio.duration || !isFinite(audio.duration)) return;
    const p = Math.min(0.9999, (audio.currentTime / audio.duration) * 0.97);
    let i = state.timeline.findIndex((t) => p <= t);
    if (i < 0) i = state.words.length - 1;
    if (i === state.active) return;
    state.words[state.active]?.classList.remove("on");
    const w = state.words[i];
    w.classList.add("on");
    state.active = i;
    wordEl.textContent = w.textContent;
    const card = w.closest(".kural");
    state.cards.forEach((c) => c.classList.toggle("is-playing", c === card));
    if (state.cards.length > 1 && !reduceMotion) {
      const r = card.getBoundingClientRect();
      if (r.top < 80 || r.bottom > window.innerHeight - 40) card.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  async function play(body, cards, label, button) {
    const my = ++seq;
    audio.pause();
    clear();
    state = { words: cards.flatMap(words), active: -1, cards, button };
    state.timeline = timeline(state.words);
    button?.classList.add("is-playing");
    setStatus("loading", `Preparing ${label}…`);
    try {
      const res = await window.postJSON("/api/speak", body);
      if (my !== seq) return;
      audio.src = res.audio;
      setRate();
      await audio.play();
      setStatus("playing", `Narrating ${label}`);
      timer = setInterval(tick, 80);
    } catch (err) {
      if (my !== seq) return;
      clear();
      setStatus("error", err.message || "Narration failed. Please try again.");
    }
  }

  function stop() {
    seq++;
    audio.pause();
    clear();
    setStatus("idle", "Ready to narrate");
  }

  audio.addEventListener("ended", () => { clear(); setStatus("idle", "Finished. Choose another couplet."); });

  document.addEventListener("click", (e) => {
    const k = e.target.closest("[data-play-kural]");
    if (k) {
      if (k.classList.contains("is-playing")) return stop();
      const card = k.closest(".kural");
      return play({ kural: Number(k.dataset.playKural) }, [card], `couplet ${k.dataset.playKural}`, k);
    }
    const c = e.target.closest("[data-play-chapter]");
    if (c) {
      if (c.classList.contains("is-playing")) return stop();
      return play({ chapter: Number(c.dataset.playChapter) }, [...document.querySelectorAll(".kurals .kural")], "the chapter", c);
    }
  });
  stopBtn.addEventListener("click", stop);

  document.getElementById("commentator")?.addEventListener("change", async (e) => {
    try { await window.postJSON("/api/prefs", { commentator: e.target.value }); } catch { /* reload shows the saved value */ }
    window.location.reload();
  });

  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea, select") || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.key === "ArrowLeft" && data.prev) window.location.href = data.prev;
    if (e.key === "ArrowRight" && data.next) window.location.href = data.next;
  });

  if (data.highlight) {
    const el = document.getElementById(`kural-${data.highlight}`);
    el?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "center" });
  }
})();
