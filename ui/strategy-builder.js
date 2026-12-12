"use strict";

{
  const by = id => document.getElementById(id);
  const form = by("research-form"), root = by("builder"), advanced = by("advanced");
  const button = form.querySelector("button[type=submit]");
  const input = by("idea");
  let schema, draft, timer, revision = 0, compiled = "", openedText = "", preserved = null;
  let visibleSide = "entry", selectedPreset = "";
  let advancedEdited = false;
  const sideLabels = {entry:"Entry",exit:"Exit"};
  const node = (parent, tag, text) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    parent.append(el);
    return el;
  };
  function action(parent, text, click) {
    const icons={"Move up":"M5 10l7-7 7 7M12 3v17","Move down":"M5 14l7 7 7-7M12 4v17",
      "Duplicate":"M8 8h12v12H8zM4 16V4h12","Delete":"M5 7h14M9 7V4h6v3m-8 0 1 13h8l1-13",
      "Add rule":"M12 5v14M5 12h14","Add group":"M3 6h7l2 2h9v11H3zm9 4v6m-3-3h6"};
    const icon=icons[text];
    const el = node(parent, "button", icon ? undefined : text);
    el.type = "button"; el.className = "builder-action"; el.onclick = click;
    if (icon) {
      el.classList.add("icon-action"); el.setAttribute("aria-label",text); el.title=text;
      el.innerHTML=`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="${icon}"/></svg>`;
    }
    return el;
  }
  function select(parent, name, values, selected, change) {
    const label = node(parent,"label",name), el = node(label,"select");
    for (const [id,label] of values) el.add(new Option(label,id));
    el.value = selected;
    el.onchange = () => change(el.value);
    return el;
  }
  const indicator = id => schema.indicators.find(item => item.id === id);
  const blank = () => ({left:{id:schema.indicators[0].id},operator:">",right:null});
  function operandHelp(parent, el, meta) {
    const search = node(parent,"details");
    node(search,"summary","Search indicators");
    const filter = node(node(search,"label","Filter by name"),"input");
    filter.type="search";
    filter.oninput=()=>{
      const query=filter.value.toLowerCase().trim();
      for(const option of el.options) option.hidden=option.value!==el.value &&
        ![option.text,option.parentElement.label,...indicator(option.value).aliases].join(" ").toLowerCase().includes(query);
    };
    const explanation = node(parent,"details");
    node(explanation,"summary","Explain this indicator"); node(explanation,"p",meta.explanation);
    node(explanation,"p",meta.typical_use);
    node(explanation,"small","Warm-up: "+meta.warmup);
  }

  function operandPreview(parent, value) {
    const preview=node(parent,"details");
    node(preview,"summary","Preview recent values");
    const target=node(preview,"div");
    preview.ontoggle=async()=>{
      if(!preview.open)return;
      target.textContent="Loading adjusted history…";
      try{
        const data=await post("/api/strategy-builder/preview",{asset:symbol(),operand:value});
        if(!target.isConnected)return;
        if(!window.Plotly) await new Promise((resolve,reject)=>{
          const script=node(document.head,"script");
          script.src="/market-context/plotly.js";script.onload=resolve;script.onerror=reject;
        });
        const css=getComputedStyle(document.documentElement), background=css.getPropertyValue("--surface");
        target.replaceChildren();
        window.Plotly.react(target,[{x:data.dates,y:data.values,type:"scatter",mode:"lines",name:data.label,
          line:{color:css.getPropertyValue("--accent")}}],{height:160,margin:{l:35,r:4,t:8,b:29},
          paper_bgcolor:background,plot_bgcolor:background,font:{color:css.getPropertyValue("--ink")}},
          {displayModeBar:false,responsive:true});
      }catch(error){target.textContent=error.message||"Indicator preview unavailable.";}
    };
  }

  function operandModifiers(parent, value) {
    const modifiers=node(parent,"details");
    modifiers.open=Boolean(value.transform);
    node(modifiers,"summary","Lag, trend or trailing level");
    select(modifiers,"Transform",[["","Current value"],...Object.entries(schema.transforms)],value.transform ?? "",
      transform=>{value.transform=transform||null;render();});
    if(value.transform){
      const bars=node(node(modifiers,"label","Bars"),"input");
      bars.type="number";bars.min=1;bars.max=250;bars.value=value.bars||1;
      bars.onchange=()=>{value.bars=bars.valueAsNumber;schedule();};
    }
  }

  const SUGGESTED_PERIODS = [5,9,10,14,20,25,30,50,100,200,252];
  function operandPeriods(parent, value, meta) {
    for (const spec of meta.parameters) {
      const period = node(node(parent,"label",spec.label),"select");
      const choices = [...new Set([spec.default,...SUGGESTED_PERIODS,
        ...Array.from({length:Math.floor((spec.max-spec.min)/spec.step)+1},(_,i)=>spec.min+i*spec.step)])]
        .filter(n=>n>=spec.min && n<=spec.max).sort((a,b)=>a-b);
      choices.forEach(n=>period.add(new Option(n,n)));
      period.value = value[spec.name] ?? spec.default;
      period.onchange = () => { value[spec.name] = Number(period.value); schedule(); };
    }
  }
  function operand(parent, name, value, change) {
    const meta = indicator(value.id);
    const label = node(parent, "label", name), el = node(label, "select");
    const groups = new Map();
    for (const item of schema.indicators) {
      if (!groups.has(item.category)) {
        const group = node(el,"optgroup"); group.label = item.category; groups.set(item.category,group);
      }
      groups.get(item.category).append(new Option(item.name,item.id));
    }
    el.value = value.id; el.title = meta.explanation;
    el.onchange = () => {
      const position=[...root.querySelectorAll("select")].indexOf(el);
      change({id:el.value});
      root.querySelectorAll("select")[position]?.focus();
    };
    operandHelp(parent, el, meta);
    operandPeriods(parent, value, meta);
    const lines = Object.keys(meta.lines);
    if (lines.length > 1) select(parent,"Output",lines.map(line=>[line,line]),value.line ?? lines[0],
      line=>{value.line=line; render();});
    operandModifiers(parent, value);
    operandPreview(parent, value);
  }
  function controls(parent, items, index) {
    function move(delta) {
      [items[index],items[index+delta]]=[items[index+delta],items[index]]; render();
    }
    action(parent,"Move up",()=>move(-1)).disabled = index===0;
    action(parent,"Move down",()=>move(1)).disabled = index===items.length-1;
    action(parent,"Duplicate",()=>{items.splice(index+1,0,structuredClone(items[index]));render();}).disabled =
      items.length>=schema.max_rules;
    action(parent,"Delete",()=>{items.splice(index,1);render();});
  }
  function comparisonControl(mid, value, flag) {
    select(mid,"Comparison",Object.entries(schema.operators).filter(([key])=>!flag || key==="==" || key===value.operator)
      .map(([key,label])=>[key,key.startsWith("crosses")||key==="within"?label:label+" ("+key+")"]),
      value.operator,operator=>{value.operator=operator;render();});
    if(value.operator==="within"){
      const tolerance=node(node(mid,"label","Distance %"),"input");
      tolerance.type="number";tolerance.min=.001;tolerance.max=100;tolerance.step="any";
      tolerance.value=value.distance_pct||1;
      tolerance.oninput=()=>{value.distance_pct=tolerance.valueAsNumber;schedule();};
    }
  }

  function rightNumber(rhs, value, flag, output) {
    const meta=flag?{unit:"flag",typical_range:"0 = false, 1 = true",common_values:[0,1]}:output;
    const number=node(node(rhs,"label","Number · "+meta.unit),"input");
    number.type="number"; number.step="any"; number.value=value.right ?? "";
    number.oninput=()=>{value.right=number.value===""?null:number.valueAsNumber;schedule();};
    node(rhs,"small","Typical range: "+meta.typical_range);
    const chips=node(rhs,"div");
    for(const n of meta.common_values) action(chips,String(n),()=>{number.value=n;value.right=n;schedule();});
  }

  function rightControl(rhs, value, flag, output) {
    const type = value.right && typeof value.right==="object" ? (value.rightMode || "indicator"):"number";
    select(rhs,"Right side",[["number","A number"],["indicator","Another indicator"],["price","A price field"],
      ["prior","Same indicator N bars ago"]],type,next=>{
      value.rightMode=next;
      if(next==="number") value.right=null;
      else if(next==="prior") value.right={...value.left,transform:"lag",bars:1};
      else if(next==="price") value.right={id:"close"};
      else value.right={id:schema.indicators[0].id};render();});
    if(type==="indicator") operand(rhs,"Right indicator",value.right,item=>{value.right=item;render();});
    else if(type==="price") select(rhs,"Price field",schema.price_fields.map(id=>[id,indicator(id).name]),
      value.right.id,id=>{value.right={id};schedule();});
    else if(type==="prior"){
      const bars=node(node(rhs,"label","Bars ago"),"input");
      bars.type="number";bars.min=1;bars.max=250;bars.value=value.right.bars||1;
      bars.oninput=()=>{value.right.bars=bars.valueAsNumber;schedule();};
    }
    else {
      rightNumber(rhs, value, flag, output);
    }
  }

  function rule(parent, value, path) {
    const layout = node(parent,"div"); layout.className="rule-grid";
    const lhs=node(layout,"div"), mid=node(layout,"div"), rhs=node(layout,"div");
    operand(lhs,"Left indicator",value.left,item=>{value.left=item;render();});
    const metadata=indicator(value.left.id);
    const output=metadata.outputs[value.left.line||Object.keys(metadata.lines)[0]];
    const flag=["rising","falling"].includes(value.left.transform)||output.kind==="boolean";
    comparisonControl(mid, value, flag);
    rightControl(rhs, value, flag, output);
    const error=node(parent,"small"); error.dataset.rule=path; error.className="builder-error";
  }
  function group(parent, value, path, nested=false) {
    select(parent,"Match",[["and","All rules (AND)"],["or","Any rule (OR)"]],value.logic,
      logic=>{value.logic=logic;schedule();});
    value.items.forEach((item,index)=>{
      const position=path+"."+String(index+1);
      const card=node(parent,"fieldset"); card.className="rule-card";
      node(card,"legend",(item.items?"Group ":"Rule ")+String(index+1));
      if(item.items) group(card,item,position,true);
      else rule(card,item,position);
      const bar=node(card,"div");
      controls(bar,value.items,index);
    });
    action(parent,"Add rule",()=>{value.items.push(blank());render();}).disabled=value.items.length>=schema.max_rules;
    if(!nested) action(parent,"Add group",()=>{value.items.push({logic:"and",items:[blank()]});render();})
      .disabled=value.items.length>=schema.max_rules;
  }
  const PRIMARY_PRESET_COUNT = 4;
  function renderPresets() {
    const presets=node(root,"div"); node(presets,"h3","Start from an example");
    const choices=node(presets,"div"); choices.className="preset-row";
    const more=node(presets,"details"); more.open=schema.presets.slice(PRIMARY_PRESET_COUNT).some(p=>p.name===selectedPreset);
    node(more,"summary","More examples");
    const extra=node(more,"div"); extra.className="preset-row";
    for(const [index,preset] of schema.presets.entries()) {
      const item=node(index<PRIMARY_PRESET_COUNT?choices:extra,"div"); item.className="preset-item";
      const btn=action(item,preset.name,()=>{draft=structuredClone(preset.draft);
        window.researchRisk.load(draft.risk);selectedPreset=preset.name;visibleSide="entry";render();});
      btn.setAttribute("aria-pressed",String(selectedPreset===preset.name));
      btn.title=preset.description;
      const details=node(item,"details"); details.className="preset-description";
      const info=node(details,"summary","ⓘ");info.setAttribute("aria-label","About "+preset.name);
      node(details,"p",preset.description);
    }
  }
  function renderDirection(ruleNavigation) {
    const direction=node(ruleNavigation,"div"); direction.className="direction-row";
    direction.setAttribute("role","group"); direction.setAttribute("aria-label","Direction");
    node(direction,"strong","Direction");
    for(const [value,text] of [["buy","Long"],["short","Short"]]) {
      const label=node(direction,"label"), radio=node(label,"input");
      radio.type="radio"; radio.name="builder-direction"; radio.value=value; radio.checked=draft.direction===value;
      radio.onchange=()=>{draft.direction=value;schedule();}; node(label,"span",text);
    }
  }
  function render() {
    root.replaceChildren();
    renderPresets();
    const ruleNavigation=node(root,"div"); ruleNavigation.className="rule-navigation";
    renderDirection(ruleNavigation);
    const tabs=node(ruleNavigation,"div"); tabs.className="rule-tabs";
    const panels={}, switches={};
    function show(side) {
      visibleSide=side;
      for(const id of ["entry","exit"]) {
        panels[id].hidden=id!==side;
        switches[id].setAttribute("aria-pressed",String(id===side));
      }
    }
    for(const side of ["entry","exit"]) {
      switches[side]=action(tabs,sideLabels[side],()=>show(side));
      switches[side].dataset.ruleTab=side;
      const section=node(root,"fieldset"); section.className="builder-section";
      panels[side]=section;
      node(section,"legend",side==="entry"?"Entry rules":"Exit rules");
      group(section,draft[side],side);
      const error=node(section,"p"); error.dataset.rule=side; error.className="builder-error";
    }
    show(visibleSide);
    schedule();
  }
  function symbol() {
    const typed=by("asset").value.trim();
    if (/[^ -~]/.test(typed)) return typed;
    const raw=typed.toUpperCase();
    if (["NIFTY","NIFTY 50","^NSEI"].includes(raw)) return "NIFTY";
    return raw && !raw.endsWith(".NS") ? raw+".NS" : raw;
  }
  function availability() {
    button.disabled=form.getAttribute("aria-busy")==="true" || !!window.researchRisk.issues() ||
      (advanced.open?!input.value.trim():!compiled);
  }
  function schedule() {
    const version=++revision;
    clearTimeout(timer);
    compiled=""; delete form.dataset.compiled; availability();
    if(window.researchRisk.issues()) {
      by("builder-summary").textContent=window.researchRisk.issues();
      return;
    }
    if(!advanced.open) by("builder-summary").textContent="Checking rules…";
    timer=setTimeout(()=>check(version),200);
  }
  async function post(url, payload) {
    const res=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const result=await res.json();
    if(!res.ok) throw new Error(typeof result.detail==="string"?result.detail:
      result.detail?.[0]?.msg || "Check the selected scrip and rules.");
    return result;
  }
  function reportRuleErrors(result) {
    for(const [side,label] of Object.entries(sideLabels)) {
      root.querySelector('[data-rule-tab="'+side+'"]').textContent =
        result.errors[side] ? label+" (check rules)" : label;
    }
    for(const [side,message] of Object.entries(result.errors)) {
      const match=message.match(/^Rule (\d+(?:\.\d+)?):/);
      const field=root.querySelector('[data-rule="'+side+(match?"."+match[1]:"")+'"]');
      if(field) field.textContent=message;
    }
    by("builder-summary").textContent=result.summary || "Review rules before running. "+
      Object.entries(result.errors).map(([side,message])=>sideLabels[side] ? sideLabels[side]+": "+message : message).join(" ");
  }

  function canDisplay(version) {
    return !advanced.open && version===revision;
  }

  async function check(version) {
    if(!canDisplay(version)) return;
    root.querySelectorAll("[data-rule]").forEach(el=>{el.textContent="";});
    try {
      const result=await post("/api/strategy-builder/compile",{...draft,asset:symbol(),risk:window.researchRisk.value()});
      if(!canDisplay(version)) return;
      compiled=result.text || "";
      if(compiled) {form.dataset.compiled=compiled;input.value=compiled;}
      by("compiled-text").textContent=compiled;
      reportRuleErrors(result);
      by("builder-warning").textContent=[
        preserved!==null ? "Could not load that text into the builder. Your draft is saved in Advanced." : "",
        ...result.warnings
      ].filter(Boolean).join(" ");
    } catch(error) {
      if(version===revision) by("builder-summary").textContent=error.message;
    }
    availability();
  }
  async function importAdvancedDraft() {
    const text=input.value;
    try {
      const parsed=await post("/api/strategy-builder/import",{idea:text,risk:window.researchRisk.value()});
      if(advanced.open) return;
      draft=parsed; by("asset").value=draft.asset; preserved=null;advancedEdited=false;render();
    } catch(error) {
      preserved=text;advancedEdited=false;schedule();
      by("builder-warning").textContent="Could not load that text into the builder. Your draft is saved in Advanced.";
    }
  }

  advanced.addEventListener("toggle",async()=>{
    if(!schema) { availability();return; }
    root.hidden=advanced.open;
    by("preview").hidden=advanced.open;
    if(advanced.open) {
      if(!advancedEdited) input.value=preserved ?? (compiled || input.value);
      openedText=input.value;
      by("builder-summary").textContent="";
      availability(); return;
    }
    if(advancedEdited || input.value!==openedText || preserved!==null) {
      await importAdvancedDraft();
    } else schedule();
  });
  by("asset").addEventListener("input",()=>{if(schema)schedule();});
  form.addEventListener("risk-change",()=>{if(schema)schedule();});
  const storageKey="research-strategy";
  by("save-strategy").onclick=()=>{
    try {
      if(!draft || window.researchRisk.issues()) throw new Error("Complete the risk settings before saving.");
      localStorage.setItem(storageKey,JSON.stringify({...draft,asset:symbol(),risk:window.researchRisk.value(),
        advancedText:advanced.open?input.value:null,seed:form.seed.value,regime:form.avoid_adverse_regime.checked}));
      by("strategy-storage-status").textContent="Strategy saved in this browser.";
    } catch(error) {by("strategy-storage-status").textContent=error.message;}
  };
  by("load-strategy").onclick=()=>{
    try {
      const saved=JSON.parse(localStorage.getItem(storageKey));
      if(!schema || !saved?.entry || !saved.exit) throw new Error("No saved strategy found.");
      draft=saved; advancedEdited=false; preserved=null; selectedPreset=""; visibleSide="entry";
      by("asset").value=draft.asset;
      form.seed.value=saved.seed ?? form.seed.defaultValue;
      form.avoid_adverse_regime.checked=saved.regime ?? form.avoid_adverse_regime.defaultChecked;
      window.researchRisk.load(draft.risk);
      advanced.open=Boolean(saved.advancedText);
      if(advanced.open) {input.value=saved.advancedText;advancedEdited=true;}
      render();
      by("strategy-storage-status").textContent="Saved strategy loaded.";
    } catch(error) {by("strategy-storage-status").textContent=error.message;}
  };
  by("back-to-builder").addEventListener("click",event=>{
    event.preventDefault();
    advanced.open=false;
    root.hidden=false;
    root.querySelector("button")?.focus();
  });
  input.addEventListener("input",()=>{advancedEdited=true;availability();});
  fetch("/api/strategy-builder/schema").then(response=>{
    if(!response.ok)throw new Error("The Strategy Builder schema is unavailable.");return response.json();
  }).then(data=>{
    schema=data;
    for(const scrip of schema.scrips) by("scrips").append(new Option(scrip,scrip));
    draft={direction:"buy",entry:{logic:"and",items:[blank()]},exit:{logic:"and",items:[blank()]}};
    render();
  }).catch(error=>{by("builder-summary").textContent=error.message+" Use Advanced to enter a strategy.";});
}
