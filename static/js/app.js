// Shared behaviour: theme toggle, CSRF-aware JSON posts, loading state on long forms, account menu.
(() => {
  const root = document.documentElement;
  const csrf = () => document.querySelector('meta[name="csrf-token"]')?.content || "";

  window.postJSON = async (url, body) => {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify(body),
      credentials: "same-origin",
    });
    let data = {};
    try { data = await res.json(); } catch { /* non-JSON error page */ }
    if (!res.ok) throw new Error(data.error || (res.status === 429 ? "Too many requests. Please wait a minute." : `Request failed (${res.status})`));
    return data;
  };

  const systemDark = () => window.matchMedia("(prefers-color-scheme: dark)").matches;
  const effective = () => {
    const t = root.dataset.theme;
    return t === "system" || !t ? (systemDark() ? "dark" : "light") : t;
  };

  document.getElementById("theme-toggle")?.addEventListener("click", () => {
    const next = effective() === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    window.postJSON("/api/prefs", { theme: next }).catch(() => {});
  });

  document.querySelectorAll("form[data-loading-form]").forEach((form) => {
    form.addEventListener("submit", () => form.classList.add("is-busy"));
  });
  window.addEventListener("pageshow", () => document.querySelectorAll(".is-busy").forEach((f) => f.classList.remove("is-busy")));

  document.addEventListener("click", (e) => {
    document.querySelectorAll("details.menu[open]").forEach((d) => { if (!d.contains(e.target)) d.removeAttribute("open"); });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") document.querySelectorAll("details.menu[open]").forEach((d) => d.removeAttribute("open"));
  });
})();
