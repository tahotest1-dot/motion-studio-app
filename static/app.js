"use strict";
const $ = id => document.getElementById(id);
let D = null, STATUS = null, cur = null, sceneIdx = 0, selStyle = "auto";
let undoStack = [], redoStack = [], playTimer = null;
let editorDirty = false, pollTimer = null, pollUntil = 0, firstLoad = true;
let editingTriggerId = null;
const ICON_GLYPH = {bolt:"⚡",gift:"🎁",shield:"🛡",cart:"🛒",phone:"📱",star:"★",check:"✔",bell:"🔔",heart:"❤",play:"▶"};

function toast(msg){ const t=$("toast"); t.textContent=msg; t.classList.add("show");
  clearTimeout(toast._t); toast._t=setTimeout(()=>t.classList.remove("show"),3400); }
async function api(path, method="GET", body){
  const r = await fetch(path,{method,headers:{"Content-Type":"application/json"},
    body: body!==undefined?JSON.stringify(body):undefined});
  const d = await r.json().catch(()=>({}));
  if(!r.ok) throw new Error(d.error||("সমস্যা হয়েছে ("+r.status+")"));
  return d;
}
/* DELETE সত্যি মুছেছে কিনা যাচাই — deleted:0 হলে সফল বলা যাবে না */
async function apiDelete(path){
  const out = await api(path,"DELETE");
  if(out && typeof out.deleted==="number" && out.deleted<1)
    throw new Error("মোছা হয়নি — জিনিসটা server-এ পাওয়া যায়নি");
  return out;
}
function fillSelect(el, items, val){ el.innerHTML = items.map(x=>
  `<option ${x===val?"selected":""}>${esc(x)}</option>`).join(""); }
function esc(s){ return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
async function copyText(text, label){
  try{ await navigator.clipboard.writeText(text); toast("📋 "+label+" copy হয়েছে"); }
  catch(e){ toast("Copy হয়নি — লেখাটা ধরে নিজে copy করো"); }
}

/* ---------- PWA: মূল "/" scope-এ service worker (server /sw.js দিলে) ---------- */
async function registerSW(){
  if(!("serviceWorker" in navigator)) return;
  let reg = null;
  try{ reg = await navigator.serviceWorker.register("/sw.js",{scope:"/"}); }
  catch(e){
    /* /sw.js কোনো কারণে না এলে /static/ scope-এ অন্তত cache চলুক,
       কিন্তু এটা app page control করে না (server worker-কে জানানো হয়েছে) */
    try{ reg = await navigator.serviceWorker.register("/static/sw.js"); }catch(e2){}
  }
  if(!reg) return;
  const showUpdate = worker => {
    const b=$("updateBanner"); if(!b) return; b.hidden=false;
    $("updateReloadBtn").onclick=()=>{ worker.postMessage({type:"SKIP_WAITING"});
      setTimeout(()=>location.reload(),350); };
  };
  if(reg.waiting && navigator.serviceWorker.controller) showUpdate(reg.waiting);
  reg.addEventListener("updatefound",()=>{
    const w=reg.installing; if(!w) return;
    w.addEventListener("statechange",()=>{
      if(w.state==="installed" && navigator.serviceWorker.controller) showUpdate(w);
    });
  });
  reg.update().catch(()=>{});
}
/* server ঘুমিয়ে থাকলে জাগাও (endpoint না থাকলে চুপচাপ বাদ) */
function wakeServer(){ fetch("/api/wake",{method:"GET"}).catch(()=>{}); }

/* ---------- drag-drop + touch up/down ---------- */
function makeDraggable(container, itemSel, onOrder){
  let dragEl=null;
  container.querySelectorAll(itemSel).forEach(el=>{
    el.draggable=true;
    el.addEventListener("dragstart",()=>{dragEl=el;el.classList.add("dragging")});
    el.addEventListener("dragend",()=>{el.classList.remove("dragging");
      onOrder([...container.querySelectorAll(itemSel)].map(x=>x.dataset.key));});
    el.addEventListener("dragover",e=>{e.preventDefault();
      if(dragEl&&dragEl!==el){const r=el.getBoundingClientRect();
        container.insertBefore(dragEl,(e.clientY-r.top)>r.height/2?el.nextSibling:el);}});
  });
}
async function saveSettings(patch){
  try{ const out=await api("/api/settings","POST",patch); return out; }
  catch(e){ toast("⚠ Save হয়নি: "+e.message); return null; }
}

/* ---------- সতর্কতা: storage / drive / alert / unauthenticated ---------- */
function collectWarnings(){
  const warns=[];
  const st=(D&&D.storage)||(STATUS&&STATUS.storage)||null;
  if(st){
    if(st.warning) warns.push("⚠ Storage: "+st.warning);
    else if(st.backend==="sqlite" && st.note) warns.push("⚠ Storage: "+st.note);
    if(st.ephemeral) warns.push("⚠ Storage স্থায়ী নয় — redeploy-এ data মুছতে পারে।");
  }
  const drive=(D&&(D.drive_sync||D.drive))||(STATUS&&(STATUS.drive_sync||STATUS.drive))||null;
  if(drive){
    const counts=drive.counts||{};
    const waiting=(counts.waiting_credential||0)+(counts.waiting||0);
    if(waiting) warns.push(`⚠ Drive sync: ${waiting}টা video অপেক্ষা করছে (Drive যুক্ত/credential বাকি)।`);
    if(drive.configured===false && (counts.pending||waiting))
      warns.push("⚠ Drive যুক্ত নয় — তৈরি video Drive-এ যাচ্ছে না।"+(drive.note?" "+drive.note:""));
    (drive.alerts||[]).forEach(a=>warns.push("⚠ Drive alert: "+(a.topic||"")+" — "+(a.reason||"")));
  }
  const qs=(D&&D.queue_summary)||(STATUS&&STATUS.queue_summary)||null;
  if(qs) (qs.alerts||[]).forEach(a=>warns.push("⚠ Alert: "+(a.topic||a.kind||"")+" — "+(a.reason||"")));
  [D,STATUS].forEach(src=>{
    if(!src) return;
    if(src.authenticated===false||src.unauthenticated)
      warns.push("⚠ Login করা নেই — কিছু কাজ আটকাতে পারে।");
    (src.warnings||[]).forEach(w=>warns.push("⚠ "+w));
    if(src.storage_warning) warns.push("⚠ Storage: "+src.storage_warning);
  });
  return [...new Set(warns)];
}
function renderWarnings(){
  const warns=collectWarnings();
  const b=$("alertBanner");
  if(b){ b.hidden=!warns.length;
    b.innerHTML=warns.map(w=>`<div>${esc(w)}</div>`).join(""); }
  const ss=$("storageState");
  if(ss){ const st=(D&&D.storage)||(STATUS&&STATUS.storage);
    ss.textContent=st?("Storage: "+(st.backend||"")+(st.note?" — "+st.note:"")):""; }
}

/* ---------- load / refresh (editor reset না করে) ---------- */
async function load(){
  D = await api("/api/bootstrap");
  try{ STATUS = await api("/api/status"); }catch(e){ /* status না এলেও app চলবে */ }
  $("appName").textContent = D.app;
  const ready = D.providers.filter(p=>p.key_set).map(p=>p.name);
  $("aiBadge").textContent = ready.length ? "🟢 "+ready.length+" AI" : "🟡 template";
  fillSelect($("vtype"),D.video_types,$("vtype").value||undefined);
  fillSelect($("trVtype"),D.video_types,$("trVtype").value||undefined);
  fillSelect($("size"),D.sizes,$("size").value||"9:16");
  fillSelect($("emotion"),D.emotions,$("emotion").value||undefined);
  fillSelect($("trEmotion"),D.emotions,$("trEmotion").value||undefined);
  buildDurationOptions();
  if($("fixedVoice")){
    $("fixedVoice").value=(D.settings&&D.settings.fixed_voice)||"gemini";
    $("fixedVoice").onchange=async e=>{
      const prev=(D.settings&&D.settings.fixed_voice)||"gemini";
      const out=await saveSettings({fixed_voice:e.target.value});
      if(out){ if(D.settings)D.settings.fixed_voice=e.target.value;
        toast("নির্দিষ্ট voice বসেছে: "+e.target.value); }
      else e.target.value=prev;
    };
  }
  renderStyles(); renderProjects(); renderTriggers(); renderQueue();
  renderProviders(); renderVoice(); renderPublish(); renderInstructions();
  renderRules(); renderWarnings(); updateDurationEstimate();
  if(cur){
    const fresh=(D.projects||[]).find(p=>p.id===cur.id);
    if(fresh && !editorDirty){
      /* server-এর নতুন render/audio/quality/packaging নাও, edit অবস্থা রেখে */
      ["render","audio","quality","packaging","stage"].forEach(k=>{
        if(fresh[k]!==undefined) cur[k]=fresh[k]; });
      renderEditor();
    } else if(fresh){ updateRenderUI(fresh); }
  } else if(firstLoad && D.projects.length){
    openProject(D.projects[0], false);
  }
  firstLoad=false;
  maybeStartPolling();
}
function showTab(name){
  document.querySelectorAll(".tabpage").forEach(pg=>pg.hidden = pg.dataset.page!==name);
  document.querySelectorAll("#tabs button").forEach(b=>b.classList.toggle("sel", b.dataset.tab===name));
  window.scrollTo({top:0, behavior:"smooth"});
}
document.querySelectorAll("#tabs button").forEach(b=>b.onclick=()=>showTab(b.dataset.tab));

/* ---------- polling: কাজ চললে নিজে update, শেষ হলে থামে ---------- */
function activeJobs(){
  const q=(D&&D.queue)||[], pub=(D&&D.publish_queue)||[];
  const activeState=s=>["queued","running","retry_wait","pending"].includes(s);
  return q.some(x=>activeState(x.state)||
      (x.kind==="render"&&/চলছে|queue-তে/.test(x.status||""))||
      (x.kind==="drive-sync"&&!["done","dlq","failed"].includes(x.state)))
    || pub.some(x=>x.state==="retry_wait");
}
function maybeStartPolling(extraMs){
  if(extraMs) pollUntil=Math.max(pollUntil,Date.now()+extraMs);
  if(pollTimer) return;
  if(!activeJobs() && Date.now()>=pollUntil) return;
  pollTimer=setInterval(async()=>{
    if(document.hidden) return;
    try{ await load(); }catch(e){ /* পরের poll-এ আবার */ }
    if(!activeJobs() && Date.now()>=pollUntil){
      clearInterval(pollTimer); pollTimer=null;
    }
  },4000);
}
document.addEventListener("visibilitychange",()=>{
  if(!document.hidden){ wakeServer(); maybeStartPolling(8000); }
});

/* ---------- duration / estimate (সৎ হিসাব) ---------- */
function durationLabel(sec){
  if(sec<60) return sec+" সেকেন্ড";
  const m=sec/60; return (Number.isInteger(m)?m:m.toFixed(1))+" মিনিট";
}
function buildDurationOptions(){
  const opts=(D&&D.duration_options&&D.duration_options.length)
    ? D.duration_options : [15,30,45,60,240,300,600,1200];
  const sel=$("seconds"), prev=sel.value||"30";
  sel.innerHTML=opts.map(s=>`<option value="${s}">${durationLabel(s)}</option>`).join("");
  sel.value=opts.map(String).includes(prev)?prev:String(opts.includes(30)?30:opts[0]);
}
function updateDurationEstimate(){
  const sec=+$("seconds").value||30, el=$("durationEstimate"); if(!el) return;
  const lo=Math.max(1,Math.round(sec*4/60)), hi=Math.max(lo,Math.round(sec*10/60));
  el.textContent = sec<=60
    ? `আনুমানিক render সময়: ${lo}–${hi} মিনিট (free CPU, আনুমানিক হিসাব)।`
    : `⚠ লম্বা ভিডিও (${durationLabel(sec)}): free CPU-তে আনুমানিক ${lo}–${hi} মিনিট render লাগতে পারে, `+
      `${Math.ceil(sec/300)}টা ৫-মিনিটের chunk-এ ভাগ করে render করাই নিরাপদ। Voice-ও chunk ধরে হবে। `+
      `Script/scene আগে তৈরি হবে, MP4 queue-তে ধীরে হবে — তাড়া থাকলে ছোট দৈর্ঘ্য বাছো।`;
}
$("seconds").onchange=updateDurationEstimate;

/* ---------- publish queue + DLQ retry ---------- */
function retryButton(queueName,item){
  const b=document.createElement("button"); b.textContent="↻ আবার চেষ্টা (retry)";
  b.onclick=async()=>{
    b.disabled=true;
    try{ const out=await api(`/api/${queueName}/${item.id}/retry`,"POST",{});
      toast("আবার queue-তে দেওয়া হয়েছে"+(out.item&&out.item.status?": "+out.item.status:""));
      await load(); maybeStartPolling(20000);
    }catch(e){ toast("⚠ Retry হয়নি: "+e.message); b.disabled=false; }
  };
  return b;
}
function isDlq(x){ return x.state==="dlq"||x.status==="dlq"||x.alert; }
function renderPublish(){
  const el=$("publishList"); if(!el) return;
  const q=D.publish_queue||[];
  const conn=D.publish_connected||{};
  el.innerHTML = q.length ? "" : '<p class="muted">Queue খালি।</p>';
  if(q.length && !(conn.youtube&&conn.facebook)){
    const p=document.createElement("p"); p.className="muted";
    p.textContent="⚠ YouTube/Facebook এখনো যুক্ত নয় — সময় হলে ready হয়ে অপেক্ষা করবে, publish হবে না।";
    el.appendChild(p);
  }
  q.forEach(x=>{
    const d=document.createElement("div");
    d.className="queue-item"+(isDlq(x)?" alert-item":"");
    d.innerHTML=`<span><b>${esc(x.publish_at)}</b> ${esc(x.topic)}<br>
      <span class="${isDlq(x)?"alert-text":"muted"}">${isDlq(x)?"⚠ ":""}${esc(x.status)}`+
      `${x.state?" · "+esc(x.state):""}${x.attempts?" · চেষ্টা "+x.attempts:""}`+
      `${x.note?" · "+esc(x.note):""}${x.alert_reason?" · "+esc(x.alert_reason):""}`+
      `${x.last_error&&x.last_error!==x.alert_reason?" · "+esc(x.last_error):""}</span></span>`;
    if(isDlq(x)||x.state==="retry_wait") d.appendChild(retryButton("publish_queue",x));
    const del=document.createElement("button"); del.className="danger"; del.textContent="বাদ";
    del.onclick=async()=>{ try{ await apiDelete(`/api/publish_queue/${x.id}`);
      toast("বাদ দেওয়া হয়েছে"); load(); }catch(e){ toast("⚠ "+e.message); } };
    d.appendChild(del); el.appendChild(d);
  });
}
$("approveBatchBtn").onclick=async()=>{
  const btn=$("approveBatchBtn"); btn.disabled=true;
  try{
    const times=[$("pubTime1").value,$("pubTime2").value].filter(Boolean);
    const out=await api("/api/publish/approve-batch","POST",{times,platform:"both"});
    toast(out.approved&&out.approved.length
      ? `✅ ${out.approved.length}টা approve হয়ে queue-তে`
      : "নতুন কিছু approve হয়নি — সব আগেই queue-তে আছে");
    if(out.note) speak(out.note, false);
    await load(); maybeStartPolling(20000);
  }catch(e){ toast("⚠ Approve হয়নি: "+e.message); }
  finally{ btn.disabled=false; }
};

/* ---------- styles: click / favorite / custom ---------- */
function allStyles(){ return [...(D.styles||[]),...(D.custom_styles||[])]; }
function renderStyles(){
  const g=$("styleGrid"); g.innerHTML="";
  const favs=new Set(D.favorites||[]);
  const styles=[...allStyles()].sort((a,b)=>(favs.has(b.id)?1:0)-(favs.has(a.id)?1:0));
  styles.forEach(s=>{
    const d=document.createElement("div");
    d.className="style-card"+(s.id===selStyle||(cur&&cur.style===s.id)?" sel":"");
    d.dataset.key=s.id; d.title="Click করলে খোলা project-এ এই style বসবে";
    d.style.background=`linear-gradient(150deg,${s.bg},${s.bg2||s.bg})`; d.style.color=s.text;
    d.innerHTML=`<b>${esc(s.name)}</b><span>${esc(s.category||"")} · ${esc(s.anim||"")}</span><br>`+
      `<i class="dot" style="background:${s.accent}"></i> <small>${esc(s.preview_text||"")}</small> `;
    const fav=document.createElement("button"); fav.className="fav";
    fav.textContent=favs.has(s.id)?"★":"☆"; fav.title="Favorite";
    fav.onclick=async ev=>{ ev.stopPropagation(); fav.disabled=true;
      try{ const out=await api("/api/styles/favorite","POST",{style_id:s.id});
        D.favorites=out.favorites||[]; renderStyles();
        toast(D.favorites.includes(s.id)?"★ Favorite হয়েছে":"Favorite বাদ গেছে");
      }catch(e){ toast("⚠ Favorite হয়নি: "+e.message); fav.disabled=false; } };
    d.appendChild(fav);
    d.onclick=async()=>{
      selStyle=s.id;
      if(cur){
        snapshot(); cur.style=s.id;
        cur.colors={bg:s.bg,bg2:s.bg2||s.bg,text:s.text,accent:s.accent};
        renderEditor(); renderStyles();
        const ok=await saveNow();
        toast(ok?("Style বসেছে: "+s.name+" (রঙ render-এ যাবে)")
                :"⚠ Style save হয়নি — আবার চেষ্টা করো");
      } else {
        renderStyles();
        toast("Style বাছা হয়েছে: "+s.name+" — নতুন ভিডিওতে পাঠানো হবে (AI বদলালে editor-এ দেখাবে)");
      }
    };
    g.appendChild(d);
  });
}
$("customStyleBtn").onclick=async()=>{
  const name=$("csName").value.trim();
  if(!name) return toast("আগে style-এর নাম দাও");
  const btn=$("customStyleBtn"); btn.disabled=true;
  try{
    const st=await api("/api/styles/custom","POST",{name,
      bg:$("csBg").value,bg2:$("csBg2").value,text:$("csText").value,
      accent:$("csAccent").value});
    toast("✅ Style save হয়েছে: "+st.name); $("csName").value="";
    await load();
  }catch(e){ toast("⚠ Style save হয়নি: "+e.message); }
  finally{ btn.disabled=false; }
};

/* ---------- trending topics ---------- */
$("topicsRefreshBtn").onclick=async()=>{
  const btn=$("topicsRefreshBtn"); btn.disabled=true;
  $("topicsList").innerHTML='<p class="muted">Trending বিষয় আনছি…</p>';
  try{
    const out=await api("/api/topics/refresh","POST",{});
    const topics=out.topics||[];
    $("topicsList").innerHTML=topics.length?"":'<p class="muted">কোনো বিষয় পাওয়া যায়নি।</p>';
    topics.forEach(t=>{
      const title=typeof t==="string"?t:(t.topic||t.title||"");
      if(!title) return;
      const d=document.createElement("div"); d.className="queue-item";
      d.innerHTML=`<span><b>${esc(title)}</b>`+
        (t.score!==undefined?`<br><span class="muted">score ${esc(t.score)}`+
          `${t.source?" · "+esc(t.source):""}</span>`:"")+
        (t.link||t.url?`<br><a href="${esc(t.link||t.url)}" target="_blank" rel="noopener">উৎস দেখো</a>`:"")+
        `</span>`;
      const use=document.createElement("button"); use.textContent="এটা নাও";
      use.onclick=()=>{ $("topic").value=title; toast("বিষয় বসেছে"); $("topic").focus(); };
      d.appendChild(use); $("topicsList").appendChild(d);
    });
  }catch(e){ $("topicsList").innerHTML="";
    toast("⚠ Trending আনা যায়নি: "+e.message); }
  finally{ btn.disabled=false; }
};

/* ---------- projects ---------- */
function projectStatusLine(p){
  const bits=[];
  if(p.quality&&p.quality.score!==undefined) bits.push("quality "+p.quality.score+"/100");
  if(p.render&&p.render.mp4){
    const q=p.render.quality;
    bits.push(q?(q.pass?"🎞 MP4 তৈরি · quality pass":"⚠ MP4 তৈরি কিন্তু quality FAIL")
               :"🎞 MP4 তৈরি");
    if(p.render.bytes) bits.push((p.render.bytes/1024).toFixed(0)+" KB");
    if(p.render.at) bits.push(p.render.at);
  } else bits.push("MP4 হয়নি");
  if(p.audio) bits.push("🎙 voice তৈরি"+(p.audio.voice_route?" ("+p.audio.voice_route+")":""));
  return bits.join(" · ");
}
function renderProjects(){
  const el=$("projectList");
  el.innerHTML = D.projects.length ? "" : '<p class="muted">এখনো কোনো প্রজেক্ট নেই। উপরে বিষয় লিখে প্রথম ভিডিও বানান।</p>';
  D.projects.forEach(p=>{
    const d=document.createElement("div"); d.className="project";
    d.innerHTML=`<b>${esc(p.topic)}</b><span class="muted">${p.kind==="cartoon"?"কার্টুন":"মোশন"} · ${esc(p.size)} · ${p.scenes.length} scene · ধাপ: ${esc(p.stage)}<br>AI: ${esc(p.ai_used)} · ${esc(p.created)}<br>${esc(projectStatusLine(p))}</span>
      <div class="row btns"><button data-a="open">খুলুন</button><button data-a="dup">কপি</button><button data-a="del" class="danger">মুছুন</button></div>`;
    d.querySelector('[data-a=open]').onclick=()=>openProject(p,true);
    d.querySelector('[data-a=dup]').onclick=async ev=>{ ev.target.disabled=true;
      try{ await api(`/api/projects/${p.id}/duplicate`,"POST",{});
        toast("কপি হয়েছে"); load(); }
      catch(e){ toast("⚠ কপি হয়নি: "+e.message); ev.target.disabled=false; } };
    d.querySelector('[data-a=del]').onclick=async()=>{ if(!confirm("প্রজেক্ট মুছে ফেলবেন?"))return;
      try{ await apiDelete(`/api/projects/${p.id}`);
        if(cur&&cur.id===p.id){ cur=null; $("editorBody").hidden=true; $("editorEmpty").hidden=false; }
        toast("মুছে গেছে"); load();
      }catch(e){ toast("⚠ মোছা হয়নি: "+e.message); } };
    el.appendChild(d);
  });
}

/* ---------- triggers: run / edit (PUT) / toggle অবস্থা ---------- */
function renderTriggers(){
  const el=$("triggerList");
  el.innerHTML = D.triggers.length ? "" : '<p class="muted">কোনো trigger নেই। যেমন সকাল ৯টা, দুপুর ১টা, বিকেল ৫টা, রাত ৯টা — এভাবে যোগ করুন।</p>';
  D.triggers.forEach(t=>{
    const d=document.createElement("div"); d.className="trigger";
    const on=t.enabled!==false;
    d.innerHTML=`<b>${esc(t.time)}</b><span>${esc(t.topic||"auto বিষয়")} · ${t.kind==="cartoon"?"কার্টুন":"মোশন"} · ${esc(t.video_type)} · ${esc(t.emotion)} · ${t.count}টা · ${on?"🟢 চালু":"🔴 বন্ধ"}</span>`;
    const run=document.createElement("button"); run.textContent="এখনই চালাও";
    run.onclick=async()=>{ run.disabled=true; toast("Trigger চলছে…");
      try{ const out=await api(`/api/triggers/${t.id}/run`,"POST",{});
        const n=(out.made_project_ids||[]).length;
        toast(n?`✅ ${n}টা project তৈরি — OK-এর জন্য অপেক্ষা`:"Trigger চলেছে, কিন্তু project তৈরি হয়নি");
        await load(); maybeStartPolling(20000);
      }catch(e){ toast("⚠ Trigger চলেনি: "+e.message); }
      finally{ run.disabled=false; } };
    const edit=document.createElement("button"); edit.textContent="✏️ বদলাও";
    edit.onclick=()=>{
      editingTriggerId=t.id;
      $("trTime").value=t.time; $("trTopic").value=t.topic||"";
      $("trKind").value=t.kind||"motion"; $("trVtype").value=t.video_type;
      $("trEmotion").value=t.emotion; $("trCount").value=t.count||1;
      $("addTriggerBtn").textContent="💾 বদল save করো";
      toast("উপরে বদলে save চাপো"); $("trTime").focus();
    };
    const toggle=document.createElement("button");
    toggle.textContent=on?"বন্ধ করো":"চালু করো";
    toggle.title=on?"Trigger বন্ধ করো":"Trigger চালু করো";
    toggle.onclick=async()=>{ toggle.disabled=true;
      try{ await api(`/api/triggers/${t.id}`,"PUT",{enabled:!on});
        toast(on?"Trigger বন্ধ হয়েছে":"Trigger চালু হয়েছে"); load();
      }catch(e){ toast("⚠ চালু/বন্ধ হয়নি: "+e.message); }
      finally{ toggle.disabled=false; } };
    const del=document.createElement("button"); del.className="danger"; del.textContent="মুছুন";
    del.onclick=async()=>{ try{ await apiDelete(`/api/triggers/${t.id}`);
      toast("Trigger মোছা হয়েছে"); load(); }catch(e){ toast("⚠ "+e.message); } };
    d.append(run,edit,toggle,del); el.appendChild(d);
  });
}
$("addTriggerBtn").onclick=async()=>{
  const btn=$("addTriggerBtn"); btn.disabled=true;
  const body={time:$("trTime").value,topic:$("trTopic").value,
    kind:$("trKind").value,video_type:$("trVtype").value,style:"auto",
    emotion:$("trEmotion").value,count:+$("trCount").value};
  try{
    if(editingTriggerId){
      await api(`/api/triggers/${editingTriggerId}`,"PUT",body);
      editingTriggerId=null; btn.textContent="＋ আরেকটা time যোগ করো";
      toast("Trigger বদলেছে");
    } else {
      await api("/api/triggers","POST",body);
      toast("Time যোগ হয়েছে");
    }
    await load();
  }catch(e){ toast("⚠ Trigger save হয়নি: "+e.message); }
  finally{ btn.disabled=false; }
};

/* ---------- queue ---------- */
function renderQueue(){
  const el=$("queueList");
  const qs=(D&&D.queue_summary)||(STATUS&&STATUS.queue_summary);
  const sum=$("queueSummary");
  if(sum) sum.textContent=qs
    ? ("অবস্থা: "+Object.entries(qs.counts||{}).map(([k,v])=>k+" "+v).join(" · ")+
       (qs.alert_count?` · ⚠ alert ${qs.alert_count}টা`:""))
    : "";
  el.innerHTML = D.queue.length ? "" : '<p class="muted">Queue খালি।</p>';
  D.queue.forEach(q=>{
    const d=document.createElement("div");
    d.className="queue-item"+(isDlq(q)?" alert-item":"");
    d.innerHTML=`<span><b>${esc(q.topic)}</b><br>
      <span class="${isDlq(q)?"alert-text":"muted"}">${isDlq(q)?"⚠ ":""}${esc(q.kind)} · ${esc(q.status)}`+
      `${q.state?" · "+esc(q.state):""}${q.attempts?" · চেষ্টা "+q.attempts:""} · ${esc(q.created||"")}`+
      `${q.alert_reason?"<br>"+esc(q.alert_reason):""}`+
      `${q.last_error&&q.last_error!==q.alert_reason?"<br>"+esc(q.last_error):""}`+
      `${q.kind==="drive-sync"&&q.state==="waiting_credential"?"<br>Drive যুক্ত হলে sync হবে।":""}`+
      `${q.drive_link?`<br><a href="${esc(q.drive_link)}" target="_blank" rel="noopener">Drive-এ দেখো</a>`:""}`+
      `</span></span>`;
    if(q.kind==="ai-retry"){
      const r=document.createElement("button"); r.textContent="AI আবার চেষ্টা";
      r.onclick=async()=>{ r.disabled=true;
        try{ const out=await api(`/api/projects/${q.project_id}/ai-retry`,"POST",{});
          toast(out.fallback?"AI এখনো পাওয়া যায়নি, draft আগেরটাই আছে":"AI দিয়ে নতুন scene হয়েছে");
          load();
        }catch(e){ toast("⚠ AI retry হয়নি: "+e.message); r.disabled=false; } };
      d.appendChild(r);
    }
    if(isDlq(q)||q.state==="retry_wait") d.appendChild(retryButton("queue",q));
    const del=document.createElement("button"); del.className="danger"; del.textContent="বাদ দিন";
    del.onclick=async()=>{ try{ await apiDelete(`/api/queue/${q.id}`);
      toast("বাদ দেওয়া হয়েছে"); load(); }catch(e){ toast("⚠ "+e.message); } };
    d.appendChild(del); el.appendChild(d);
  });
}

/* ---------- providers: drag + ফোনে up/down ---------- */
async function saveProviderOrder(order){
  const out=await saveSettings({provider_order:order});
  if(out){ toast("AI ক্রম বদলেছে"); await load(); }
  else renderProviders(); /* আগের ক্রম ফিরিয়ে দেখাও */
}
function renderProviders(){
  const el=$("providerList"); el.innerHTML="";
  D.providers.forEach((p,i)=>{
    const d=document.createElement("div"); d.className="provider"; d.dataset.key=p.id;
    d.innerHTML=`<span class="handle">⠿</span><b>${esc(p.name)}</b>
      <span class="${p.key_set?"ok":"no"}">${p.key_set?"✅ key আছে, চালু":"key নেই — key এলে চালু হবে"}</span>`;
    const up=document.createElement("button"); up.textContent="⬆"; up.title="উপরে";
    up.disabled=i===0;
    up.onclick=()=>{ const order=D.providers.map(x=>x.id);
      [order[i-1],order[i]]=[order[i],order[i-1]]; saveProviderOrder(order); };
    const down=document.createElement("button"); down.textContent="⬇"; down.title="নিচে";
    down.disabled=i===D.providers.length-1;
    down.onclick=()=>{ const order=D.providers.map(x=>x.id);
      [order[i+1],order[i]]=[order[i],order[i+1]]; saveProviderOrder(order); };
    d.append(up,down); el.appendChild(d);
  });
  makeDraggable(el,".provider",order=>saveProviderOrder(order));
}

/* ---------- rules: backend থেকে ---------- */
function renderRules(){
  const el=$("rulesList"); if(!el) return;
  const rules=(D&&D.rules)||(STATUS&&STATUS.rules)||[];
  if(rules.length)
    el.innerHTML=rules.map(r=>`<li>${esc(r)}</li>`).join("");
}

/* ---------- create: ভুয়া timer নয়, আসল অবস্থা + কেটে যাওয়া সময় ---------- */
$("createBtn").onclick = async ()=>{
  const topic=$("topic").value.trim();
  if(!topic){ toast("আগে বিষয় লিখুন"); return; }
  const btn=$("createBtn"), sec=+$("seconds").value;
  btn.disabled=true;
  const t0=Date.now();
  const tick=()=>{ const s=Math.round((Date.now()-t0)/1000);
    $("progress").textContent=
      `Server-এ পাঠানো হয়েছে — AI script+scene বানাচ্ছে… (${s} সেকেন্ড কেটেছে)`+
      (sec>60?" লম্বা ভিডিও, বেশি সময় লাগতে পারে।":""); };
  tick(); const iv=setInterval(tick,1000);
  try{
    const p=await api("/api/projects","POST",{topic,kind:$("kind").value,
      video_type:$("vtype").value,size:$("size").value,
      style:selStyle||"auto",emotion:$("emotion").value,seconds:sec});
    clearInterval(iv);
    const took=Math.round((Date.now()-t0)/1000);
    $("progress").textContent = p.ai_used==="template-fallback"
      ? `AI key/limit না থাকায় template দিয়ে draft হয়েছে (${took} সেকেন্ড), queue-তে retry রাখা আছে। কাজ থামেনি।`
      : `হয়ে গেছে (${took} সেকেন্ড) — ${p.ai_used} AI দিয়ে script+scene তৈরি`+
        (p.quality?`, quality ${p.quality.score}/100`:"")+
        (p.render_estimate&&p.render_estimate.note?"। "+p.render_estimate.note:"");
    editorDirty=false;
    await load(); openProject(p,true);
    showTab("video");
  }catch(e){ clearInterval(iv);
    $("progress").textContent="⚠ ভিডিও তৈরি হয়নি: "+e.message; toast("⚠ "+e.message); }
  finally{ btn.disabled=false; }
};

/* ---------- editor ---------- */
function snapshot(){ if(!cur) return;
  undoStack.push(JSON.stringify(cur)); if(undoStack.length>40)undoStack.shift(); redoStack=[]; }
let saveTimer=null, saveSeq=0;
function setSaveState(msg){ const el=$("saveState"); if(el) el.textContent=msg; }
/* এখনই save করে সত্যি হলো কিনা ফেরত দেয় */
async function saveNow(){
  if(!cur) return false;
  clearTimeout(saveTimer);
  const seq=++saveSeq, id=cur.id;
  setSaveState("Save হচ্ছে…");
  try{
    const out=await api(`/api/projects/${id}`,"PUT",cur);
    if(seq!==saveSeq) return true;
    if(out&&out.scenes&&cur&&cur.id===id){
      cur.scenes=out.scenes; cur.voice_direction=out.voice_direction;
      cur.script=out.script;
      /* packaging server রাখল কিনা যাচাই — না রাখলে সৎ নোট */
      if(cur.packaging&&out.packaging&&
         out.packaging.chosen_title!==cur.packaging.chosen_title)
        cur._pkgUnsaved=true;
      else if(out.packaging) cur._pkgUnsaved=false;
    }
    editorDirty=false;
    setSaveState("✅ Save হয়েছে "+new Date().toLocaleTimeString("bn-BD"));
    return true;
  }catch(e){
    setSaveState("⚠ Save হয়নি: "+e.message+" — আবার বদলালে আবার চেষ্টা হবে");
    toast("⚠ Save হয়নি: "+e.message);
    return false;
  }
}
function save(){
  if(!cur) return;
  editorDirty=true; setSaveState("বদল save বাকি…");
  clearTimeout(saveTimer);
  saveTimer=setTimeout(()=>{ saveNow().then(ok=>{ if(ok) renderEditor(); }); },600);
}
function openProject(p, scroll){
  cur=JSON.parse(JSON.stringify(p)); sceneIdx=0; undoStack=[]; redoStack=[];
  editorDirty=false;
  $("editorEmpty").hidden=true; $("editorBody").hidden=false;
  fillSelect($("edSize"),D.sizes,cur.size);
  fillSelect($("edVoice"),D.voices,cur.voice);
  $("edVoiceStyle").innerHTML=(D.voice_styles||[]).map(v=>
    `<option value="${esc(v.id)}" ${v.id===(cur.voice_style||"auto")?"selected":""}>${esc(v.label)}</option>`).join("");
  fillSelect($("edMusic"),D.musics,cur.music);
  fillSelect($("scLayout"),D.layouts); fillSelect($("scIcon"),D.icons);
  fillSelect($("scEmotion"),D.emotions);
  setSaveState("");
  renderEditor();
  probeMedia();
  if(scroll) showTab("video");
}
function styleOf(id){ return allStyles().find(s=>s.id===id)||(D.styles||[])[0]||
  {name:id||"style",font:"Hind Siliguri",anim:"pop"}; }
function renderEditor(){
  if(!cur) return;
  cur.colors=cur.colors||{bg:"#111827",bg2:"#1e3a5f",text:"#ffffff",accent:"#ffd400"};
  cur.logo=cur.logo||{text:"",image:"",corner:"top-right"};
  $("edStyleName").value=styleOf(cur.style).name+" ("+(cur.style_reason||"AI বেছেছে")+")";
  $("edSize").value=cur.size;
  $("cBg").value=cur.colors.bg; $("cBg2").value=cur.colors.bg2||cur.colors.bg;
  $("cText").value=cur.colors.text; $("cAccent").value=cur.colors.accent;
  $("edVoice").value=cur.voice; $("edMusic").value=cur.music;
  $("edMusicVol").value=cur.music_volume;
  $("logoText").value=cur.logo.text||""; $("logoCorner").value=cur.logo.corner||"top-right";
  if(document.activeElement!==$("edScript")) $("edScript").value=cur.script||"";
  $("stage").value=cur.stage;
  const list=$("sceneList"); list.innerHTML="";
  cur.scenes.forEach((s,i)=>{
    const d=document.createElement("div");
    d.className="scene-card"+(i===sceneIdx?" sel":"");
    d.innerHTML=`<b>${i+1}. ${esc(s.title)}</b> <small>${s.seconds} সেকেন্ড · ${esc(s.emotion)}</small><br><small>${esc(s.sub)}</small>`;
    d.onclick=()=>{sceneIdx=i;renderEditor();};
    list.appendChild(d);
  });
  const s=cur.scenes[sceneIdx]; if(!s) return;
  const setVal=(id,v)=>{ if(document.activeElement!==$(id)) $(id).value=v; };
  setVal("scKicker",s.kicker||""); setVal("scTitle",s.title); setVal("scSub",s.sub||"");
  setVal("scVoice",s.voice_line||""); setVal("scSeconds",s.seconds);
  const vd=s.voice_direction;
  $("scDirection").textContent=vd?`🎙 ${vd.style_label} · ${vd.emotion} · গতি ${vd.rate} · বিরতি ${vd.pause_after}s`+
    (vd.emphasis&&vd.emphasis.length?` · জোর: ${vd.emphasis.join(", ")}`:"")+
    (vd.pronunciation&&vd.pronunciation.length?` · উচ্চারণ: ${vd.pronunciation.join(", ")}`:""):"";
  $("scLayout").value=s.layout; $("scIcon").value=s.icon; $("scEmotion").value=s.emotion;
  renderPreview(s);
  const total=cur.scenes.reduce((a,x)=>a+ +x.seconds,0);
  $("pvMeta").textContent=`মোট ${total.toFixed(1)} সেকেন্ড · ${cur.scenes.length} scene · ${cur.size} · AI: ${cur.ai_used}`+
    (cur.quality?` · quality ${cur.quality.score}/100`:"")+
    (cur.render_estimate&&cur.render_estimate.note?"\n"+cur.render_estimate.note:"");
  updateRenderUI(cur); renderPackaging();
  const mk=cur.id+"|"+(cur.audio?cur.audio.seconds||"1":"0")+"|"+
    (cur.render&&cur.render.mp4?"r":"");
  if(mk!==probedMediaKey) probeMedia();
}
function updateRenderUI(p){
  if(!cur||(p&&p.id!==cur.id)) return;
  const proj=p||cur, btn=$("mp4Btn"), st=$("renderState");
  const job=((D&&D.queue)||[]).find(q=>q.kind==="render"&&q.project_id===cur.id);
  if(proj.render&&proj.render.mp4){
    btn.disabled=false;
    const q=proj.render.quality;
    btn.textContent="⬇ MP4 Download"+(proj.render.bytes?
      ` (${(proj.render.bytes/1024).toFixed(0)} KB)`:"");
    if(st) st.textContent=(q?(q.pass?"🎞 MP4 তৈরি · quality pass"
        :"⚠ MP4 তৈরি কিন্তু quality FAIL: "+(q.failures||[]).join("; "))
      :"🎞 MP4 তৈরি")+(proj.render.at?" · "+proj.render.at:"")+
      (proj.render.voice_route?" · voice: "+proj.render.voice_route:"");
  } else {
    btn.disabled=true; btn.textContent="⬇ MP4 Download (render হলে চালু হবে)";
    if(st) st.textContent=job?("Render অবস্থা: "+job.status+
      (job.alert_reason?" — "+job.alert_reason:"")):"MP4 এখনো render হয়নি।";
  }
  const ab=$("audioState");
  if(ab) ab.textContent=proj.audio
    ? `🎙 Voice+music তৈরি${proj.audio.seconds?" ("+proj.audio.seconds+" সেকেন্ড)":""}`+
      (proj.audio.voice_route?" · route: "+proj.audio.voice_route:"")+
      (proj.audio.honest_note?"\n"+proj.audio.honest_note:"")
    : "Voice+music এখনো বানানো হয়নি।";
}
function renderPreview(s){
  const pv=$("preview"), st=styleOf(cur.style);
  pv.style.background=`linear-gradient(160deg,${cur.colors.bg},${cur.colors.bg2||cur.colors.bg})`;
  pv.style.color=cur.colors.text; pv.style.fontFamily=`'${st.font||"Hind Siliguri"}',sans-serif`;
  pv.style.aspectRatio=cur.size.replace(":","/");
  pv.style.width = cur.size==="16:9" ? "min(460px,92vw)" : "min(320px,90vw)";
  const anim="anim-"+(st.anim||"pop");
  ["pvKicker","pvIcon","pvTitle","pvSub"].forEach(id=>{
    const el=$(id); el.classList.remove("anim-pop","anim-slide","anim-fade","anim-type");
    void el.offsetWidth; el.classList.add(anim);});
  $("pvKicker").textContent=s.kicker||""; $("pvKicker").style.color=cur.colors.accent;
  $("pvIcon").textContent = s.layout==="text" ? "" : (ICON_GLYPH[s.icon]||"✦");
  $("pvTitle").textContent=s.title; $("pvSub").textContent=s.sub||"";
  $("pvCaption").textContent=s.subtitle||s.voice_line||s.title;
  pv.dataset.movement=s.movement||"pop";
  pv.title=`${s.start??0}s–${s.end??""}s · ${s.movement||""} · ${s.image_keyword||""}`;
  const pc=$("pvChar");
  if(s.character){ pc.innerHTML=`<img alt="চরিত্র" src="/api/characters/${s.character}.svg?mouth=${encodeURIComponent("অল্প খোলা")}">`;
    pc.style.display="block"; } else pc.style.display="none";
  const lg=$("pvLogo");
  lg.innerHTML = cur.logo.image ? `<img src="${cur.logo.image}" alt="logo">` : esc(cur.logo.text||"");
  lg.style.display = (cur.logo.image||cur.logo.text) ? "block":"none";
  const c=cur.logo.corner||"top-right";
  lg.style.top=c.startsWith("top")?"12px":"auto"; lg.style.bottom=c.startsWith("bottom")?"52px":"auto";
  lg.style.left=c.endsWith("left")?"12px":"auto"; lg.style.right=c.endsWith("right")?"12px":"auto";
}
$("playBtn").onclick=()=>{
  if(!cur) return; clearInterval(playTimer); let i=0;
  const step=()=>{ if(i>=cur.scenes.length){clearInterval(playTimer);return;}
    sceneIdx=i; renderEditor(); const sec=cur.scenes[i].seconds; i++;
    clearInterval(playTimer); playTimer=setInterval(step, sec*1000); };
  step();
};
$("undoBtn").onclick=()=>{ if(!undoStack.length)return toast("Undo করার কিছু নেই");
  redoStack.push(JSON.stringify(cur)); cur=JSON.parse(undoStack.pop()); renderEditor(); save(); };
$("redoBtn").onclick=()=>{ if(!redoStack.length)return toast("Redo করার কিছু নেই");
  undoStack.push(JSON.stringify(cur)); cur=JSON.parse(redoStack.pop()); renderEditor(); save(); };

async function changedToast(msg){ const ok=await saveNow();
  toast(ok?msg:"⚠ বদল save হয়নি — উপরের save অবস্থা দেখো"); }
$("edSize").onchange=async e=>{snapshot();cur.size=e.target.value;renderEditor();
  await changedToast("Size বদলেছে");};
[["cBg","bg"],["cBg2","bg2"],["cText","text"],["cAccent","accent"]].forEach(([id,k])=>{
  $(id).oninput=e=>{cur.colors[k]=e.target.value;renderPreview(cur.scenes[sceneIdx]);save();};
  $(id).onchange=()=>changedToast("রঙ save হয়েছে — render-এ এই রঙই যাবে");});
$("edVoice").onchange=async e=>{snapshot();cur.voice=e.target.value;
  await changedToast("Voice বদলেছে");};
$("edVoiceStyle").onchange=async e=>{snapshot();cur.voice_style=e.target.value;
  renderEditor(); await changedToast("Voice style বদলেছে — direction নতুন করে বসেছে");};
$("edMusic").onchange=async e=>{snapshot();cur.music=e.target.value;
  await changedToast("Music বদলেছে");};
$("edMusicVol").oninput=e=>{cur.music_volume=+e.target.value;save();};
$("logoText").oninput=e=>{cur.logo.text=e.target.value;renderPreview(cur.scenes[sceneIdx]);save();};
$("logoCorner").onchange=async e=>{snapshot();cur.logo.corner=e.target.value;renderEditor();
  await changedToast("Logo কোণ বদলেছে — MP4 render-এ এই কোণেই বসবে");};
$("logoFile").onchange=e=>{ const f=e.target.files[0]; if(!f)return;
  const r=new FileReader();
  r.onload=async()=>{snapshot();cur.logo.image=r.result;renderEditor();
    await changedToast("Logo ছবি বসেছে — MP4 render-এ যাবে");};
  r.onerror=()=>toast("⚠ Logo ছবি পড়া যায়নি");
  r.readAsDataURL(f); };
$("edScript").oninput=e=>{cur.script=e.target.value;save();};
$("stage").onchange=async e=>{snapshot();cur.stage=e.target.value;
  await changedToast(cur.stage==="final_ok"?"Final OK দেওয়া হয়েছে":"ধাপ বদলেছে, OK বাকি");};
[["scKicker","kicker"],["scTitle","title"],["scSub","sub"],["scVoice","voice_line"]].forEach(([id,k])=>{
  $(id).oninput=e=>{cur.scenes[sceneIdx][k]=e.target.value;renderPreview(cur.scenes[sceneIdx]);save();};});
$("scSeconds").onchange=e=>{snapshot();cur.scenes[sceneIdx].seconds=Math.max(1.5,Math.min(12,+e.target.value||3.5));renderEditor();save();};
$("scLayout").onchange=e=>{snapshot();cur.scenes[sceneIdx].layout=e.target.value;renderEditor();save();};
$("scIcon").onchange=e=>{snapshot();cur.scenes[sceneIdx].icon=e.target.value;renderEditor();save();};
$("scEmotion").onchange=e=>{snapshot();cur.scenes[sceneIdx].emotion=e.target.value;renderEditor();save();};
$("addSceneBtn").onclick=()=>{snapshot();
  cur.scenes.splice(sceneIdx+1,0,{id:Math.random().toString(16).slice(2,10),type:"point",
    kicker:"নতুন scene",title:"এখানে বড় লেখা",sub:"নিচের লেখা",seconds:3.5,
    layout:"text-icon",icon:"star",emotion:"বন্ধুসুলভ",voice_line:"এখানে যা বলা হবে"});
  sceneIdx++; renderEditor(); save();};
$("scDelete").onclick=()=>{ if(cur.scenes.length<=1)return toast("শেষ scene মোছা যাবে না");
  snapshot(); cur.scenes.splice(sceneIdx,1); sceneIdx=Math.max(0,sceneIdx-1); renderEditor(); save();};
$("scUp").onclick=()=>{ if(sceneIdx===0)return; snapshot();
  [cur.scenes[sceneIdx-1],cur.scenes[sceneIdx]]=[cur.scenes[sceneIdx],cur.scenes[sceneIdx-1]];
  sceneIdx--; renderEditor(); save();};
$("scDown").onclick=()=>{ if(sceneIdx>=cur.scenes.length-1)return; snapshot();
  [cur.scenes[sceneIdx+1],cur.scenes[sceneIdx]]=[cur.scenes[sceneIdx],cur.scenes[sceneIdx+1]];
  sceneIdx++; renderEditor(); save();};
$("exportBtn").onclick=()=>{ if(cur) location.href=`/api/projects/${cur.id}/export`; };

/* ---------- packaging ---------- */
function promptPackText(){
  const pk=cur.packaging||{};
  if(pk.prompt_pack) return pk.prompt_pack;
  const lines=[`বিষয়: ${cur.topic}`,
    `Title: ${pk.chosen_title||cur.topic}`,"",
    "Script (voiceover):",cur.script||"","",
    "Scene অনুযায়ী লেখা:"];
  cur.scenes.forEach((s,i)=>lines.push(
    `${i+1}. [${s.kicker||""}] ${s.title} — ${s.sub||""} | voice: ${s.voice_line||""}`));
  lines.push("","Thumbnail লেখা: "+((pk.thumbnail||{}).text||""),
    "Tags: "+(pk.tags||[]).join(", "));
  return lines.join("\n");
}
function renderPackaging(){
  const box=$("packagingBox"); if(!box||!cur) return;
  const pk=cur.packaging||{};
  const titles=pk.titles||(pk.chosen_title?[pk.chosen_title]:[]);
  const wrap=$("pkgTitles"); wrap.innerHTML=titles.length
    ? "<label>Title বাছো</label>" : '<p class="muted">Packaging এখনো তৈরি হয়নি।</p>';
  titles.forEach(t=>{
    const lab=document.createElement("label"); lab.className="speak-row";
    const radio=document.createElement("input"); radio.type="radio"; radio.name="pkgTitle";
    radio.checked=(pk.chosen_title===t);
    radio.onchange=async()=>{
      cur.packaging=cur.packaging||{}; cur.packaging.chosen_title=t;
      const ok=await saveNow(); renderPackaging();
      toast(!ok?"⚠ Title save হয়নি"
        :cur._pkgUnsaved?"Title বাছা হয়েছে, কিন্তু server-এর উত্তরে বাছাটা মেলেনি — আবার বাছো"
        :"✅ Title বাছা হয়েছে");
    };
    lab.append(radio,document.createTextNode(" "+t)); wrap.appendChild(lab);
  });
  $("pkgDesc").value=pk.description||"";
  $("pkgTags").textContent=(pk.tags&&pk.tags.length)
    ? "Tags: "+pk.tags.join(", ")+((pk.hashtags||[]).length?"  "+pk.hashtags.join(" "):"") : "";
  const th=pk.thumbnail||{};
  $("pkgThumbText").textContent=th.text
    ? `Thumbnail লেখা: “${th.text}”${th.size?" · "+th.size:""}${th.spec?" — "+th.spec:""}` : "";
  $("pkgPromptPack").value=promptPackText();
  $("pkgNote").textContent=cur._pkgUnsaved
    ? "⚠ বাছা title server-এর উত্তরে মেলেনি — আবার বেছে save করো।"
    : "";
}
$("pkgCopyDesc").onclick=()=>copyText($("pkgDesc").value,"Description");
$("pkgCopyTags").onclick=()=>{ const pk=(cur&&cur.packaging)||{};
  copyText((pk.tags||[]).join(", "),"Tags"); };
$("pkgCopyPrompt").onclick=()=>copyText($("pkgPromptPack").value,"Prompt pack");

/* audio/thumbnail file endpoint থাকলে চালু, না থাকলে সৎভাবে বন্ধ */
async function probeFile(url, types){
  try{
    const r=await fetch(url,{method:"GET"});
    const ct=r.headers.get("content-type")||"";
    const ok=r.ok && types.some(t=>ct.includes(t));
    if(r.body) r.body.cancel().catch(()=>{});
    return ok;
  }catch(e){ return false; }
}
let probedMediaKey="";
async function probeMedia(){
  if(!cur) return;
  const id=cur.id;
  probedMediaKey=id+"|"+(cur.audio?cur.audio.seconds||"1":"0")+"|"+
    (cur.render&&cur.render.mp4?"r":"");
  const player=$("audioPlayer"), playBtn=$("audioPlayBtn"), dl=$("audioDownloadBtn");
  playBtn.disabled=true; player.hidden=true;
  dl.removeAttribute("href"); dl.classList.add("disabled-link");
  dl.setAttribute("aria-disabled","true");
  if(cur.audio){
    const url=`/api/projects/${id}/audio`;
    if(await probeFile(url,["audio/","octet-stream"]) && cur&&cur.id===id){
      player.src=url; player.hidden=false; playBtn.disabled=false;
      dl.href=url; dl.setAttribute("download","");
      dl.classList.remove("disabled-link"); dl.removeAttribute("aria-disabled");
    } else if(cur&&cur.id===id){
      $("audioState").textContent+=
        "\n⚠ Audio record আছে, কিন্তু file পাওয়া যাচ্ছে না — আবার audio বানাও।";
    }
  }
  const img=$("pkgThumbImg"), tdl=$("pkgThumbDownload");
  img.hidden=true; tdl.hidden=true;
  const turl=`/api/projects/${id}/thumbnail`;
  if(await probeFile(turl,["image/"]) && cur&&cur.id===id){
    img.src=turl; img.hidden=false;
    tdl.href=turl; tdl.hidden=false;
  }
}
$("audioPlayBtn").onclick=()=>{
  const p=$("audioPlayer");
  if(p.paused){ p.play().catch(()=>toast("⚠ Audio চালানো যায়নি")); }
  else p.pause();
};

/* ---------- render / audio বোতাম: সৎ অবস্থা ---------- */
$("renderBtn").onclick=async()=>{
  if(!cur)return;
  const btn=$("renderBtn"); btn.disabled=true;
  try{
    if(editorDirty){ const ok=await saveNow();
      if(!ok){ toast("⚠ আগে save ঠিক করো, তারপর render"); return; } }
    const job=await api(`/api/projects/${cur.id}/queue-render`,"POST",{run:true});
    toast("Render queue-তে গেছে — অবস্থা: "+(job.status||"শুরু হচ্ছে")+
      "। এখানেই update দেখাবে।");
    await load(); maybeStartPolling(60000);
  }catch(e){ toast("⚠ Render শুরু হয়নি: "+e.message); }
  finally{ btn.disabled=false; }
};
$("audioBtn").onclick=async()=>{
  if(!cur)return;
  const btn=$("audioBtn"); btn.disabled=true;
  toast("Voice+music বানাচ্ছি… quota শেষ হলে থামবে, robotic voice হবে না।");
  try{
    if(editorDirty){ const ok=await saveNow();
      if(!ok){ toast("⚠ আগে save ঠিক করো, তারপর voice"); return; } }
    const a=await api(`/api/projects/${cur.id}/audio`,"POST",{});
    cur.audio={seconds:a.seconds,voice_route:a.voice_route,
      honest_note:a.honest_note,clone_used_scenes:a.clone_used_scenes};
    renderEditor(); probeMedia();
    toast(`✅ Voice+music তৈরি (${a.seconds} সেকেন্ড${a.voice_route?", "+a.voice_route:""})`);
    await load();
  }catch(e){ toast("⚠ Voice হয়নি: "+e.message); }
  finally{ btn.disabled=false; }
};
$("mp4Btn").onclick=()=>{
  if(!cur) return;
  if(!(cur.render&&cur.render.mp4))
    return toast("MP4 এখনো তৈরি হয়নি — আগে Render করো");
  location.href=`/api/projects/${cur.id}/mp4`;
};

/* ---------- voice/music/cartoon ---------- */
function renderVoice(){
  const c=D.clone||{};
  $("cloneStatus").textContent=(c.engine_ready?"🟢 ":"🟡 ")+
    `${c.slots_ready||0}/${c.slots_total||8} emotion reference তৈরি। ${c.note||""} ${c.storage_note||""}`+
    (c.analysis?` Sample: ${c.analysis.seconds} সেকেন্ড, মান ${c.analysis.grade}`+
      (c.analysis.warnings&&c.analysis.warnings.length?" — "+c.analysis.warnings.join("; "):""):"");
  const guide=(c.sample_guide||{}).sections||[];
  $("sampleScript").innerHTML=guide.map(x=>
    `<li><b>${esc(x.label)}</b> <span class="muted">(${esc(x.instruction)})</span><br>${esc(x.text)}</li>`).join("");
  $("cloneList").innerHTML=(D.clone_slots||[]).map(x=>
    `<div class="queue-item"><span>${x.present?"✅":"⬜"} ${esc(x.emotion)}<br><span class="muted">${esc(x.note)}</span></span></div>`).join("");
  $("cloneReplace").innerHTML=(D.clone_slots||[]).map(x=>
    `<div class="queue-item"><span>${esc(x.emotion)}</span>
     <label class="file-btn">বদলাও<input type="file" accept="audio/*" hidden data-slot="${x.slot}"></label></div>`).join("");
  $("cloneReplace").querySelectorAll("input[type=file]").forEach(inp=>{
    inp.onchange=()=>{ const f=inp.files[0]; if(!f)return; const r=new FileReader();
      r.onload=async()=>{ try{ await api(`/api/clone-samples/${inp.dataset.slot}`,"POST",
        {filename:f.name,data_base64:String(r.result).split(",")[1]});
        toast("Reference বদলেছে"); load(); }catch(e){ toast("⚠ "+e.message); } };
      r.onerror=()=>toast("⚠ File পড়া যায়নি");
      r.readAsDataURL(f); };});
  $("masterSample").onchange=e=>{ const f=e.target.files[0]; if(!f)return;
    toast("Sample নিচ্ছি, emotion ভাগ করছি…"); const r=new FileReader();
    r.onload=async()=>{ try{ const out=await api("/api/clone-samples/master","POST",
      {filename:f.name,data_base64:String(r.result).split(",")[1]});
      toast(out.manifest&&out.manifest.split_done?"✅ ৮টা emotion reference তৈরি":"Sample save হয়েছে — অবস্থা দেখো");
      speak(out.clone?out.clone.note:"", false); load();
    }catch(err){ toast("⚠ Sample হয়নি: "+err.message); } };
    r.onerror=()=>toast("⚠ File পড়া যায়নি");
    r.readAsDataURL(f); };
  $("cloneDelete").onclick=async()=>{ if(!confirm("Sample মুছে ফেলবে? Clone reference সব যাবে।"))return;
    try{ await apiDelete("/api/clone-samples/master");
      toast("Sample মোছা হয়েছে"); load();
    }catch(e){ toast("⚠ মোছা হয়নি: "+e.message); } };
  $("voiceInfo").innerHTML=(D.voice_profiles||[]).map(v=>
    `<div>🎙 <b>${esc(v.name)}</b> <span class="muted">${esc(v.route)}${v.note?" · "+esc(v.note):""}</span></div>`).join("")+
    (D.voice_styles||[]).map(v=>`<div>🎚 <b>${esc(v.label)}</b> <span class="muted">${esc(v.desc)}</span></div>`).join("");
  $("musicList").innerHTML=(D.music_tracks||[]).filter(m=>m.id!=="none").map(m=>
    `<div class="queue-item"><span>🎵 <b>${esc(m.name)}</b> <span class="muted">${esc(m.mood)} · ${m.bpm} BPM · ${esc(m.license)}</span></span></div>`).join("");
  $("charList").innerHTML=(D.characters||[]).map(ch=>
    `<figure><img alt="${esc(ch.name)}" src="/api/characters/${ch.id}.svg"><figcaption>${esc(ch.name)}</figcaption></figure>`).join("");
}

/* ---------- instruction editor ---------- */
function renderInstructions(){
  const sel=$("instrStage"); if(!sel||!D.instructions) return;
  const prev=sel.value;
  sel.innerHTML=D.instructions.map(x=>`<option value="${x.id}">${esc(x.title)}${x.edited?" (বদলানো)":""}</option>`).join("");
  if(prev&&D.instructions.some(x=>x.id===prev)) sel.value=prev;
  const show=()=>{ const st=D.instructions.find(x=>x.id===sel.value);
    if(st && document.activeElement!==$("instrRules"))
      $("instrRules").value=st.rules.join("\n"); };
  sel.onchange=show; show();
  const ul=$("instrCustom");
  ul.innerHTML=(D.custom_instructions||[]).map(c=>
    `<li>${esc(c.text)} <span class="muted">[${esc(c.stage)}]</span> <button data-del="${c.id}" class="danger">বাদ</button></li>`).join("");
  ul.querySelectorAll("[data-del]").forEach(b=>b.onclick=async()=>{
    try{ await apiDelete(`/api/instructions/custom/${b.dataset.del}`);
      toast("বাদ দেওয়া হয়েছে"); load();
    }catch(e){ toast("⚠ বাদ হয়নি: "+e.message); } });
}
$("instrSave").onclick=async()=>{
  const rules=$("instrRules").value.split("\n").map(x=>x.trim()).filter(Boolean);
  try{ await api(`/api/instructions/${$("instrStage").value}`,"POST",{rules});
    toast("✅ নিয়ম save হয়েছে — AI-রা এখন এটাই মানবে"); load();
  }catch(e){ toast("⚠ নিয়ম save হয়নি: "+e.message); } };
$("instrReset").onclick=async()=>{
  try{ await api(`/api/instructions/${$("instrStage").value}`,"POST",{reset:true});
    toast("↩ আগের নিয়ম ফিরেছে"); load();
  }catch(e){ toast("⚠ Reset হয়নি: "+e.message); } };
$("instrAdd").onclick=async()=>{
  const text=$("instrNew").value.trim(); if(!text) return toast("আগে লেখো");
  try{ await api("/api/instructions/custom","POST",{text,stage:$("instrStage").value});
    $("instrNew").value=""; toast("✅ Instruction যোগ হয়েছে"); load();
  }catch(e){ toast("⚠ যোগ হয়নি: "+e.message); } };

/* ---------- Assistant: বাংলা chat + voice (bn-BD), fallback text ---------- */
function bubble(text, who){
  const d=document.createElement("div"); d.className="bubble "+who; d.textContent=text;
  $("chatLog").appendChild(d); $("chatLog").scrollTop=$("chatLog").scrollHeight; return d;
}
let voicesReady=[];
function loadVoices(){ if("speechSynthesis" in window) voicesReady=speechSynthesis.getVoices()||[]; }
if("speechSynthesis" in window){ loadVoices(); speechSynthesis.onvoiceschanged=loadVoices; }
window.__nativeSpeakThenListen=false;
window.__nativeVoiceSpoken=()=>{ if(window.__nativeSpeakThenListen){
  window.__nativeSpeakThenListen=false;
  if(window.maybeListenAgain) window.maybeListenAgain(); } };
/* speak/volume/rate/conv — ফোনে save থাকে, reload-এ ফিরে আসে */
let voiceVol=+(localStorage.getItem("voiceVol")||100)/100;
let voiceRate=+(localStorage.getItem("voiceRate")||100)/100;
function restoreSpeakPrefs(){
  const sp=localStorage.getItem("speakToggle"), cv=localStorage.getItem("convToggle");
  if(sp!==null) $("speakToggle").checked=sp==="1";
  if(cv!==null) $("convToggle").checked=cv==="1";
  $("speakToggle").onchange=e=>localStorage.setItem("speakToggle",e.target.checked?"1":"0");
  $("convToggle").onchange=e=>localStorage.setItem("convToggle",e.target.checked?"1":"0");
}
restoreSpeakPrefs();
function speakFallback(text, thenListen){
  if(window.AndroidVoice){
    window.__nativeSpeakThenListen=!!thenListen;
    try{
      if(window.AndroidVoice.speakWithSettings)
        window.AndroidVoice.speakWithSettings(String(text), voiceVol, voiceRate, 1.05);
      else window.AndroidVoice.speak(String(text));
      return;
    }catch(e){ window.__nativeSpeakThenListen=false; }
  }
  if(!("speechSynthesis" in window)){ if(thenListen) maybeListenAgain(); return; }
  try{ speechSynthesis.cancel();
    const u=new SpeechSynthesisUtterance(text); u.lang="bn-BD";
    u.volume=Math.min(1,voiceVol); u.rate=voiceRate; u.pitch=1.05;
    const v=voicesReady.find(v=>v.lang&&v.lang.toLowerCase().startsWith("bn"))||voicesReady[0];
    if(v) u.voice=v;
    u.onend=()=>{ if(thenListen) maybeListenAgain(); };
    u.onerror=()=>{ if(thenListen) maybeListenAgain(); };
    speechSynthesis.speak(u); }catch(e){ if(thenListen) maybeListenAgain(); }
}
let speakAudio=null;
async function speak(text, thenListen){
  if(!text) { if(thenListen) maybeListenAgain(); return; }
  if(!$("speakToggle").checked){ if(thenListen) maybeListenAgain(); return; }
  try{
    const r=await fetch("/api/tts",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({text:String(text).slice(0,900)})});
    if(!r.ok) throw new Error("tts "+r.status);
    const blob=await r.blob();
    if(speakAudio){ speakAudio.pause(); }
    speakAudio=new Audio(URL.createObjectURL(blob));
    speakAudio.volume=Math.min(1,voiceVol); speakAudio.playbackRate=voiceRate;
    speakAudio.onended=()=>{ if(thenListen) maybeListenAgain(); };
    speakAudio.onerror=()=>speakFallback(text, thenListen);
    await speakAudio.play();
    return;
  }catch(e){ speakFallback(text, thenListen); }
}
async function askAssistant(text, confirmed=false){
  if(!confirmed) bubble(text,"me");
  try{
    const out=await api("/api/assistant","POST",{text,confirmed});
    const b=bubble(out.reply,"bot"); speak(out.reply, !out.needs_confirmation);
    if(out.needs_confirmation){
      const row=document.createElement("div"); row.className="confirm-btns";
      const yes=document.createElement("button"); yes.className="primary"; yes.textContent="✅ হ্যাঁ, ঠিক আছে";
      const no=document.createElement("button"); no.textContent="না, বাদ দাও";
      yes.onclick=()=>{row.remove(); askAssistant(text,true);};
      no.onclick=()=>{row.remove(); bubble("ঠিক আছে, কিছু করিনি।","bot");};
      row.append(yes,no); b.appendChild(row);
    }
    const dta=out.data||{};
    if(dta.client_action==="volume_up"){ voiceVol=Math.min(1,voiceVol+0.25);
      localStorage.setItem("voiceVol",voiceVol*100); $("voiceVolume").value=voiceVol*100; }
    if(dta.client_action==="volume_down"){ voiceVol=Math.max(0.3,voiceVol-0.25);
      localStorage.setItem("voiceVol",voiceVol*100); $("voiceVolume").value=voiceVol*100; }
    if(dta.client_action==="speak_off"){ $("speakToggle").checked=false;
      localStorage.setItem("speakToggle","0"); }
    if(dta.client_action==="speak_on"){ $("speakToggle").checked=true;
      localStorage.setItem("speakToggle","1"); }
    /* editor reset নয়: load() খোলা project ও edit অবস্থা রাখে;
       শুধু assistant নতুন project বানালে সেটা খোলে */
    await load();
    if(dta.tab) showTab(dta.tab);
    if(dta.project_id){ const pr=(D.projects||[]).find(x=>x.id===dta.project_id);
      if(pr && (!cur||cur.id!==pr.id)){ showTab("video"); openProject(pr,false); } }
    maybeStartPolling(20000);
  }catch(e){ bubble("সমস্যা: "+e.message,"bot"); }
}
$("chatSend").onclick=()=>{ const v=$("chatInput").value.trim(); if(!v)return;
  $("chatInput").value=""; askAssistant(v); };
$("chatInput").addEventListener("keydown",e=>{ if(e.key==="Enter") $("chatSend").click(); });
document.querySelectorAll("[data-q]").forEach(b=>b.onclick=()=>askAssistant(b.dataset.q));
(function voice(){
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  const status=m=>{ $("voiceStatus").textContent=m; };
  const chrome=$("chromeLink");
  chrome.href=/Android/i.test(navigator.userAgent)
    ? `intent://${location.host}/#Intent;scheme=https;package=com.android.chrome;end`
    : location.href;
  $("voiceVolume").value=voiceVol*100; $("voiceRate").value=voiceRate*100;
  $("voiceVolume").oninput=e=>{voiceVol=e.target.value/100;localStorage.setItem("voiceVol",e.target.value);};
  $("voiceRate").oninput=e=>{voiceRate=e.target.value/100;localStorage.setItem("voiceRate",e.target.value);};
  $("voiceTestBtn").onclick=()=>{ $("speakToggle").checked=true;
    localStorage.setItem("speakToggle","1");
    speak("হ্যালো! আমি তোমার assistant। এখন জোরে আর স্পষ্ট শুনতে পাচ্ছো তো? মুখে বললেই আমি কাজ করবো।", false); };
  if(window.AndroidVoice){
    window.__nativeVoiceInjected=true;
    chrome.style.display="none";
    let nvListening=false;
    const setNv=on=>{ nvListening=on; $("micBtn").classList.toggle("listening",on);
      $("micBtn").textContent=on?"🔴 শুনছি… বলো":"🎙 মুখে বলো — এখানে চাপ দাও"; };
    const startNative=()=>{ try{ window.AndroidVoice.startListening(); }
      catch(e){ status("⚠️ Mic শুরু হয়নি — আবার 🎙 চাপো, বা লিখে বলো।"); } };
    window.__nativeVoiceStatus=(msg,state)=>{ if(msg)status(msg); setNv(state==="listening"); };
    window.__nativeVoicePartial=t=>{ if(t)status("শুনছি: "+t); };
    window.__nativeVoiceResult=t=>{ setNv(false); t=(t||"").trim();
      if(!t){ status("কিছু শুনতে পাইনি — আবার 🎙 চাপো আর বাংলায় বলো।"); return; }
      status("শুনেছি: "+t); askAssistant(t); };
    window.maybeListenAgain=()=>{ if($("convToggle").checked) setTimeout(startNative,400); };
    $("micBtn").onclick=()=>{ if(nvListening){
        try{ window.AndroidVoice.stopListening(); }catch(e){} }
      else startNative(); };
    status("🎙 বোতামে চাপ দিয়ে বাংলায় বলো — app-এর ভিতরেই শুনবো আর মুখে উত্তর দেবো।");
    return;
  }
  if(!SR){
    status("⚠️ এই app-এর ভিতরে mic চলছে না (WebView বাধা)। নিচের “Chrome-এ খোলো” চাপো, সেখানে Allow দিলেই কথা বলা যাবে। লিখেও বলা যাবে।");
    $("micBtn").onclick=()=>status("⚠️ Mic এখানে আটকাচ্ছে — “Chrome-এ খোলো” চাপো, তারপর mic permission Allow দাও।");
    window.maybeListenAgain=()=>{};
    return;
  }
  const rec=new SR(); rec.lang="bn-BD"; rec.interimResults=true; rec.continuous=false;
  let listening=false;
  const ERR={
    "not-allowed":"⚠️ Mic permission দেওয়া হয়নি। Browser-এর ঠিকানা বারের পাশে 🔒/ⓘ চাপো → Permissions → Microphone → Allow করো। App-এর ভিতরে হলে “Chrome-এ খোলো” দিয়ে Chrome-এ Allow দাও।",
    "service-not-allowed":"⚠️ এই app-এ voice service আটকাচ্ছে (WebView)। “Chrome-এ খোলো” চাপো, Chrome-এ mic চলবে।",
    "audio-capture":"⚠️ Mic পাওয়া যাচ্ছে না — অন্য app mic ব্যবহার করছে কিনা দেখো, তারপর আবার চাপো।",
    "network":"⚠️ নেটওয়ার্ক সমস্যায় শোনা যায়নি — internet চালু করে আবার 🎙 চাপো।",
    "no-speech":"কিছু শুনতে পাইনি — আবার 🎙 চাপো আর বাংলায় বলো।",
    "aborted":"শোনা বন্ধ হয়েছে — আবার 🎙 চাপো।"};
  rec.onstart=()=>{ listening=true; $("micBtn").classList.add("listening");
    $("micBtn").textContent="🔴 শুনছি… বলো"; status("🔴 শুনছি… বাংলায় বলো।"); };
  rec.onresult=e=>{
    let interim="", final="";
    for(const r of e.results){ if(r.isFinal) final+=r[0].transcript; else interim+=r[0].transcript; }
    if(interim) status("শুনছি: "+interim);
    if(final.trim()){ status("শুনেছি: "+final.trim()); askAssistant(final.trim()); }
  };
  rec.onerror=e=>{ status(ERR[e.error]||("⚠️ শুনতে সমস্যা ("+e.error+") — আবার 🎙 চাপো, বা লিখে বলো।")); };
  rec.onend=()=>{ listening=false; $("micBtn").classList.remove("listening");
    $("micBtn").textContent="🎙 মুখে বলো — এখানে চাপ দাও"; };
  function startListen(){
    if(listening) return;
    try{ rec.start(); }
    catch(e){ status("⚠️ Mic শুরু হয়নি — একটু পরে আবার 🎙 চাপো। App-এ আটকালে Chrome-এ খোলো।"); }
  }
  window.maybeListenAgain=()=>{
    if($("convToggle").checked) setTimeout(startListen, 400); };
  $("micBtn").onclick=async()=>{
    if(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia){
      try{ const st=await navigator.mediaDevices.getUserMedia({audio:true});
        st.getTracks().forEach(t=>t.stop()); }
      catch(e){ status(ERR["not-allowed"]); return; }
    }
    startListen();
  };
})();
bubble("আসসালামু আলাইকুম! 🎙 চাপ দিয়ে মুখে বলো, আমি কাজ করবো।","bot");

/* ---------- শুরু ---------- */
registerSW();
wakeServer();
load().catch(e=>{ $("aiBadge").textContent="সমস্যা: "+e.message;
  toast("⚠ Server থেকে তথ্য আসেনি: "+e.message+" — একটু পরে refresh করো"); });
