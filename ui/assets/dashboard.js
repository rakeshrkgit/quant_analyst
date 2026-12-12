"use strict";

{
  const by = id => document.getElementById(id);
  const api = "/api/nse-dashboard";
  const page = location.pathname.split("/")[2] || "pulse";
  const titles = {pulse:"Market Pulse", watchlist:"Watchlist", research:"Stock Research", rotation:"Sector Rotation"};
  const panels = {
    pulse:{breadth:"Market breadth", mood:"Market mood", indices:"Major indices", turnover:"Top by turnover",
      gainers:"Top 10 gainers", losers:"Top 10 losers"},
    watchlist:{quotes:"Watchlist quotes and diagnostics"},
    research:{history:"Price and volume", relative:"Relative performance vs NIFTY 50", volume:"Volume analysis",
      range:"52-week range", average:"50-session moving average", actions:"Corporate actions"},
    rotation:{performance:"Sector return rankings", valuation:"Index valuations", compare:"Index comparison",
      rising:"Rising equity indices", falling:"Falling equity indices"}
  };
  const indexNames = ["NIFTY 50","NIFTY BANK","NIFTY IT","NIFTY AUTO","NIFTY PHARMA","NIFTY FMCG","NIFTY METAL"];
  const params = new URLSearchParams(location.search);
  let watch = [];
  try { watch = JSON.parse(localStorage.getItem("nse-watchlist") || "[]"); } catch {}
  if (!Array.isArray(watch)) watch = [];
  let ticker = params.get("symbol") || "", months = "3", left = indexNames[0], right = indexNames[1];
  let revision = 0;
  const formatter = new Intl.NumberFormat("en-IN",{maximumFractionDigits:2});
  const clock = new Intl.DateTimeFormat("en-IN",{dateStyle:"medium",timeStyle:"medium",timeZone:"Asia/Kolkata"});
  function add(parent, tag, text, kind) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (kind) node.className = kind;
    parent.append(node); return node;
  }
  async function read(url) {
    const response = await fetch(url);
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Check inputs and retry.");
    return data;
  }
  function stamp(value) {
    if (value==="Unavailable") return "unavailable";
    return String(value).includes("T") ? clock.format(new Date(value)) + " IST" : value + " session";
  }
  function dataStamp(value) {
    if (value === "Unavailable") return "Data timestamp unavailable";
    return (value.includes("T") ? "Retrieved " : "Data as of ") + stamp(value);
  }
  function action(parent, text, call) {
    const button = add(parent,"button",text); button.type="button"; button.onclick=call; return button;
  }
  function select(parent, label, options, current, update) {
    const wrapper = add(parent,"label",label+" "), input = add(wrapper,"select");
    for (const [value,name] of options) input.add(new Option(name,value));
    input.value=current; input.onchange=()=>{update(input.value);load();};
  }
  function toggleWatch(symbol) {
    if (watch.includes(symbol)) watch = watch.filter(item=>item!==symbol);
    else {
      if (watch.length >= 50) { by("search-results").textContent="Watchlist limit is 50 symbols."; return; }
      watch.push(symbol);
    }
    localStorage.setItem("nse-watchlist",JSON.stringify(watch));
    if (page==="watchlist") {controls();load();}
  }
  function controls() {
    const root = by("page-controls"); root.replaceChildren();
    if (page==="research") {
      add(root,"strong",ticker || "Choose a symbol from search");
      select(root,"History",[["1","1M"],["3","3M"],["6","6M"],["12","1Y"],["36","3Y"]],months,v=>months=v);
    }
    if (page==="watchlist") {
      add(root,"span",watch.length+" / 50 symbols");
      for(const symbol of watch) action(root,"Remove "+symbol,()=>toggleWatch(symbol));
    }
    if (page==="rotation") {
      const choices = indexNames.map(name=>[name,name]);
      select(root,"First index",choices,left,v=>left=v);
      select(root,"Second index",choices,right,v=>right=v);
    }
  }
  function exportCsv(rows, name) {
    const keys=[...new Set(rows.flatMap(Object.keys))];
    const quote=value=>{
      const raw=String(value??"");
      const safe=typeof value==="string" && /^[=+\-@\t\r]/.test(raw) ? "'"+raw : raw;
      return '"'+safe.replaceAll('"','""')+'"';
    };
    const csv=[keys.map(quote).join(","),...rows.map(row=>keys.map(key=>quote(row[key])).join(","))].join("\r\n");
    window.downloadArtifact(csv,"text/csv;charset=utf-8",name+".csv");
  }
  function cellText(item, key) {
    const value=item[key];
    const money=typeof value==="number"&&!item.Index&&!item.index&&
      /^(open|high|low|close|prev_close|52w_high|52w_low|Quote ₹)$/i.test(key);
    const turnover=key==="traded_value"&&typeof value==="number";
    return value==null?"—":turnover?"₹"+formatter.format(value/1e7)+" crore":
      typeof value==="number"?(money?"₹":"")+formatter.format(value):String(value);
  }

  function styleCell(cell, key, value) {
    colorCell(cell,key,value);
    if(key==="52W position %"&&typeof value==="number"){
      const bar=add(cell,"progress");bar.max=100;bar.value=value;bar.setAttribute("aria-label","52-week range position");
    }
  }
  function colorCell(cell, key, value) {
    if (/change|return|^1[WMY]$|^YTD$/i.test(key)&&typeof value==="number") cell.className=value<0?"loss":"gain";
    if (/DMA$/.test(key) && (value==="Above" || value==="Below")) cell.className=value==="Above"?"gain":"loss";
  }

  function drawRows(body, visible, keys) {
    for(const item of visible) {
      const tr=body.insertRow();
      for(const key of keys) {
        const cell=tr.insertCell();
        cell.textContent=cellText(item,key);
        styleCell(cell,key,item[key]);
      }
    }
  }
  function drawHeaders(head, keys, sortable, sortBy) {
    for(const key of keys) {
      const th=add(head,"th");th.scope="col";
      const label=key.replaceAll("_"," ").replace(/^./, letter=>letter.toUpperCase());
      if(sortable) action(th,label,()=>sortBy(key,th));
      else th.textContent=label;
    }
  }
  function drawTable(parent, rows, sortable) {
    const keys=[...new Set(rows.flatMap(Object.keys))];
    let sort="", direction=1, sortedHeader;
    const wrap=add(parent,"div",null,"dash-table-wrap"), table=add(wrap,"table",null,"dash-table");
    wrap.tabIndex=0; wrap.setAttribute("role","region"); wrap.setAttribute("aria-label","NSE data table");
    const head=table.createTHead().insertRow(), body=table.createTBody();
    const filter=sortable ? add(parent,"input") : null;
    if(filter){filter.placeholder="Filter rows";filter.setAttribute("aria-label","Filter watchlist");parent.insertBefore(filter,wrap);}
    function redraw() {
      body.replaceChildren();
      const pattern=filter?.value.toLowerCase() || "";
      const visible=rows.filter(row=>Object.values(row).some(value=>String(value??"").toLowerCase().includes(pattern)));
      if(sort) visible.sort((a,b)=>direction*(typeof a[sort]==="number"&&typeof b[sort]==="number"?
        a[sort]-b[sort]:String(a[sort]??"").localeCompare(String(b[sort]??""))));
      drawRows(body, visible, keys);
    }
    function sortBy(key, header) {
      direction=sort===key?-direction:1;
      sort=key;
      sortedHeader?.removeAttribute("aria-sort");
      header.setAttribute("aria-sort",direction===1?"ascending":"descending");
      sortedHeader=header;
      redraw();
    }
    drawHeaders(head, keys, sortable, sortBy);
    if(filter)filter.oninput=redraw;
    redraw();
  }
  function chartColors() {
    const style=getComputedStyle(document.documentElement);
    const surface=style.getPropertyValue("--surface").trim();
    return {paper_bgcolor:surface,plot_bgcolor:surface,font:{color:style.getPropertyValue("--ink").trim()}};
  }
  function updateChartColors() {
    const {font,...background}=chartColors();
    for(const chart of by("widgets").querySelectorAll(".js-plotly-plot")) {
      void Plotly.relayout(chart,{...background,"font.color":font.color});
    }
  }
  function candleTraces(rows, layout) {
    const x=rows.map(row=>row.date);
    const traces=[{type:"candlestick",x,...Object.fromEntries(["open","high","low","close"].map(k=>[k,rows.map(r=>r[k])])),name:"Price"},
      {type:"bar",x,y:rows.map(r=>r.volume),yaxis:"y2",name:"Volume"}];
    for(const key of ["SMA 20","SMA 50","SMA 200"]) traces.push({x,y:rows.map(row=>row[key]),name:key,visible:"legendonly"});
    Object.assign(layout,{height:440,xaxis:{rangeslider:{visible:false}},yaxis:{domain:[.29,1]},yaxis2:{domain:[0,.22]}});
    return traces;
  }

  function gauge(value) {
    return [{type:"indicator",mode:"gauge+number",value,number:{suffix:"%"},gauge:{axis:{range:[0,100]}}}];
  }
  function renderChart(target,traces,layout) {
    if(traces) Plotly.react(target,traces,layout,{responsive:true,displaylogo:false});
  }
  function chart(parent, data) {
    if (!data.chart || !window.Plotly) return;
    const target=add(parent,"div"), rows=data.rows, first=rows[0];
    const layout={height:265,margin:{l:42,r:18,t:10,b:36},...chartColors()};
    let traces;
    if(data.chart==="breadth") traces=[{type:"bar",x:["Advances","Declines"],y:[first.advances,first.declines],
      marker:{color:["#159677","#d95360"]}}];
    if(data.chart==="mood") traces=gauge(first.up_pct);
    if(data.chart==="range") traces=gauge(first.position_in_range_pct);
    if(data.chart==="lines") traces=[...new Set(rows.map(row=>row.Series))].map(name=>{
      const items=rows.filter(row=>row.Series===name);return {type:"scatter",mode:"lines",name,
        x:items.map(row=>row.date),y:items.map(row=>row.Value)};
    });
    if(data.chart==="candles") traces=candleTraces(rows,layout);
    renderChart(target,traces,layout);
  }
  async function widget(key,title,sequence) {
    const card=add(by("widgets"),"section",null,"surface dashboard-widget");
    if(["quotes","history","compare"].includes(key)) card.classList.add("wide");
    const header=add(card,"header");add(header,"h2",title);
    const body=add(card,"div"), query=new URLSearchParams({
      tickers:(page==="watchlist"?watch.join(","):ticker),months,left,right});
    async function retry() {
      body.replaceChildren(); header.querySelector("button")?.remove();
      add(body,"p","Loading NSE data…","muted").setAttribute("role","status");
      try {
        const data=await read(api+"/"+page+"/"+key+"?"+query);
        if(sequence!==revision)return;
        body.replaceChildren();add(body,"p",dataStamp(data.as_of),"muted");
        if(data.note)add(body,"p",data.note,"muted");
        if(data.failures.length){
          add(body,"p",data.failures.join(" · "),"dashboard-error");action(body,"Retry",retry);
        }
        if(!data.rows.length){add(body,"p","No observations for this selection.");return;}
        action(header,"Export CSV",()=>exportCsv(data.rows,key));
        chart(body,data);drawTable(body,data.rows,page==="watchlist");
      } catch(error) {
        if(sequence!==revision)return;
        body.replaceChildren();add(body,"p",error.message,"dashboard-error");action(body,"Retry",retry);
      }
    }
    await retry();
  }
  function load() {
    by("widgets").replaceChildren();
    const sequence=++revision;
    if(page==="research"&&!ticker){add(by("widgets"),"p","Search for a stock to view NSE history and diagnostics.");return;}
    if(page==="watchlist"&&!watch.length){add(by("widgets"),"p","Find an NSE symbol to add your first watchlist entry.");return;}
    for(const [key,title] of Object.entries(panels[page])) void widget(key,title,sequence);
  }
  async function session(refresh=false) {
    try {
      const data=await read(api+"/session"), badge=by("session-badge");
      badge.textContent=data.scheduled_open?"Scheduled open":"Scheduled closed";
      badge.title="Regular weekday hours. Exchange holidays and special sessions can differ.";
      badge.classList.toggle("open",data.scheduled_open);
      by("session-stamp").textContent="NSE MCP • "+(data.feed_as_of?"Feed as of "+stamp(data.feed_as_of):"Feed timestamp unavailable");
      if(refresh&&page==="pulse"&&data.scheduled_open) load();
    } catch {by("session-badge").textContent="Session status unavailable";}
  }
  by("symbol-form").onsubmit=async event=>{
    event.preventDefault();
    const root=by("search-results");root.textContent="Searching NSE…";
    try{
      const data=await read(api+"/search?q="+encodeURIComponent(by("symbol").value.trim()));
      root.replaceChildren();
      if(!data.rows.length)add(root,"p","No matching symbols.");
      for(const row of data.rows.slice(0,12)){
        const symbol=row.symbol;
        action(root,(page==="watchlist"?"Toggle ":"Research ")+symbol,()=>{
          if(page==="watchlist")toggleWatch(symbol);
          else location.href="/nse-dashboard/research?symbol="+encodeURIComponent(symbol);
        });
      }
    }catch(error){root.textContent=error.message;}
  };
  by("symbol-form").querySelector("button").disabled=false;
  new MutationObserver(updateChartColors).observe(document.documentElement,{attributeFilter:["data-theme"]});
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change",updateChartColors);
  by("page-title").textContent=titles[page];
  document.title=titles[page]+" | NSE Dashboards";
  for(const link of document.querySelectorAll(".dashboard-sidebar nav a"))
    if(link.href.endsWith("/"+page))link.setAttribute("aria-current","page");
  controls();load();void session();setInterval(()=>void session(true),60000);
}
