"use strict";
const $ = id => document.getElementById(id);
let D = null, cur = null, sceneIdx = 0, selStyle = null;
let undoStack = [], redoStack = [], playTimer = null;
const ICON_GLYPH = {bolt:"⚡",gift:"🎁",shield:"🛡",cart:"🛒",phone:"📱",star:"★",check:"✔",bell:"🔔",heart:"❤",play:"▶"};

function toast(msg){ const t=$("toast"); t.textContent=msg; t.classList.add("show");
  setTimeout(()=>t.classList.remove("show"),2600); }
async function api(path, method="GET", body){
  const r = await fetch(path,{method,headers:{"Content-Type":"application/json"},
    body: body?JSON.stringify(body):undefined});
  const d = await r.json().catch(()=>({}));
  if(!r.ok) throw new Error(d.error||"সমস্যা হয়েছে");
  return d;
}
function fillSelect(el, items, val){ el.innerHTML = items.map(x=>
  `<option ${x===val?"selected":""}>${x}</option>`).join(""); }
function esc(s){ return String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }

/* ---------- drag-drop (মানুষ টানবে, agent API দিয়েও সাজাতে পারবে) ---------- */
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
async function saveSettings(patch){ try{ await api("/api/settings","POST",patch); }catch(e){} }

/* ---------- load ---------- */
async function load(){
  D = await api("/api/bootstrap");
  $("appName").textContent = D.app;
  const ready = D.providers.filter(p=>p.key_set).map(p=>p.name);
  $("aiBadge").textContent = ready.length ? "🟢 "+ready.length+" AI" : "🟡 template";
  fillSelect($("vtype"),D.video_types); fillSelect($("trVtype"),D.video_types);
  fillSelect($("size"),D.sizes,"9:16"); fillSelect($("emotion"),D.emotions);
  fillSelect($("trEmotion"),D.emotions);
  selStyle = "auto";
  if($("fixedVoice")){ $("fixedVoice").value=(D.settings&&D.settings.fixed_voice)||"gemini";
    $("fixedVoice").onchange=e=>{ saveSettings({fixed_voice:e.target.value});
      toast("নির্দিষ্ট voice বসেছে: "+e.target.value); }; }
  renderStyles(); renderProjects(); renderTriggers(); renderQueue(); renderProviders(); renderVoice(); renderPublish(); renderInstructions();
  if(D.projects.length) openProject(D.projects[0], false);
}
function showTab(name){
  document.querySelectorAll(".tabpage").forEach(pg=>pg.hidden = pg.dataset.page!==name);
  document.querySelectorAll("#tabs button").forEach(b=>b.classList.toggle("sel", b.dataset.tab===name));
  window.scrollTo({top:0, behavior:"smooth"});
}
document.querySelectorAll("#tabs button").forEach(b=>b.onclick=()=>showTab(b.dataset.tab));
function renderPublish(){
  const el=$("publishList"); if(!el) return;
  const q=D.publish_queue||[];
  el.innerHTML = q.length ? "" : '<p class="muted">Queue খালি।</p>';
  q.forEach(x=>{
    const d=document.createElement("div"); d.className="queue-item";
    d.innerHTML=`<span><b>${esc(x.publish_at)}</b> ${esc(x.topic)}<br><span class="muted">${esc(x.status)}${x.note?" · "+esc(x.note):""}</span></span>
      <button data-a="del" class="danger">বাদ</button>`;
    d.querySelector('[data-a=del]').onclick=async()=>{await api(`/api/publish_queue/${x.id}`,"DELETE");load();};
    el.appendChild(d);
  });
}
$("approveBatchBtn").onclick=async()=>{
  const times=[$("pubTime1").value,$("pubTime2").value].filter(Boolean);
  const out=await api("/api/publish/approve-batch","POST",{times,platform:"both"});
  toast(out.approved.length?`✅ ${out.approved.length}টা approve হয়ে queue-তে`:"সব আগেই queue-তে আছে");
  speak(out.note, false); load();
};
function renderStyles(){
  const g=$("styleGrid"); g.innerHTML="";
  D.styles.forEach(s=>{
    const d=document.createElement("div");
    d.className="style-card"+(s.id===selStyle?" sel":""); d.dataset.key=s.id;
    d.style.background=`linear-gradient(150deg,${s.bg},${s.bg2})`; d.style.color=s.text;
    d.innerHTML=`<b>${esc(s.name)}</b><span>${esc(s.category)} · ${esc(s.anim)}</span><br><i class="dot" style="background:${s.accent}"></i> <small>${esc(s.preview_text||"")}</small>`;
    g.appendChild(d);
  });
  

}
function renderProjects(){
  const el=$("projectList");
  el.innerHTML = D.projects.length ? "" : '<p class="muted">এখনো কোনো প্রজেক্ট নেই। উপরে বিষয় লিখে প্রথম ভিডিও বানান।</p>';
  D.projects.forEach(p=>{
    const d=document.createElement("div"); d.className="project";
    d.innerHTML=`<b>${esc(p.topic)}</b><span class="muted">${p.kind==="cartoon"?"কার্টুন":"মোশন"} · ${esc(p.size)} · ${p.scenes.length} scene · ধাপ: ${esc(p.stage)}<br>AI: ${esc(p.ai_used)} · ${esc(p.created)}</span>
      <div class="row btns"><button data-a="open">খুলুন</button><button data-a="dup">কপি</button><button data-a="del" class="danger">মুছুন</button></div>`;
    d.querySelector('[data-a=open]').onclick=()=>openProject(p,true);
    d.querySelector('[data-a=dup]').onclick=async()=>{await api(`/api/projects/${p.id}/duplicate`,"POST",{});toast("কপি হয়েছে");load();};
    d.querySelector('[data-a=del]').onclick=async()=>{if(confirm("প্রজেক্ট মুছে ফেলবেন?")){
      await api(`/api/projects/${p.id}`,"DELETE"); if(cur&&cur.id===p.id)cur=null; toast("মুছে গেছে"); load();}};
    el.appendChild(d);
  });
}
function renderTriggers(){
  const el=$("triggerList");
  el.innerHTML = D.triggers.length ? "" : '<p class="muted">কোনো trigger নেই। যেমন সকাল ৯টা, দুপুর ১টা, বিকেল ৫টা, রাত ৯টা — এভাবে যোগ করুন।</p>';
  D.triggers.forEach(t=>{
    const d=document.createElement("div"); d.className="trigger";
    d.innerHTML=`<b>${esc(t.time)}</b><span>${esc(t.topic||"auto বিষয়")} · ${t.kind==="cartoon"?"কার্টুন":"মোশন"} · ${esc(t.video_type)} · ${esc(t.emotion)} · ${t.count}টা</span>
      <button data-a="run">এখনই চালাও</button><button data-a="del" class="danger">মুছুন</button>`;
    d.querySelector('[data-a=run]').onclick=async()=>{toast("ভিডিও তৈরি হচ্ছে…");
      await api(`/api/triggers/${t.id}/run`,"POST",{}); toast("queue-তে জমেছে, OK-এর জন্য অপেক্ষা"); load();};
    d.querySelector('[data-a=del]').onclick=async()=>{await api(`/api/triggers/${t.id}`,"DELETE");load();};
    el.appendChild(d);
  });
}
function renderQueue(){
  const el=$("queueList");
  el.innerHTML = D.queue.length ? "" : '<p class="muted">Queue খালি।</p>';
  D.queue.forEach(q=>{
    const d=document.createElement("div"); d.className="queue-item";
    d.innerHTML=`<span><b>${esc(q.topic)}</b><br><span class="muted">${esc(q.kind)} · ${esc(q.status)} · ${esc(q.created)}</span></span>
      ${q.kind==="ai-retry"?'<button data-a="retry">AI আবার চেষ্টা</button>':""}
      <button data-a="del" class="danger">বাদ দিন</button>`;
    const r=d.querySelector('[data-a=retry]');
    if(r) r.onclick=async()=>{const out=await api(`/api/projects/${q.project_id}/ai-retry`,"POST",{});
      toast(out.fallback?"AI এখনো পাওয়া যায়নি, draft আগেরটাই আছে":"AI দিয়ে নতুন scene হয়েছে"); load();};
    d.querySelector('[data-a=del]').onclick=async()=>{await api(`/api/queue/${q.id}`,"DELETE");load();};
    el.appendChild(d);
  });
}
function renderProviders(){
  const el=$("providerList"); el.innerHTML="";
  D.providers.forEach(p=>{
    const d=document.createElement("div"); d.className="provider"; d.dataset.key=p.id;
    d.innerHTML=`<span class="handle">⠿</span><b>${esc(p.name)}</b>
      <span class="${p.key_set?"ok":"no"}">${p.key_set?"✅ key আছে, চালু":"key নেই — key এলে চালু হবে"}</span>`;
    el.appendChild(d);
  });
  makeDraggable(el,".provider",async order=>{
    const out=await saveSettings({provider_order:order}); toast("AI ক্রম বদলেছে");});
}

/* ---------- create ---------- */
$("createBtn").onclick = async ()=>{
  const topic=$("topic").value.trim();
  if(!topic){ toast("আগে বিষয় লিখুন"); return; }
  const steps=["বিষয় বুঝছি…","AI script লিখছে…","Scene ভাগ করছি…","Editor-এ সাজাচ্ছি…"];
  let i=0; $("progress").textContent=steps[0];
  const iv=setInterval(()=>{i=Math.min(i+1,steps.length-1);$("progress").textContent=steps[i];},900);
  try{
    const p=await api("/api/projects","POST",{topic,kind:$("kind").value,video_type:$("vtype").value,
      size:$("size").value,style:"auto",emotion:$("emotion").value,seconds:+$("seconds").value});
    clearInterval(iv);
    $("progress").textContent = p.ai_used==="template-fallback"
      ? "AI key/limit না থাকায় template দিয়ে draft হয়েছে, queue-তে retry রাখা আছে। কাজ থামেনি।"
      : `হয়ে গেছে — ${p.ai_used} AI দিয়ে script+scene তৈরি।`;
    await load(); openProject(p,true);
    showTab("video");
  }catch(e){ clearInterval(iv); $("progress").textContent="সমস্যা: "+e.message; }
};

/* ---------- editor ---------- */
function snapshot(){ if(!cur) return;
  undoStack.push(JSON.stringify(cur)); if(undoStack.length>40)undoStack.shift(); redoStack=[]; }
let saveTimer=null;
function save(){
  if(!cur) return;
  clearTimeout(saveTimer);
  saveTimer=setTimeout(async()=>{ try{ const out=await api(`/api/projects/${cur.id}`,"PUT",cur);
      if(out&&out.scenes){ cur.scenes=out.scenes; cur.voice_direction=out.voice_direction;
        cur.script=out.script; renderEditor(); } }catch(e){} },350);
}
function changed(){ snapshot(); renderEditor(); save(); }
function openProject(p, scroll){
  cur=JSON.parse(JSON.stringify(p)); sceneIdx=0; undoStack=[]; redoStack=[];
  $("editorEmpty").hidden=true; $("editorBody").hidden=false;
  fillSelect($("edSize"),D.sizes,cur.size);
  fillSelect($("edVoice"),D.voices,cur.voice);
  $("edVoiceStyle").innerHTML=(D.voice_styles||[]).map(v=>
    `<option value="${esc(v.id)}" ${v.id===(cur.voice_style||"auto")?"selected":""}>${esc(v.label)}</option>`).join("");
  fillSelect($("edMusic"),D.musics,cur.music);
  fillSelect($("scLayout"),D.layouts); fillSelect($("scIcon"),D.icons);
  fillSelect($("scEmotion"),D.emotions);
  renderEditor();
  if(scroll) showTab("video");
}
function styleOf(id){ return [...D.styles,...(D.custom_styles||[])].find(s=>s.id===id)||D.styles[0]; }
function renderEditor(){
  if(!cur) return;
  $("edStyleName").value=styleOf(cur.style).name+" ("+(cur.style_reason||"AI বেছেছে")+")"; $("edSize").value=cur.size;
  $("cBg").value=cur.colors.bg; $("cText").value=cur.colors.text; $("cAccent").value=cur.colors.accent;
  $("edVoice").value=cur.voice; $("edMusic").value=cur.music; $("edMusicVol").value=cur.music_volume;
  $("logoText").value=cur.logo.text||""; $("logoCorner").value=cur.logo.corner||"top-right";
  $("edScript").value=cur.script||""; $("stage").value=cur.stage;
  const list=$("sceneList"); list.innerHTML="";
  cur.scenes.forEach((s,i)=>{
    const d=document.createElement("div");
    d.className="scene-card"+(i===sceneIdx?" sel":"");
    d.innerHTML=`<b>${i+1}. ${esc(s.title)}</b> <small>${s.seconds} সেকেন্ড · ${esc(s.emotion)}</small><br><small>${esc(s.sub)}</small>`;
    d.onclick=()=>{sceneIdx=i;renderEditor();};
    list.appendChild(d);
  });
  const s=cur.scenes[sceneIdx]; if(!s) return;
  $("scKicker").value=s.kicker||""; $("scTitle").value=s.title; $("scSub").value=s.sub||"";
  $("scVoice").value=s.voice_line||""; $("scSeconds").value=s.seconds;
  const vd=s.voice_direction;
  $("scDirection").textContent=vd?`🎙 ${vd.style_label} · ${vd.emotion} · গতি ${vd.rate} · বিরতি ${vd.pause_after}s`+
    (vd.emphasis&&vd.emphasis.length?` · জোর: ${vd.emphasis.join(", ")}`:"")+
    (vd.pronunciation&&vd.pronunciation.length?` · উচ্চারণ: ${vd.pronunciation.join(", ")}`:""):"";
  $("scLayout").value=s.layout; $("scIcon").value=s.icon; $("scEmotion").value=s.emotion;
  renderPreview(s);
  const total=cur.scenes.reduce((a,x)=>a+ +x.seconds,0);
  $("pvMeta").textContent=`মোট ${total.toFixed(1)} সেকেন্ড · ${cur.scenes.length} scene · ${cur.size} · AI: ${cur.ai_used}`;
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

$("edSize").onchange=e=>{snapshot();cur.size=e.target.value;renderEditor();save();};
[["cBg","bg"],["cText","text"],["cAccent","accent"]].forEach(([id,k])=>{
  $(id).oninput=e=>{cur.colors[k]=e.target.value;renderPreview(cur.scenes[sceneIdx]);save();};});
$("edVoice").onchange=e=>{snapshot();cur.voice=e.target.value;save();toast("Voice বদলেছে");};
$("edVoiceStyle").onchange=e=>{snapshot();cur.voice_style=e.target.value;save();
  toast("Voice style বদলেছে — direction নতুন করে বসবে");};
$("edMusic").onchange=e=>{snapshot();cur.music=e.target.value;save();toast("Music বদলেছে");};
$("edMusicVol").oninput=e=>{cur.music_volume=+e.target.value;save();};
$("logoText").oninput=e=>{cur.logo.text=e.target.value;renderPreview(cur.scenes[sceneIdx]);save();};
$("logoCorner").onchange=e=>{snapshot();cur.logo.corner=e.target.value;renderEditor();save();};
$("logoFile").onchange=e=>{ const f=e.target.files[0]; if(!f)return;
  const r=new FileReader(); r.onload=()=>{snapshot();cur.logo.image=r.result;renderEditor();save();};
  r.readAsDataURL(f); };
$("edScript").oninput=e=>{cur.script=e.target.value;save();};
$("stage").onchange=e=>{snapshot();cur.stage=e.target.value;save();
  toast(cur.stage==="final_ok"?"Final OK দেওয়া হয়েছে":"ধাপ বদলেছে, OK বাকি");};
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
$("renderBtn").onclick=async()=>{ if(!cur)return;
  await api(`/api/projects/${cur.id}/queue-render`,"POST",{run:true});
  toast("Render চলছে… Queue-তে অগ্রগতি দেখুন"); load(); };
$("audioBtn").onclick=async()=>{ if(!cur)return; toast("Voice+music বানাচ্ছি…");
  const a=await api(`/api/projects/${cur.id}/audio`,"POST",{});
  toast(`Voice+music তৈরি (${a.seconds} সেকেন্ড, auto-duckসহ)`); };
$("mp4Btn").onclick=()=>{ if(cur) location.href=`/api/projects/${cur.id}/mp4`; };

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
        toast("Reference বদলেছে"); load(); }catch(e){ toast(e.message); } };
      r.readAsDataURL(f); };});
  $("masterSample").onchange=e=>{ const f=e.target.files[0]; if(!f)return;
    toast("Sample নিচ্ছি, emotion ভাগ করছি…"); const r=new FileReader();
    r.onload=async()=>{ try{ const out=await api("/api/clone-samples/master","POST",
      {filename:f.name,data_base64:String(r.result).split(",")[1]});
      toast(out.manifest&&out.manifest.split_done?"✅ ৮টা emotion reference তৈরি":"Sample save হয়েছে — অবস্থা দেখো");
      speak(out.clone?out.clone.note:"", false); load();
    }catch(err){ toast(err.message); } };
    r.readAsDataURL(f); };
  $("cloneDelete").onclick=async()=>{ if(!confirm("Sample মুছে ফেলবে? Clone reference সব যাবে।"))return;
    await api("/api/clone-samples/master","DELETE"); toast("Sample মোছা হয়েছে"); load(); };
  $("voiceInfo").innerHTML=(D.voice_profiles||[]).map(v=>
    `<div>🎙 <b>${esc(v.name)}</b> <span class="muted">${esc(v.route)}${v.note?" · "+esc(v.note):""}</span></div>`).join("")+
    (D.voice_styles||[]).map(v=>`<div>🎚 <b>${esc(v.label)}</b> <span class="muted">${esc(v.desc)}</span></div>`).join("");
  $("musicList").innerHTML=(D.music_tracks||[]).filter(m=>m.id!=="none").map(m=>
    `<div class="queue-item"><span>🎵 <b>${esc(m.name)}</b> <span class="muted">${esc(m.mood)} · ${m.bpm} BPM · ${esc(m.license)}</span></span></div>`).join("");
  $("charList").innerHTML=(D.characters||[]).map(ch=>
    `<figure><img alt="${esc(ch.name)}" src="/api/characters/${ch.id}.svg"><figcaption>${esc(ch.name)}</figcaption></figure>`).join("");
}

/* ---------- triggers ---------- */
$("addTriggerBtn").onclick=async()=>{
  try{
    await api("/api/triggers","POST",{time:$("trTime").value,topic:$("trTopic").value,
      kind:$("trKind").value,video_type:$("trVtype").value,style:"auto",
      emotion:$("trEmotion").value,count:+$("trCount").value});
    toast("Time যোগ হয়েছে"); load();
  }catch(e){ toast(e.message); }
};

load().catch(e=>{ $("aiBadge").textContent="সমস্যা: "+e.message; });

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
let voiceVol=+(localStorage.getItem("voiceVol")||100)/100;
let voiceRate=+(localStorage.getItem("voiceRate")||100)/100;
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
  if(!$("speakToggle").checked){ if(thenListen) maybeListenAgain(); return; }
  // ১) server voice (Gemini TTS -> Google free), জোরে normalize করা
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
    if(dta.client_action==="speak_off") $("speakToggle").checked=false;
    if(dta.client_action==="speak_on") $("speakToggle").checked=true;
    await load();
    if(dta.tab) showTab(dta.tab);
    if(dta.project_id){ const pr=(D.projects||[]).find(x=>x.id===dta.project_id);
      if(pr){ showTab("video"); openProject(pr,false); } }
  }catch(e){ bubble("সমস্যা: "+e.message,"bot"); }
}
$("chatSend").onclick=()=>{ const v=$("chatInput").value.trim(); if(!v)return;
  $("chatInput").value=""; askAssistant(v); };
$("chatInput").addEventListener("keydown",e=>{ if(e.key==="Enter") $("chatSend").click(); });
document.querySelectorAll("[data-q]").forEach(b=>b.onclick=()=>askAssistant(b.dataset.q));
(function voice(){
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  const status=m=>{ $("voiceStatus").textContent=m; };
  // Chrome-এ খোলার link (WebView mic আটকালে)
  const chrome=$("chromeLink");
  chrome.href=/Android/i.test(navigator.userAgent)
    ? `intent://${location.host}/#Intent;scheme=https;package=com.android.chrome;end`
    : location.href;
  $("voiceVolume").value=voiceVol*100; $("voiceRate").value=voiceRate*100;
  $("voiceVolume").oninput=e=>{voiceVol=e.target.value/100;localStorage.setItem("voiceVol",e.target.value);};
  $("voiceRate").oninput=e=>{voiceRate=e.target.value/100;localStorage.setItem("voiceRate",e.target.value);};
  $("voiceTestBtn").onclick=()=>{ $("speakToggle").checked=true;
    speak("হ্যালো! আমি তোমার assistant। এখন জোরে আর স্পষ্ট শুনতে পাচ্ছো তো? মুখে বললেই আমি কাজ করবো।", false); };
  if(window.AndroidVoice){
    // Android app-এর ভিতরে: native SpeechRecognizer/TTS-ই primary,
    // Web Speech fallback এখানে লাগবে না, Chrome-এ যাওয়ার দরকার নেই।
    window.__nativeVoiceInjected=true;  // APK injection আর double-wire করবে না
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
    // আগে mic permission যাচাই, যাতে error বাংলায় পরিষ্কার বোঝা যায়
    if(navigator.mediaDevices&&navigator.mediaDevices.getUserMedia){
      try{ const st=await navigator.mediaDevices.getUserMedia({audio:true});
        st.getTracks().forEach(t=>t.stop()); }
      catch(e){ status(ERR["not-allowed"]); return; }
    }
    startListen();
  };
})();
bubble("আসসালামু আলাইকুম! 🎙 চাপ দিয়ে মুখে বলো, আমি কাজ করবো।","bot");

/* ---------- v10 instruction editor (Settings-এ, home পরিষ্কার) ---------- */
function renderInstructions(){
  const sel=$("instrStage"); if(!sel||!D.instructions) return;
  sel.innerHTML=D.instructions.map(x=>`<option value="${x.id}">${esc(x.title)}${x.edited?" (বদলানো)":""}</option>`).join("");
  const show=()=>{ const st=D.instructions.find(x=>x.id===sel.value);
    if(st) $("instrRules").value=st.rules.join("\n"); };
  sel.onchange=show; show();
  const ul=$("instrCustom");
  ul.innerHTML=(D.custom_instructions||[]).map(c=>
    `<li>${esc(c.text)} <span class="muted">[${esc(c.stage)}]</span> <button data-del="${c.id}" class="danger">বাদ</button></li>`).join("");
  ul.querySelectorAll("[data-del]").forEach(b=>b.onclick=async()=>{
    await api(`/api/instructions/custom/${b.dataset.del}`,"DELETE"); toast("বাদ দেওয়া হয়েছে"); load(); });
}
$("instrSave").onclick=async()=>{
  const rules=$("instrRules").value.split("\n").map(x=>x.trim()).filter(Boolean);
  await api(`/api/instructions/${$("instrStage").value}`,"POST",{rules});
  toast("✅ নিয়ম save হয়েছে — AI-রা এখন এটাই মানবে"); load(); };
$("instrReset").onclick=async()=>{
  await api(`/api/instructions/${$("instrStage").value}`,"POST",{reset:true});
  toast("↩ আগের নিয়ম ফিরেছে"); load(); };
$("instrAdd").onclick=async()=>{
  const text=$("instrNew").value.trim(); if(!text) return toast("আগে লেখো");
  await api("/api/instructions/custom","POST",{text,stage:$("instrStage").value});
  $("instrNew").value=""; toast("✅ Instruction যোগ হয়েছে"); load(); };
