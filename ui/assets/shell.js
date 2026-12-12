{
  const DOWNLOAD_RELEASE_DELAY_MS = 1000;
  window.downloadArtifact = (contents, type, name) => {
    const url = URL.createObjectURL(new Blob([contents], {type}));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), DOWNLOAD_RELEASE_DELAY_MS);
  };
  const root = document.documentElement;
  const media = matchMedia("(prefers-color-scheme: dark)");
  try {
    const saved = localStorage.getItem("research-theme");
    if (saved === "dark" || saved === "light") root.dataset.theme = saved;
  } catch {}
  const SHELL_MARKUP = `<div class="top-inner">
      <a class="brand" href="/" title="Test daily NSE strategies against benchmarks and held-out data">
        <svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M3 3v18h18M6 15l5-5 4 3 6-7"/></svg>
        <span>AI Quant Research Analyst</span>
      </a>
      <nav class="site-nav" aria-label="Main navigation">
        <a href="/">Research</a><a href="/nse-dashboard">NSE Dashboard</a><a href="/market-context">Market Context Monitor</a><a href="/market-context/nse">NSE Explorer</a>
      </nav>
      <button class="theme-button" type="button" data-testid="theme-toggle">Theme</button>
    </div>`;
  function showDataMode() {
    const dataMode = document.querySelector("[data-data-mode]");
    if (dataMode) {
      fetch("/healthz").then(response => response.json()).then(health => {
        if (health.data_mode === "synthetic") dataMode.textContent = "Synthetic deployment.";
      }).catch(() => {});
    }
  }
  document.addEventListener("DOMContentLoaded", () => {
    showDataMode();
    const container = document.querySelector("[data-app-shell]");
    if (!container) return;
    const path = location.pathname;
    container.className = "topbar";
    container.innerHTML = SHELL_MARKUP;
    for (const link of container.querySelectorAll("nav a")) {
      const target = new URL(link.href).pathname;
      if (target === path || (target === "/nse-dashboard" && path.startsWith(target + "/"))) {
        link.setAttribute("aria-current", "page");
      }
    }
    const button = container.querySelector("button");
    const current = () => root.dataset.theme || (media.matches ? "dark" : "light");
    function update() {
      button.textContent = current() === "dark" ? "☀ Light" : "◐ Dark";
      button.setAttribute("aria-label", current() === "dark" ? "Switch to light theme" : "Switch to dark theme");
    }
    button.onclick = () => {
      root.dataset.theme = current() === "dark" ? "light" : "dark";
      try { localStorage.setItem("research-theme", root.dataset.theme); } catch {}
      update();
    };
    media.addEventListener("change", update);
    update();
  });
}
