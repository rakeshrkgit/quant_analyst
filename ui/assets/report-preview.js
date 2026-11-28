(() => {
  const tabs = document.getElementById("report-tabs");
  const preview = document.getElementById("report-preview");
  const views = {
    Summary:["Executive Summary","Strategy Description","Trading Rules","Data Sources"],
    Performance:["Performance Metrics","Benchmark Comparison","Equity Curve","Drawdown Analysis","Trade Distribution","Rolling Sharpe"],
    Validation:["Walk-Forward Results","Out-of-Sample Results","Monte Carlo Results","Bootstrap Results"],
    Risk:["Risk Analysis","Overfitting Assessment"],
    Report:[]
  };
  let active = "Summary";
  function update() {
    const doc = preview.contentDocument;
    if (!doc?.querySelector("main > section")) return;
    const theme = getComputedStyle(document.documentElement);
    let style = doc.getElementById("app-preview-style");
    if (!style) {
      style = doc.createElement("style"); style.id = "app-preview-style"; doc.head.append(style);
    }
    style.textContent = `body{background:${theme.getPropertyValue("--soft")};color:${theme.getPropertyValue("--ink")}}
      main{max-width:none;padding:8px!important} main>header{display:none}
      main>section{padding:12px!important;margin:0 0 8px!important;background:${theme.getPropertyValue("--surface")};
      color:${theme.getPropertyValue("--ink")};border-color:${theme.getPropertyValue("--line")}}
      main>section h2,main>section a{color:${theme.getPropertyValue("--accent")}}
      p.banner,th{background:${theme.getPropertyValue("--tint")};color:${theme.getPropertyValue("--ink")}}
      td,th{border-color:${theme.getPropertyValue("--line")}} .table-wrap{overflow:auto}`;
    for (const section of doc.querySelectorAll("main > section")) {
      section.hidden = active !== "Report" && !views[active].includes(section.querySelector("h2")?.textContent);
    }
    for (const button of tabs.children) button.setAttribute("aria-pressed", String(button.textContent === active));
    requestAnimationFrame(() => {
      preview.contentWindow.dispatchEvent(new Event("resize"));
      preview.style.height = (doc.querySelector("main").getBoundingClientRect().height + 6) + "px";
    });
  }
  for (const name of Object.keys(views)) {
    const button = document.createElement("button");
    button.type = "button"; button.textContent = name;
    button.onclick = () => { active = name; update(); };
    tabs.append(button);
  }
  preview.addEventListener("load", update);
  new MutationObserver(update).observe(document.documentElement, {attributeFilter:["data-theme"]});
  new ResizeObserver(update).observe(tabs);
  document.addEventListener("research-report", event => {
    active = "Summary"; preview.hidden = false; preview.src = event.detail;
  });
})();
