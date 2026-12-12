"use strict";

{
  const root = document.querySelector("#risk-controls");
  const choices = {
    percent:"Fixed %", points:"Fixed points", atr:"ATR multiple", price:"Fixed price level",
    swing:"Prior swing low / high", r:"Risk:reward (R)", ema:"EMA", sma:"SMA", step:"Step trailing"
  };
  const defaults = () => ({
    version:1, stop:null, targets:[], breakeven_after_first:false, trail:null, breakeven:null,
    max_hold:null, unprofitable_after:null, starting_capital:1000000,
    sizing:{kind:"equity",value:100,lot_size:1,exposure:1},
    max_positions:1, max_adds:0, reentry:"immediate", cooldown:1,
    daily_loss_pct:null, drawdown_pct:null, loss_streak:null, pause_sessions:1,
    execution:{entry_fill:"next_bar_open",slippage_unit:"percent",slippage:.05,brokerage:0,
      transaction_pct:.10,ambiguity:"stop",entry_volume_pct:null}, sensitivity:false
  });
  const distance = (kind = "percent", value = 1) => ({kind,value,period:14});
  const target = (kind = "percent", value = 2, fraction_pct = 100) => ({...distance(kind,value),fraction_pct});
  let risk = null;
  let error;
  const changed = () => {
    error.textContent = issues();
    root.dispatchEvent(new Event("risk-change",{bubbles:true}));
  };
  function element(parent, tag, text) {
    const child = document.createElement(tag);
    if (text) child.textContent = text;
    parent.append(child);
    return child;
  }
  function label(parent, text, help) {
    const item = element(parent,"label",text+" ");
    const tool = element(item,"span","ⓘ");
    tool.title = help;
    tool.tabIndex = 0;
    tool.setAttribute("aria-label",help);
    tool.setAttribute("aria-hidden","true");
    return item;
  }
  function choose(parent, text, help, options, value, update) {
    const field = element(label(parent,text,help),"select");
    for (const [key,name] of Object.entries(options)) {
      const option = new Option(name,key);
      if (key === "r" || key === "risk") option.disabled = !risk?.stop;
      field.add(option);
    }
    field.value = value;
    field.onchange = () => { update(field.value); render(); changed(); };
  }
  function toggle(parent,text,help,value,update) {
    const field = element(label(parent,text,help),"input");
    field.type = "checkbox";
    field.checked = value;
    field.onchange = () => { update(field.checked); render(); changed(); };
  }
  function number(parent,text,help,object,key,min,max,step="any") {
    const field = element(label(parent,text,help),"input");
    field.type = "number";
    field.min = min; field.max = max; field.step = step;
    field.value = object[key] ?? "";
    field.required = object[key] !== null;
    field.oninput = () => { object[key] = field.value === "" && !field.required ? null : field.valueAsNumber; changed(); };
  }
  function group(title) {
    const block = element(root,"fieldset");
    block.className = "risk-grid";
    element(block,"legend",title);
    return block;
  }
  function editDistance(block, text, spec, options, replace) {
    choose(block,text,"Sets how the level is measured. ATR is the average daily trading range. One R is the initial stop distance.",
      Object.fromEntries(options.map(key=>[key,choices[key]])),spec.kind,kind=>replace({...spec,kind}));
    if (["atr","swing","ema","sma"].includes(spec.kind)) {
      number(block,"Lookback sessions","Trading sessions used to calculate the level.",spec,"period",2,250,1);
    }
    if (!["swing","ema","sma"].includes(spec.kind)) {
      const bounded = ["percent","atr","r"].includes(spec.kind);
      number(block,spec.kind==="step"?"Stop move (points)":"Level or distance",
        "Positive amount in the units selected above.",spec,"value",Number.MIN_VALUE,bounded?100:100000000);
    }
  }
  function stopAndTargets() {
    const stop = group("Stop loss");
    toggle(stop,"Stop loss on","Close a losing position at a pre-set level relative to its entry, or at an absolute price.",
      !!risk.stop,on=>risk.stop=on?distance():null);
    if (risk.stop) editDistance(stop,"Stop type",risk.stop,["percent","points","atr","swing","price"],item=>risk.stop=item);
    const targets = group("Take profit");
    choose(targets,"Profit targets","Close all or part of the original quantity at up to three favourable price levels.",
      {0:"Off",1:"1 target",2:"2 targets",3:"3 targets"},String(risk.targets.length),count=>{
        const total = Number(count);
        const fraction = Math.floor(100/total);
        risk.targets = Array.from({length:total},(_,index)=>target("percent",index+2,
          index===total-1?100-fraction*index:fraction));
        if (!risk.targets.length) risk.breakeven_after_first = false;
      });
    risk.targets.forEach((item,index)=>{
      editDistance(targets,"Target "+(index+1),item,["percent","points","atr","r","price"],next=>risk.targets[index]=next);
      number(targets,"Target "+(index+1)+" position %","Percent of original quantity to exit, rounded down to full lots.",
        item,"fraction_pct",Number.MIN_VALUE,100);
    });
    if (risk.targets.length) toggle(targets,"Move to breakeven after first target",
      "Move the stop to the entry price from the next session after the nearest target fills.",
      risk.breakeven_after_first,on=>risk.breakeven_after_first=on);
    if (!risk.stop) element(targets,"small","R multiples and risk-based sizing require a stop loss.");
  }
  function trailingAndBreakeven() {
    const trailing = group("Trailing stop");
    toggle(trailing,"Trailing stop on","Raise the stop for longs or lower it for shorts as the position moves in your favour.",
      !!risk.trail,on=>risk.trail=on?{...distance("atr",2),activation:null,basis:"extreme",step_trigger:10}:null);
    const trail = risk.trail;
    if (trail) {
      editDistance(trailing,"Trail type",trail,["percent","points","atr","ema","sma","step"],item=>risk.trail=item);
      choose(trailing,"Trail basis","Use closes or the most favourable highs/lows seen after entry.",
        {close:"Close",extreme:"High / low"},trail.basis,basis=>trail.basis=basis);
      if (trail.kind==="step") number(trailing,"Favourable move (points)","Each additional move of this size raises or lowers the stop.",
        trail,"step_trigger",Number.MIN_VALUE,100000000);
      toggle(trailing,"Delay activation","Wait for a minimum profit before trailing.",!!trail.activation,
        on=>trail.activation=on?distance():null);
      if (trail.activation) editDistance(trailing,"Activation units",trail.activation,["percent","atr","r"],item=>trail.activation=item);
    }
    const be = group("Breakeven and time exits");
    toggle(be,"Breakeven on","Move the stop to the entry price after a minimum profit.",!!risk.breakeven,
      on=>risk.breakeven=on?{trigger:distance(),offset_points:0}:null);
    if (risk.breakeven) {
      editDistance(be,"Breakeven trigger",risk.breakeven.trigger,["percent","atr","r"],item=>risk.breakeven.trigger=item);
      number(be,"Breakeven offset (points)","Move beyond entry by this many price points to help cover costs.",
        risk.breakeven,"offset_points",0,100000000);
    }
    number(be,"Maximum holding sessions","Close on the Nth held session. Leave blank for Off.",risk,"max_hold",1,2500,1);
    number(be,"Exit if unprofitable after sessions","Close at session end once this minimum is reached and the trade is not profitable. Leave blank for Off.",
      risk,"unprofitable_after",1,2500,1);
  }
  function positionSizing() {
    const block = group("Position sizing");
    const sizing = risk.sizing;
    choose(block,"Sizing method","Set order size by units, cash, portfolio equity or the initial stop distance.",
      {quantity:"Fixed quantity",capital:"Fixed capital",equity:"% of equity",risk:"Risk % of equity"},sizing.kind,
      kind=>{sizing.kind=kind;sizing.value={quantity:1,capital:100000,equity:100,risk:1}[kind];});
    number(block,"Sizing amount","Amount in the units selected above.",sizing,"value",Number.MIN_VALUE,
      ["equity","risk"].includes(sizing.kind)?100:1000000000);
    number(block,"Starting capital (INR)","Initial simulated portfolio value.",risk,"starting_capital",Number.MIN_VALUE,1000000000000);
    number(block,"Lot size","Whole units per exchange lot. Enter the lot size applicable to your instrument.",sizing,"lot_size",1,100000,1);
    number(block,"Maximum exposure (× equity)","Caps gross exposure when an order is placed. One means no leverage.",sizing,"exposure",Number.MIN_VALUE,10);
  }
  function sizingAndLimits() {
    positionSizing();
    const limits = group("Trade management");
    number(limits,"Max concurrent positions","Number of separately managed entry lots for this scrip.",risk,"max_positions",1,10,1);
    toggle(limits,"Allow pyramiding","Allow a fresh entry signal to add another lot while a position is open.",
      risk.max_adds>0,on=>{
        risk.max_adds=on?1:0;
        if (on) risk.max_positions=Math.max(risk.max_positions,2);
      });
    if (risk.max_adds>0) number(limits,"Maximum adds","Extra entry lots per position campaign.",risk,"max_adds",1,9,1);
    choose(limits,"Re-entry after stop","Control when a stopped strategy can open another position.",
      {immediate:"Allow immediately",cooldown:"Wait N sessions",fresh:"Require a fresh entry signal"},risk.reentry,
      value=>risk.reentry=value);
    if (risk.reentry==="cooldown") number(limits,"Cooldown sessions","Skip this many sessions after the stop.",risk,"cooldown",1,250,1);
    number(limits,"Daily loss limit %","Close remaining positions at the close when this loss is breached. Leave blank for Off.",
      risk,"daily_loss_pct",Number.MIN_VALUE,100);
    number(limits,"Maximum drawdown %","Liquidate at the close and stop further entries for this run. Leave blank for Off.",
      risk,"drawdown_pct",Number.MIN_VALUE,100);
    number(limits,"Consecutive loss limit","Pause after this many losing positions. Leave blank for Off.",risk,"loss_streak",1,100,1);
    number(limits,"Pause sessions","Trading sessions to pause after the loss limit.",risk,"pause_sessions",1,250,1);
  }
  function execution() {
    const block = group("Execution and costs");
    const ex = risk.execution;
    choose(block,"Entry fill","Use the next opening price or model an execution at the signal bar close.",
      {next_bar_open:"Next bar open",same_bar_close:"Same bar close"},ex.entry_fill,value=>ex.entry_fill=value);
    choose(block,"Slippage units","Model the price moving against each order.",
      {percent:"Percent",points:"Points"},ex.slippage_unit,value=>ex.slippage_unit=value);
    number(block,"Slippage","Adverse price movement per fill.",ex,"slippage",0,ex.slippage_unit==="percent"?99.99:100000);
    number(block,"Brokerage per order (INR)","Fixed charge for each simulated entry, partial exit or final exit.",
      ex,"brokerage",0,100000);
    number(block,"Transaction cost %","Combined modeled allowance for STT, exchange charges, GST and stamp duty. Set to match the instrument and side.",
      ex,"transaction_pct",0,10);
    number(block,"Prior-session volume cap %","Limits each entry to a percentage of the previous completed session’s volume. Leave blank for Off.",
      ex,"entry_volume_pct",Number.MIN_VALUE,100);
    choose(block,"If stop and target both touch","Daily OHLC cannot establish which barrier was hit first.",
      {stop:"Stop first",target:"Target first",nearest:"Nearest to open"},ex.ambiguity,value=>ex.ambiguity=value);
    element(block,"small","Overnight gaps through a resting stop or target fill at the open, with slippage.");
    toggle(block,"Test nearby stop values","Evaluate 80% and 120% of the submitted percentage or ATR stop on development data only.",
      risk.sensitivity,on=>risk.sensitivity=on);
  }
  function needsStop() {
    const rDistance = [...risk.targets,risk.trail?.activation,risk.breakeven?.trigger].some(spec=>spec?.kind==="r");
    return !risk.stop && (risk.sizing.kind==="risk" || rDistance);
  }

  function issues() {
    if (!risk) return "";
    const invalid = root.querySelector("input:invalid");
    if (invalid) return invalid.parentElement.firstChild.textContent.trim()+" — "+invalid.validationMessage;
    if (needsStop()) return "R multiples and risk-based sizing require a stop loss.";
    if (risk.targets.reduce((sum,item)=>sum+item.fraction_pct,0)>100) return "Profit target fractions must total at most 100%.";
    if (risk.max_adds>=risk.max_positions) return "Maximum adds must be below maximum concurrent positions.";
    if (risk.sensitivity && !["percent","atr"].includes(risk.stop?.kind)) return "Stop sensitivity requires a percentage or ATR stop.";
    return "";
  }
  function render() {
    root.replaceChildren();
    const presets = element(root,"div");
    presets.className = "preset-row";
    const examples = [
      ["Conservative (1R stop, 2R target)",()=>({...defaults(),stop:distance(),targets:[target("r")],
        sizing:{...defaults().sizing,kind:"risk",value:1}})],
      ["Trend follower",()=>({...defaults(),trail:{...distance("atr",2),basis:"extreme"}})],
      ["Swing",()=>({...defaults(),stop:distance("atr",1.5),targets:[target("r",1,50),target("r",2,50)],
        breakeven_after_first:true})],
      ["None (rules only)",()=>null]
    ];
    for (const [name,build] of examples) {
      const button = element(presets,"button",name);
      button.type="button";button.className="builder-action";
      button.onclick=()=>{risk=build();render();changed();};
    }
    toggle(root,"Risk management on","Enable the settings below. Off uses the original rule-only backtest.",!!risk,
      on=>risk=on?defaults():null);
    error = element(root,"p");
    error.className = "builder-error";
    error.setAttribute("role","status");
    if (!risk) return;
    stopAndTargets();
    trailingAndBreakeven();
    sizingAndLimits();
    execution();
    error.textContent = issues();
  }
  window.researchRisk = {
    value:()=>risk,
    issues,
    load:value=>{
      risk=value?{...defaults(),...structuredClone(value),sizing:{...defaults().sizing,...value.sizing},
        execution:{...defaults().execution,...value.execution}}:null;
      render();
      changed();
    }
  };
  render();
}
