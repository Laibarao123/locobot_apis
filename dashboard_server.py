


"""
Locabot Dashboard Server  —  v2.0  (Admin Edition)
===================================================
Run:   python dashboard_server.py

URLs:
  Home      →  http://<IP>:5050
  Admin     →  http://<IP>:5050/admin          (password: admin123)
  Official  →  http://<IP>:5050/dashboard/<n>
"""

from flask import Flask, request, jsonify, render_template_string, redirect, session
import uuid, time, os, threading, json

app = Flask(__name__)
app.secret_key = "locabot_secret_2024"

# ── Config ────────────────────────────────────────────────────────────────────
ADMIN_PASSWORD  = "admin123"          # Change this!
OFFICIALS_FILE  = "officials.json"
VISITS_LOCK     = threading.Lock()
OFFICIALS_LOCK  = threading.Lock()
VISITS          = {}

# ── Officials persistence ─────────────────────────────────────────────────────
def load_officials():
    if os.path.exists(OFFICIALS_FILE):
        with open(OFFICIALS_FILE) as f:
            return json.load(f)
    return _load_from_reception()

def save_officials(officials):
    with open(OFFICIALS_FILE, "w") as f:
        json.dump(officials, f, indent=2)
    _patch_reception_staff(officials)

def _load_from_reception():
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "locabot", os.path.join(os.path.dirname(__file__), "locabot_reception.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return {n: {"email": i.get("email",""), "phone": i.get("phone","")}
                for n, i in mod.STAFF_DIRECTORY.items()}
    except Exception:
        return {
            "Alice Johnson":  {"email": "alice@company.com",  "phone": "+1-555-0101"},
            "Bob Smith":      {"email": "bob@company.com",    "phone": "+1-555-0102"},
            "Carol Williams": {"email": "carol@company.com",  "phone": "+1-555-0103"},
        }

def _patch_reception_staff(officials):
    path = os.path.join(os.path.dirname(__file__), "locabot_reception.py")
    if not os.path.exists(path):
        return
    try:
        with open(path) as f:
            content = f.read()
        lines = ["STAFF_DIRECTORY = {\n"]
        for name, info in officials.items():
            lines.append(f'    "{name}": {{"email": "{info["email"]}", "phone": "{info["phone"]}"}},\n')
        lines.append("}")
        import re
        new_content = re.sub(
            r"STAFF_DIRECTORY\s*=\s*\{.*?\}",
            "".join(lines), content, flags=re.DOTALL)
        with open(path, "w") as f:
            f.write(new_content)
        print("[Admin] locabot_reception.py synced.")
    except Exception as e:
        print(f"[Admin] Sync error: {e}")

OFFICIALS = load_officials()

# ══════════════════════════════════════════════════════════════════════════════
#  SHARED CSS
# ══════════════════════════════════════════════════════════════════════════════
BASE_CSS = """
<link href="https://fonts.googleapis.com/css2?family=Syne:wght@400;600;700;800&family=DM+Sans:wght@300;400;500&display=swap" rel="stylesheet"/>
<style>
:root{
  --bg:#090b0f;--surface:#10131a;--surface2:#161b24;
  --border:#1c2130;--border2:#252d3d;
  --accent:#00e5a0;--accent-dim:rgba(0,229,160,.12);
  --accent2:#ff6b35;--warn:#f5c218;--red:#ff4560;--blue:#4da6ff;
  --text:#dde2ee;--muted:#4e5670;--muted2:#7a85a0;
  --radius:12px;--radius-lg:18px;
}
*{margin:0;padding:0;box-sizing:border-box;}
body{background:var(--bg);color:var(--text);font-family:'DM Sans',sans-serif;min-height:100vh;}
a{color:inherit;text-decoration:none;}
body::before{content:'';position:fixed;inset:0;pointer-events:none;
  background-image:linear-gradient(rgba(0,229,160,.025) 1px,transparent 1px),
  linear-gradient(90deg,rgba(0,229,160,.025) 1px,transparent 1px);
  background-size:48px 48px;z-index:0;}
.z1{position:relative;z-index:1;}
.font-display{font-family:'Syne',sans-serif;}
.logo{font-family:'Syne',sans-serif;font-weight:800;font-size:1.6rem;letter-spacing:-.5px;}
.logo span{color:var(--accent);}
.card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-lg);padding:28px;}
.btn{display:inline-flex;align-items:center;gap:8px;border:none;border-radius:var(--radius);
  padding:10px 20px;font-family:'Syne',sans-serif;font-weight:600;font-size:.85rem;
  cursor:pointer;transition:all .18s;letter-spacing:.2px;}
.btn:hover{transform:translateY(-2px);filter:brightness(1.1);}
.btn-primary{background:var(--accent);color:#000;}
.btn-danger{background:rgba(255,69,96,.15);color:var(--red);border:1px solid rgba(255,69,96,.3);}
.btn-ghost{background:transparent;color:var(--muted2);border:1px solid var(--border2);}
.btn-ghost:hover{color:var(--text);}
.btn-warn{background:rgba(245,194,24,.12);color:var(--warn);border:1px solid rgba(245,194,24,.3);}
input,select,textarea{width:100%;background:var(--bg);border:1px solid var(--border2);
  border-radius:var(--radius);color:var(--text);font-family:'DM Sans',sans-serif;
  font-size:.9rem;padding:11px 14px;outline:none;transition:border-color .18s;}
input:focus,select:focus,textarea:focus{border-color:var(--accent);}
select option{background:var(--surface);}
label{display:block;font-size:.76rem;color:var(--muted2);margin-bottom:6px;
  text-transform:uppercase;letter-spacing:.5px;}
.form-group{margin-bottom:14px;}
.badge{display:inline-flex;align-items:center;gap:4px;border-radius:999px;
  padding:3px 10px;font-size:.7rem;font-weight:600;letter-spacing:.4px;text-transform:uppercase;}
.badge-green{background:rgba(0,229,160,.12);color:var(--accent);border:1px solid rgba(0,229,160,.25);}
.badge-red{background:rgba(255,69,96,.12);color:var(--red);border:1px solid rgba(255,69,96,.25);}
.badge-warn{background:rgba(245,194,24,.12);color:var(--warn);border:1px solid rgba(245,194,24,.25);}
.badge-blue{background:rgba(77,166,255,.12);color:var(--blue);border:1px solid rgba(77,166,255,.25);}
.badge-muted{background:rgba(78,86,112,.15);color:var(--muted2);border:1px solid var(--border);}
.tbl{width:100%;border-collapse:collapse;}
.tbl th{text-align:left;padding:10px 14px;font-size:.72rem;color:var(--muted2);
  text-transform:uppercase;letter-spacing:.5px;border-bottom:1px solid var(--border);}
.tbl td{padding:13px 14px;border-bottom:1px solid var(--border);font-size:.86rem;vertical-align:middle;}
.tbl tr:last-child td{border-bottom:none;}
.tbl tr:hover td{background:rgba(255,255,255,.015);}
.dot{width:8px;height:8px;border-radius:50%;background:var(--accent);
  box-shadow:0 0 7px var(--accent);animation:pulse 1.8s ease-in-out infinite;display:inline-block;}
@keyframes pulse{0%,100%{opacity:1;transform:scale(1);}50%{opacity:.4;transform:scale(1.5);}}
.modal-bg{display:none;position:fixed;inset:0;background:rgba(0,0,0,.75);
  backdrop-filter:blur(6px);z-index:100;align-items:center;justify-content:center;}
.modal-bg.open{display:flex;}
.modal{background:var(--surface);border:1px solid var(--border2);border-radius:var(--radius-lg);
  padding:30px;width:100%;max-width:440px;animation:mIn .22s cubic-bezier(.16,1,.3,1);}
@keyframes mIn{from{opacity:0;transform:scale(.96);}to{opacity:1;transform:scale(1);}}
.modal h3{font-family:'Syne',sans-serif;font-size:1.15rem;font-weight:700;margin-bottom:18px;}
#toast{position:fixed;bottom:26px;left:50%;transform:translateX(-50%) translateY(80px);
  background:var(--accent);color:#000;padding:10px 26px;border-radius:999px;
  font-family:'Syne',sans-serif;font-weight:700;font-size:.86rem;
  transition:transform .3s cubic-bezier(.16,1,.3,1);z-index:999;pointer-events:none;white-space:nowrap;}
#toast.show{transform:translateX(-50%) translateY(0);}
#toast.err{background:var(--red);color:#fff;}
nav{display:flex;align-items:center;gap:0;border-bottom:1px solid var(--border);
  background:var(--surface);padding:0 28px;position:sticky;top:0;z-index:50;}
.nav-logo{padding:16px 0;margin-right:28px;}
.nav-link{padding:18px 14px;font-size:.86rem;color:var(--muted2);
  border-bottom:2px solid transparent;transition:all .18s;cursor:pointer;}
.nav-link:hover{color:var(--text);}
.nav-link.active{color:var(--accent);border-bottom-color:var(--accent);}
.nav-right{margin-left:auto;display:flex;align-items:center;gap:10px;}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:14px;margin-bottom:24px;}
.stat{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-lg);padding:20px 22px;}
.stat-val{font-family:'Syne',sans-serif;font-size:1.9rem;font-weight:800;margin-bottom:3px;}
.stat-lbl{font-size:.76rem;color:var(--muted2);}
.sec-hdr{display:flex;align-items:center;justify-content:space-between;margin-bottom:16px;}
.sec-hdr h2{font-family:'Syne',sans-serif;font-size:1.05rem;font-weight:700;}
.wrap{max-width:1200px;margin:0 auto;padding:28px 22px;}
.live-tag{display:inline-flex;align-items:center;gap:6px;
  background:rgba(0,229,160,.08);border:1px solid rgba(0,229,160,.2);
  border-radius:999px;padding:4px 12px;font-size:.73rem;color:var(--accent);}
.vphoto{width:38px;height:38px;border-radius:8px;object-fit:cover;
  border:1px solid var(--border);background:var(--border);}
.vphoto-ph{width:38px;height:38px;border-radius:8px;background:var(--surface2);
  border:1px solid var(--border);display:flex;align-items:center;justify-content:center;font-size:1.1rem;}
.tab-content{display:none;}.tab-content.active{display:block;}
.resp-bar-wrap{background:var(--bg);border-radius:999px;height:5px;width:100%;overflow:hidden;}
.resp-bar{height:100%;border-radius:999px;background:var(--accent);transition:width .4s;}
.activity-row{display:flex;align-items:flex-start;gap:12px;padding:11px 0;border-bottom:1px solid var(--border);}
.activity-row:last-child{border-bottom:none;}
.adot{width:8px;height:8px;border-radius:50%;flex-shrink:0;margin-top:5px;}
</style>
"""

# ── ADMIN LOGIN ───────────────────────────────────────────────────────────────
ADMIN_LOGIN_HTML = BASE_CSS + """
<title>Locabot Admin Login</title>
<style>body{display:flex;align-items:center;justify-content:center;}</style>
<div class="z1 card" style="width:100%;max-width:380px;">
  <div class="logo" style="font-size:2rem;margin-bottom:6px;">Loca<span>bot</span></div>
  <p style="color:var(--muted2);font-size:.86rem;margin-bottom:28px;">Admin Panel — Restricted</p>
  {% if error %}
  <div style="background:rgba(255,69,96,.1);border:1px solid rgba(255,69,96,.3);color:var(--red);
    border-radius:var(--radius);padding:10px 14px;font-size:.84rem;margin-bottom:14px;">{{ error }}</div>
  {% endif %}
  <form method="POST" action="/admin/login">
    <div class="form-group">
      <label>Password</label>
      <input type="password" name="password" placeholder="Enter admin password" autofocus/>
    </div>
    <button type="submit" class="btn btn-primary" style="width:100%;justify-content:center;padding:13px;">
      Login →
    </button>
  </form>
</div>
<div id="toast"></div>
"""

# ── ADMIN DASHBOARD ───────────────────────────────────────────────────────────
ADMIN_HTML = BASE_CSS + """
<title>Locabot — Admin</title>
<nav class="z1">
  <div class="nav-logo"><div class="logo">Loca<span>bot</span></div></div>
  <span class="nav-link active" onclick="showTab('overview',this)">Overview</span>
  <span class="nav-link" onclick="showTab('officials',this)">Officials</span>
  <span class="nav-link" onclick="showTab('visits',this)">Visit History</span>
  <span class="nav-link" onclick="showTab('activity',this)">Live Activity</span>
  <div class="nav-right">
    <div class="live-tag"><span class="dot"></span> Live</div>
    <a href="/admin/logout" class="btn btn-ghost" style="padding:7px 14px;font-size:.78rem;">Logout</a>
  </div>
</nav>

<div class="wrap z1">

<!-- OVERVIEW -->
<div id="tab-overview" class="tab-content active">
  <div style="margin-bottom:22px;">
    <h1 class="font-display" style="font-size:1.55rem;font-weight:800;margin-bottom:3px;">Admin Dashboard</h1>
    <div style="color:var(--muted2);font-size:.84rem;" id="ov-time"></div>
  </div>
  <div class="stats">
    <div class="stat"><div class="stat-val" id="s-total">—</div><div class="stat-lbl">Visits Today</div></div>
    <div class="stat"><div class="stat-val" style="color:var(--warn)" id="s-pending">—</div><div class="stat-lbl">Pending</div></div>
    <div class="stat"><div class="stat-val" style="color:var(--accent)" id="s-resp">—</div><div class="stat-lbl">Responded</div></div>
    <div class="stat"><div class="stat-val" style="color:var(--blue)" id="s-offs">—</div><div class="stat-lbl">Officials</div></div>
    <div class="stat"><div class="stat-val" style="color:var(--accent2)" id="s-avg">—</div><div class="stat-lbl">Avg Response</div></div>
  </div>
  <div class="card" style="margin-bottom:18px;">
    <div class="sec-hdr"><h2>Response Rate by Official</h2></div>
    <div id="resp-rate"></div>
  </div>
  <div class="card">
    <div class="sec-hdr">
      <h2>Recent Visits</h2>
      <button class="btn btn-ghost" style="padding:6px 12px;font-size:.76rem;"
        onclick="showTab('visits',null)">View All</button>
    </div>
    <table class="tbl"><thead><tr>
      <th>Visitor</th><th>Official</th><th>Time</th><th>Status</th><th>Response</th>
    </tr></thead><tbody id="recent-body"></tbody></table>
  </div>
</div>

<!-- OFFICIALS -->
<div id="tab-officials" class="tab-content">
  <div class="sec-hdr" style="margin-bottom:22px;">
    <div>
      <h1 class="font-display" style="font-size:1.4rem;font-weight:800;margin-bottom:3px;">Officials</h1>
      <div style="color:var(--muted2);font-size:.83rem;">Manage staff members — changes sync to robot automatically</div>
    </div>
    <button class="btn btn-primary" onclick="openAdd()">+ Add Official</button>
  </div>
  <div class="card"><div id="officials-list"></div></div>
</div>

<!-- VISITS HISTORY -->
<div id="tab-visits" class="tab-content">
  <div class="sec-hdr" style="margin-bottom:18px;">
    <div>
      <h1 class="font-display" style="font-size:1.4rem;font-weight:800;margin-bottom:3px;">Visit History</h1>
      <div style="color:var(--muted2);font-size:.83rem;">All visitor records</div>
    </div>
    <div style="display:flex;gap:8px;">
      <select id="f-official" onchange="renderVisits()" style="width:190px;">
        <option value="">All Officials</option>
      </select>
      <select id="f-status" onchange="renderVisits()" style="width:150px;">
        <option value="">All Status</option>
        <option value="responded">Responded</option>
        <option value="pending">Pending</option>
      </select>
    </div>
  </div>
  <div class="card" style="padding:0;overflow:hidden;">
    <table class="tbl"><thead><tr>
      <th style="padding-left:20px;">Visitor</th>
      <th>Official</th><th>Arrived</th><th>Status</th><th>Response</th><th>Resp. Time</th>
    </tr></thead><tbody id="visits-body"></tbody></table>
  </div>
</div>

<!-- LIVE ACTIVITY -->
<div id="tab-activity" class="tab-content">
  <div class="sec-hdr" style="margin-bottom:18px;">
    <div>
      <h1 class="font-display" style="font-size:1.4rem;font-weight:800;margin-bottom:3px;">Live Activity</h1>
      <div style="color:var(--muted2);font-size:.83rem;">Real-time events from the reception bot</div>
    </div>
    <div class="live-tag"><span class="dot"></span> Streaming</div>
  </div>
  <div class="card" style="max-height:580px;overflow-y:auto;" id="activity-feed">
    <div style="color:var(--muted2);text-align:center;padding:40px;font-size:.85rem;">Waiting for activity…</div>
  </div>
</div>

</div><!-- /wrap -->

<!-- ADD/EDIT MODAL -->
<div class="modal-bg" id="add-modal">
  <div class="modal">
    <h3 id="modal-title">Add New Official</h3>
    <input type="hidden" id="orig-name"/>
    <div class="form-group"><label>Full Name</label>
      <input id="m-name" placeholder="e.g. John Smith"/></div>
    <div class="form-group"><label>Email</label>
      <input id="m-email" type="email" placeholder="john@company.com"/></div>
    <div class="form-group"><label>Phone</label>
      <input id="m-phone" placeholder="+1-555-0100"/></div>
    <div style="display:flex;gap:8px;margin-top:6px;">
      <button class="btn btn-primary" style="flex:1;justify-content:center;" onclick="saveOfficial()">Save</button>
      <button class="btn btn-ghost"   style="flex:1;justify-content:center;" onclick="closeModal()">Cancel</button>
    </div>
  </div>
</div>

<div id="toast"></div>
<script>
let allVisits={}, allOfficials={};
const POLL=4000;

function showTab(name,el){
  document.querySelectorAll('.tab-content').forEach(t=>t.classList.remove('active'));
  document.querySelectorAll('.nav-link').forEach(l=>l.classList.remove('active'));
  document.getElementById('tab-'+name).classList.add('active');
  if(el) el.classList.add('active');
}
function toast(msg,err=false){
  const t=document.getElementById('toast');
  t.textContent=msg; t.className=err?'err':'';
  t.classList.add('show'); setTimeout(()=>t.classList.remove('show'),3200);
}
function ago(ts){
  const d=Math.floor(Date.now()/1000-ts);
  if(d<60) return d+'s ago';
  if(d<3600) return Math.floor(d/60)+'m ago';
  if(d<86400) return Math.floor(d/3600)+'h ago';
  return new Date(ts*1000).toLocaleDateString();
}
function fdt(ts){return new Date(ts*1000).toLocaleString([],{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});}
function fDur(s){if(!s||s<0)return '—';if(s<60)return Math.round(s)+'s';return Math.floor(s/60)+'m '+Math.round(s)%60+'s';}
function sbadge(v){
  if(!v.responded) return '<span class="badge badge-warn">Pending</span>';
  const m={coming:'<span class="badge badge-green">Coming</span>',
    busy:'<span class="badge badge-blue">Busy</span>',
    message:'<span class="badge badge-blue">Messaged</span>',
    redirect:'<span class="badge badge-warn">Redirected</span>'};
  return m[v.response_action]||'<span class="badge badge-muted">Done</span>';
}
function photo(v){
  if(v.photo_b64&&v.photo_b64.length>50)
    return `<img class="vphoto" src="data:image/jpeg;base64,${v.photo_b64}"/>`;
  return `<div class="vphoto-ph">👤</div>`;
}

async function fetchAll(){
  try{
    const [vr,or]=await Promise.all([fetch('/admin/api/visits'),fetch('/admin/api/officials')]);
    const vd=await vr.json(), od=await or.json();
    allVisits=vd.visits||[]; allOfficials=od.officials||{};
    updateUI();
  }catch(e){console.error(e);}
  setTimeout(fetchAll,POLL);
}

function updateUI(){
  updateStats(); updateRespRate(); updateRecent();
  renderVisits(); renderOfficials(); renderActivity();
  document.getElementById('ov-time').textContent='Updated '+new Date().toLocaleTimeString();
}

function updateStats(){
  const day=Date.now()/1000-86400;
  const tv=allVisits.filter(v=>v.timestamp>day);
  const rp=tv.filter(v=>v.responded), pn=tv.filter(v=>!v.responded);
  const times=rp.filter(v=>v.response_time_sec).map(v=>v.response_time_sec);
  const avg=times.length?times.reduce((a,b)=>a+b,0)/times.length:null;
  document.getElementById('s-total').textContent=tv.length;
  document.getElementById('s-pending').textContent=pn.length;
  document.getElementById('s-resp').textContent=rp.length;
  document.getElementById('s-offs').textContent=Object.keys(allOfficials).length;
  document.getElementById('s-avg').textContent=avg?fDur(avg):'—';
}

function updateRespRate(){
  const el=document.getElementById('resp-rate');
  const by={};
  allVisits.forEach(v=>{
    if(!by[v.official_name]) by[v.official_name]={t:0,r:0};
    by[v.official_name].t++; if(v.responded) by[v.official_name].r++;
  });
  if(!Object.keys(by).length){el.innerHTML='<div style="color:var(--muted2);font-size:.84rem;padding:8px 0;">No visit data yet.</div>';return;}
  el.innerHTML=Object.entries(by).map(([n,d])=>{
    const p=d.t?Math.round(d.r/d.t*100):0;
    const c=p>=80?'var(--accent)':p>=50?'var(--warn)':'var(--red)';
    return `<div style="display:flex;align-items:center;gap:12px;padding:9px 0;border-bottom:1px solid var(--border);">
      <div style="width:150px;font-size:.86rem;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${n}</div>
      <div style="flex:1;"><div class="resp-bar-wrap"><div class="resp-bar" style="width:${p}%;background:${c};"></div></div></div>
      <div style="width:90px;text-align:right;font-size:.8rem;color:${c};">${p}% (${d.r}/${d.t})</div>
    </div>`;
  }).join('');
}

function updateRecent(){
  const tb=document.getElementById('recent-body');
  const list=[...allVisits].sort((a,b)=>b.timestamp-a.timestamp).slice(0,8);
  if(!list.length){tb.innerHTML='<tr><td colspan="5" style="color:var(--muted2);padding:14px;">No visits yet.</td></tr>';return;}
  tb.innerHTML=list.map(v=>`<tr>
    <td><div style="display:flex;align-items:center;gap:10px;">${photo(v)}<span>${v.visitor_name}</span></div></td>
    <td>${v.official_name}</td>
    <td style="color:var(--muted2);font-size:.8rem;">${ago(v.timestamp)}</td>
    <td>${sbadge(v)}</td>
    <td style="color:var(--muted2);font-size:.8rem;">${v.response_summary||'—'}</td>
  </tr>`).join('');
}

function renderVisits(){
  const fo=document.getElementById('f-official')?.value||'';
  const fs=document.getElementById('f-status')?.value||'';
  let list=[...allVisits].sort((a,b)=>b.timestamp-a.timestamp);
  if(fo) list=list.filter(v=>v.official_name===fo);
  if(fs==='responded') list=list.filter(v=>v.responded);
  if(fs==='pending')   list=list.filter(v=>!v.responded);
  // update filter dropdown
  const sel=document.getElementById('f-official');
  if(sel){
    const existing=Array.from(sel.options).map(o=>o.value);
    Object.keys(allOfficials).forEach(n=>{
      if(!existing.includes(n)){const o=document.createElement('option');o.value=n;o.textContent=n;sel.appendChild(o);}
    });
  }
  const tb=document.getElementById('visits-body');
  if(!list.length){tb.innerHTML='<tr><td colspan="6" style="color:var(--muted2);padding:18px;">No records found.</td></tr>';return;}
  tb.innerHTML=list.map(v=>`<tr>
    <td style="padding-left:20px;"><div style="display:flex;align-items:center;gap:10px;">${photo(v)}<span>${v.visitor_name}</span></div></td>
    <td>${v.official_name}</td>
    <td style="color:var(--muted2);font-size:.8rem;">${fdt(v.timestamp)}</td>
    <td>${sbadge(v)}</td>
    <td style="font-size:.8rem;color:var(--muted2);">${v.response_summary||'—'}</td>
    <td style="font-size:.8rem;color:var(--muted2);">${fDur(v.response_time_sec)}</td>
  </tr>`).join('');
}

function renderOfficials(){
  const el=document.getElementById('officials-list');
  const names=Object.keys(allOfficials);
  if(!names.length){el.innerHTML='<div style="color:var(--muted2);padding:14px;">No officials yet. Add one above.</div>';return;}
  const stats={};
  allVisits.forEach(v=>{
    if(!stats[v.official_name]) stats[v.official_name]={t:0,r:0};
    stats[v.official_name].t++; if(v.responded) stats[v.official_name].r++;
  });
  el.innerHTML=names.map(name=>{
    const info=allOfficials[name]||{};
    const st=stats[name]||{t:0,r:0};
    const ini=name.split(' ').map(w=>w[0]).join('').slice(0,2).toUpperCase();
    const pct=st.t?Math.round(st.r/st.t*100):0;
    return `<div style="display:flex;align-items:center;gap:12px;padding:14px 0;border-bottom:1px solid var(--border);">
      <div style="width:40px;height:40px;border-radius:10px;background:var(--surface2);border:1px solid var(--border);
        display:flex;align-items:center;justify-content:center;font-family:'Syne',sans-serif;
        font-weight:700;color:var(--accent);flex-shrink:0;">${ini}</div>
      <div style="flex:1;">
        <div style="font-weight:500;font-size:.9rem;">${name}</div>
        <div style="font-size:.76rem;color:var(--muted2);margin-top:2px;">${info.email||''} &nbsp;·&nbsp; ${info.phone||'—'}</div>
      </div>
      <span class="badge badge-muted">${st.t} visits</span>
      <span class="badge ${pct>=70?'badge-green':'badge-warn'}">${pct}% resp</span>
      <a href="/dashboard/${encodeURIComponent(name)}" target="_blank"
        class="btn btn-ghost" style="padding:6px 10px;font-size:.76rem;">Dashboard</a>
      <button class="btn btn-warn" style="padding:6px 10px;font-size:.76rem;"
        onclick="openEdit('${name.replace(/'/g,"\\'")}')">Edit</button>
      <button class="btn btn-danger" style="padding:6px 10px;font-size:.76rem;"
        onclick="delOfficial('${name.replace(/'/g,"\\'")}')">Remove</button>
    </div>`;
  }).join('');
}

let lastAct=0;
function renderActivity(){
  if(allVisits.length===lastAct) return; lastAct=allVisits.length;
  const feed=document.getElementById('activity-feed');
  const events=[];
  allVisits.forEach(v=>{
    events.push({ts:v.timestamp,text:`<strong>${v.visitor_name}</strong> arrived → <strong>${v.official_name}</strong>`,c:'var(--accent)'});
    if(v.responded) events.push({ts:v.timestamp+(v.response_time_sec||60),
      text:`<strong>${v.official_name}</strong> responded: ${v.response_summary||''}`,c:'var(--blue)'});
  });
  events.sort((a,b)=>b.ts-a.ts);
  if(!events.length){feed.innerHTML='<div style="color:var(--muted2);text-align:center;padding:40px;font-size:.85rem;">Waiting…</div>';return;}
  feed.innerHTML=events.slice(0,60).map(e=>`
    <div class="activity-row">
      <div class="adot" style="background:${e.c};box-shadow:0 0 5px ${e.c};"></div>
      <div style="flex:1;">
        <div style="font-size:.84rem;line-height:1.4;">${e.text}</div>
        <div style="font-size:.73rem;color:var(--muted2);margin-top:2px;">${fdt(e.ts)}</div>
      </div>
    </div>`).join('');
}

// Officials CRUD
function openAdd(){
  document.getElementById('modal-title').textContent='Add New Official';
  document.getElementById('orig-name').value='';
  ['m-name','m-email','m-phone'].forEach(id=>document.getElementById(id).value='');
  document.getElementById('add-modal').classList.add('open');
  setTimeout(()=>document.getElementById('m-name').focus(),80);
}
function openEdit(name){
  const info=allOfficials[name]||{};
  document.getElementById('modal-title').textContent='Edit Official';
  document.getElementById('orig-name').value=name;
  document.getElementById('m-name').value=name;
  document.getElementById('m-email').value=info.email||'';
  document.getElementById('m-phone').value=info.phone||'';
  document.getElementById('add-modal').classList.add('open');
}
function closeModal(){document.getElementById('add-modal').classList.remove('open');}

async function saveOfficial(){
  const orig=document.getElementById('orig-name').value;
  const name=document.getElementById('m-name').value.trim();
  const email=document.getElementById('m-email').value.trim();
  const phone=document.getElementById('m-phone').value.trim();
  if(!name||!email){toast('Name and email required',true);return;}
  const r=await fetch('/admin/api/officials',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({name,email,phone,original_name:orig||null})});
  const d=await r.json();
  if(d.ok){toast(orig?'Updated ✓':'Added ✓');closeModal();fetchAll();}
  else toast(d.error||'Error',true);
}

async function delOfficial(name){
  if(!confirm(`Remove "${name}"?`)) return;
  const r=await fetch('/admin/api/officials/'+encodeURIComponent(name),{method:'DELETE'});
  const d=await r.json();
  if(d.ok){toast('Removed');fetchAll();}else toast(d.error||'Error',true);
}

document.getElementById('add-modal').addEventListener('click',e=>{
  if(e.target===document.getElementById('add-modal'))closeModal();
});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeModal();});
fetchAll();
</script>
"""

# ── HOME ──────────────────────────────────────────────────────────────────────
HOME_HTML = BASE_CSS + """
<title>Locabot</title>
<style>body{display:flex;align-items:center;justify-content:center;min-height:100vh;}
.staff-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:16px;}
.staff-btn{background:var(--surface2);border:1px solid var(--border);border-radius:var(--radius);
  color:var(--text);padding:12px;font-size:.86rem;cursor:pointer;transition:all .2s;text-align:center;}
.staff-btn:hover{border-color:var(--accent);color:var(--accent);transform:translateY(-2px);}
.divider{text-align:center;color:var(--muted);font-size:.76rem;margin:18px 0;
  display:flex;align-items:center;gap:10px;}
.divider::before,.divider::after{content:'';flex:1;height:1px;background:var(--border);}
</style>
<div class="z1 card" style="width:100%;max-width:480px;">
  <div class="logo" style="font-size:2rem;margin-bottom:5px;">Loca<span>bot</span></div>
  <p style="color:var(--muted2);font-size:.86rem;margin-bottom:28px;">Reception Management System</p>
  <div class="form-group">
    <label>Your Name</label>
    <select id="sel" onchange="upd()">
      <option value="">— Select your name —</option>
      {% for name in staff_list %}<option value="{{ name }}">{{ name }}</option>{% endfor %}
    </select>
  </div>
  <button class="btn btn-primary" id="gb" onclick="go()"
    disabled style="opacity:.5;width:100%;justify-content:center;padding:13px;">
    Open My Dashboard →
  </button>
  <div class="divider">quick access</div>
  <div class="staff-grid">
    {% for name in staff_list %}
    <button class="staff-btn" onclick="location='/dashboard/{{ name }}'">{{ name }}</button>
    {% endfor %}
  </div>
  <a href="/admin" style="display:block;text-align:center;margin-top:20px;color:var(--muted2);
    font-size:.78rem;padding:9px;border-radius:var(--radius);border:1px solid var(--border);
    transition:all .2s;" onmouseover="this.style.color='var(--accent)'" onmouseout="this.style.color='var(--muted2)'">
    ⚙ Admin Panel
  </a>
</div>
<script>
function upd(){const v=document.getElementById('sel').value,b=document.getElementById('gb');b.disabled=!v;b.style.opacity=v?'1':'.5';}
function go(){const v=document.getElementById('sel').value;if(v)location='/dashboard/'+encodeURIComponent(v);}
</script>
"""

# ── OFFICIAL DASHBOARD ────────────────────────────────────────────────────────
DASHBOARD_HTML = BASE_CSS + """
<title>Locabot — {{ official_name }}</title>
<style>
.visit-card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-lg);
  overflow:hidden;margin-bottom:16px;animation:sIn .3s cubic-bezier(.16,1,.3,1);transition:border-color .2s;}
.visit-card:hover{border-color:rgba(0,229,160,.2);}
@keyframes sIn{from{opacity:0;transform:translateY(14px);}to{opacity:1;transform:translateY(0);}}
.card-hdr{display:flex;gap:16px;padding:20px;border-bottom:1px solid var(--border);}
.vp{width:90px;height:90px;border-radius:10px;object-fit:cover;border:2px solid var(--border);flex-shrink:0;}
.vp-ph{width:90px;height:90px;border-radius:10px;background:var(--surface2);border:2px solid var(--border);
  flex-shrink:0;display:flex;align-items:center;justify-content:center;font-size:2.2rem;}
.vname{font-family:'Syne',sans-serif;font-size:1.3rem;font-weight:700;margin-bottom:5px;}
.vtime{font-size:.78rem;color:var(--muted2);margin-bottom:8px;}
.actions{padding:16px 20px;display:grid;grid-template-columns:1fr 1fr;gap:9px;}
.btn-coming{background:var(--accent);color:#000;grid-column:span 2;justify-content:center;padding:13px;}
.btn-busy{background:rgba(245,194,24,.12);color:var(--warn);border:1px solid rgba(245,194,24,.3);}
.btn-msg{background:rgba(77,166,255,.12);color:var(--blue);border:1px solid rgba(77,166,255,.3);}
.btn-redir{background:rgba(255,107,53,.12);color:var(--accent2);border:1px solid rgba(255,107,53,.3);}
.mbox{padding:0 20px 16px;display:none;} .mbox.open{display:block;}
.mbox textarea{min-height:75px;resize:vertical;margin-bottom:8px;}
.mbox .row{display:flex;gap:8px;}
.mbox select{flex:1;}
.bsend{background:var(--accent);color:#000;border:none;border-radius:var(--radius);
  padding:10px 18px;font-family:'Syne',sans-serif;font-weight:700;cursor:pointer;
  font-size:.83rem;transition:all .2s;}
.bsend:hover{filter:brightness(1.1);}
.resp-banner{padding:13px 20px;background:rgba(0,229,160,.05);border-top:1px solid var(--border);
  font-size:.82rem;color:var(--muted2);display:none;}
.resp-banner.visible{display:flex;align-items:center;gap:8px;}
.resp-banner strong{color:var(--accent);}
</style>
<nav class="z1">
  <div class="nav-logo"><div class="logo">Loca<span>bot</span></div></div>
  <div class="nav-right">
    <span class="badge badge-green" style="font-size:.8rem;padding:6px 14px;">{{ official_name }}</span>
    <a href="/" class="btn btn-ghost" style="padding:7px 12px;font-size:.78rem;">← Home</a>
  </div>
</nav>
<div class="wrap z1" style="max-width:680px;">
  <div style="display:flex;align-items:center;gap:12px;margin-bottom:22px;">
    <div>
      <h1 class="font-display" style="font-size:1.35rem;font-weight:800;">My Visitors</h1>
      <div style="color:var(--muted2);font-size:.8rem;" id="st"></div>
    </div>
    <div style="margin-left:auto;" class="live-tag"><span class="dot"></span> Live</div>
  </div>
  <div id="vlist"></div>
  <div id="empty" style="text-align:center;padding:70px 20px;color:var(--muted2);">
    <div style="font-size:2.2rem;margin-bottom:10px;opacity:.3;">🏢</div>
    <p style="font-size:.88rem;">No pending visitors right now.</p>
  </div>
</div>
<div id="toast"></div>
<script>
const OFF="{{ official_name }}",POLL=4000;
let known={};
function toast(m,e=false){const t=document.getElementById('toast');t.textContent=m;t.className=e?'err':'';t.classList.add('show');setTimeout(()=>t.classList.remove('show'),3500);}
function ago(ts){const d=Math.floor(Date.now()/1000-ts);if(d<60)return d+'s ago';if(d<3600)return Math.floor(d/60)+'m ago';return Math.floor(d/3600)+'h ago';}
function buildCard(v){
  const c=document.createElement('div');c.className='visit-card';c.id='c-'+v.visit_id;c.dataset.r=v.responded?'1':'0';
  const ph=v.photo_b64&&v.photo_b64.length>50?`<img class="vp" src="data:image/jpeg;base64,${v.photo_b64}"/>`:`<div class="vp-ph">👤</div>`;
  const bg=v.responded?`<span class="badge badge-muted">Responded</span>`:`<span class="badge badge-green">New</span>`;
  const ac=v.responded?'':(`<div class="actions" id="a-${v.visit_id}">
    <button class="btn btn-coming" onclick="res('${v.visit_id}','coming')">🚶 On My Way</button>
    <button class="btn btn-busy"   onclick="res('${v.visit_id}','busy')">⏳ Busy</button>
    <button class="btn btn-msg"    onclick="tog('${v.visit_id}','m')">💬 Message</button>
    <button class="btn btn-redir"  onclick="tog('${v.visit_id}','r')">🔀 Redirect</button>
  </div>
  <div class="mbox" id="mb-${v.visit_id}">
    <textarea id="mt-${v.visit_id}" placeholder="Type message for visitor…"></textarea>
    <div class="row"><button class="bsend" onclick="snd('${v.visit_id}')">Send ↗</button></div>
  </div>
  <div class="mbox" id="rb-${v.visit_id}">
    <div class="row">
      <select id="rt-${v.visit_id}">${window.SL.map(s=>`<option>${s}</option>`).join('')}</select>
      <button class="bsend" onclick="redir('${v.visit_id}')">Redirect ↗</button>
    </div>
  </div>`);
  const bn=v.responded?`<div class="resp-banner visible">✅ <span>Responded: <strong>${v.response_summary||''}</strong></span></div>`:`<div class="resp-banner" id="b-${v.visit_id}"></div>`;
  c.innerHTML=`<div class="card-hdr">${ph}<div style="flex:1;"><div class="vname">${v.visitor_name}</div><div class="vtime" id="t-${v.visit_id}">Arrived ${ago(v.timestamp)}</div>${bg}</div></div>${ac}${bn}`;
  return c;
}
function tog(id,t){['m','r'].forEach(x=>{const e=document.getElementById((x==='m'?'mb':'rb')+'-'+id);if(e)e.classList[x===t?'toggle':'remove']('open');});}
function res(id,a,x=''){fetch('/respond/'+id,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:a,extra:x,official:OFF})}).then(r=>r.json()).then(d=>{if(d.ok){mark(id,d.summary);toast('Sent ✓');}});}
function snd(id){const t=document.getElementById('mt-'+id).value.trim();if(!t){toast('Type a message',true);return;}res(id,'message',t);}
function redir(id){res(id,'redirect',document.getElementById('rt-'+id).value);}
function mark(id,sum){const c=document.getElementById('c-'+id);if(!c)return;c.dataset.r='1';['a-','mb-','rb-'].forEach(p=>{const e=document.getElementById(p+id);if(e)e.remove();});const b=document.getElementById('b-'+id);if(b){b.innerHTML=`✅ <span>Responded: <strong>${sum}</strong></span>`;b.classList.add('visible');}}
async function poll(){
  try{
    const r=await fetch('/visits/'+encodeURIComponent(OFF));
    const d=await r.json();
    const vl=document.getElementById('vlist'),em=document.getElementById('empty');
    const pn=d.visits.filter(v=>!v.responded);
    document.getElementById('st').textContent=pn.length?`${pn.length} visitor${pn.length>1?'s':''} waiting`:'No pending visitors';
    em.style.display=d.visits.length?'none':'block';
    d.visits.forEach(v=>{
      if(!known[v.visit_id]){known[v.visit_id]=v;vl.prepend(buildCard(v));if(!v.responded)toast('🔔 '+v.visitor_name+' is here!');}
      else if(v.responded&&document.getElementById('c-'+v.visit_id)?.dataset.r==='0')mark(v.visit_id,v.response_summary||'');
      const te=document.getElementById('t-'+v.visit_id);if(te)te.textContent='Arrived '+ago(v.timestamp);
    });
  }catch(e){console.error(e);}
  setTimeout(poll,POLL);
}
window.SL={{ staff_list|tojson }};
poll();
</script>
"""

# ══════════════════════════════════════════════════════════════════════════════
#  ROUTES
# ══════════════════════════════════════════════════════════════════════════════
@app.route("/")
def home():
    with OFFICIALS_LOCK: staff_list=list(OFFICIALS.keys())
    return render_template_string(HOME_HTML, staff_list=staff_list)

@app.route("/admin", methods=["GET"])
def admin_page():
    if not session.get("admin"):
        return render_template_string(ADMIN_LOGIN_HTML, error=None)
    return render_template_string(ADMIN_HTML)

@app.route("/admin/login", methods=["POST"])
def admin_login():
    if request.form.get("password","") == ADMIN_PASSWORD:
        session["admin"] = True
        return redirect("/admin")
    return render_template_string(ADMIN_LOGIN_HTML, error="Wrong password.")

@app.route("/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return redirect("/admin")

@app.route("/admin/api/visits")
def admin_visits():
    if not session.get("admin"): return jsonify({"error":"unauthorized"}), 401
    with VISITS_LOCK: visits=list(VISITS.values())
    visits.sort(key=lambda x: x["timestamp"], reverse=True)
    return jsonify({"visits": visits})

@app.route("/admin/api/officials", methods=["GET"])
def admin_get_officials():
    if not session.get("admin"): return jsonify({"error":"unauthorized"}), 401
    with OFFICIALS_LOCK: return jsonify({"officials": dict(OFFICIALS)})

@app.route("/admin/api/officials", methods=["POST"])
def admin_add_official():
    if not session.get("admin"): return jsonify({"error":"unauthorized"}), 401
    d=request.json or {}
    name=d.get("name","").strip(); email=d.get("email","").strip()
    phone=d.get("phone","").strip(); orig=d.get("original_name")
    if not name or not email: return jsonify({"ok":False,"error":"Name and email required"}), 400
    with OFFICIALS_LOCK:
        if orig and orig in OFFICIALS: del OFFICIALS[orig]
        OFFICIALS[name]={"email":email,"phone":phone}
        save_officials(dict(OFFICIALS))
    return jsonify({"ok": True})

@app.route("/admin/api/officials/<path:name>", methods=["DELETE"])
def admin_delete_official(name):
    if not session.get("admin"): return jsonify({"error":"unauthorized"}), 401
    with OFFICIALS_LOCK:
        if name not in OFFICIALS: return jsonify({"ok":False,"error":"Not found"}), 404
        del OFFICIALS[name]
        save_officials(dict(OFFICIALS))
    return jsonify({"ok": True})
@app.route("/notify", methods=["POST"])
def notify():
    d = request.json or {}
    official_name = d.get("official_name", "")

    # ✅ Validate official exists
    with OFFICIALS_LOCK:
        match = next((k for k in OFFICIALS if k.lower() == official_name.lower()), None)
    if not match:
        return jsonify({"ok": False, "error": f"Official '{official_name}' not found."}), 404

    vid = str(uuid.uuid4())[:8]
    with VISITS_LOCK:
        VISITS[vid] = {
            "visit_id":          vid,
            "official_name":     match,   # normalized casing
            "visitor_name":      d.get("visitor_name", ""),
            "photo_b64":         d.get("photo_b64", ""),
            "timestamp":         time.time(),
            "responded":         False,
            "response_action":   None,
            "response_extra":    "",
            "response_summary":  "",
            "response_time_sec": None,
        }
    print(f"[Server] {vid}: {d.get('visitor_name')} → {match}")
    return jsonify({"ok": True, "visit_id": vid})

# @app.route("/notify", methods=["POST"])
# def notify():
#     d=request.json or {}
#     vid=str(uuid.uuid4())[:8]
#     with VISITS_LOCK:
#         VISITS[vid]={"visit_id":vid,"official_name":d.get("official_name",""),
#           "visitor_name":d.get("visitor_name",""),"photo_b64":d.get("photo_b64",""),
#           "timestamp":time.time(),"responded":False,"response_action":None,
#           "response_extra":"","response_summary":"","response_time_sec":None}
#     print(f"[Server] {vid}: {d.get('visitor_name')} → {d.get('official_name')}")
#     return jsonify({"ok":True,"visit_id":vid})

@app.route("/respond/<vid>", methods=["POST"])
def respond(vid):
    d=request.json or {}; action=d.get("action",""); extra=d.get("extra","")
    sums={"coming":"On my way 🚶","busy":"Busy — please wait ⏳",
          "message":f"Message: {extra}","redirect":f"Redirected to {extra}"}
    summary=sums.get(action,action)
    with VISITS_LOCK:
        if vid not in VISITS: return jsonify({"ok":False,"error":"not found"}), 404
        v=VISITS[vid]; elapsed=time.time()-v["timestamp"]
        v.update(responded=True,response_action=action,response_extra=extra,
                 response_summary=summary,response_time_sec=round(elapsed,1))
    return jsonify({"ok":True,"summary":summary})

@app.route("/poll/<vid>")
def poll(vid):
    with VISITS_LOCK: v=VISITS.get(vid)
    if not v: return jsonify({"found":False})
    return jsonify({"found":True,"responded":v["responded"],
      "response_action":v.get("response_action"),
      "response_extra":v.get("response_extra",""),
      "response_summary":v.get("response_summary","")})

# @app.route("/dashboard/<path:official_name>")
# def dashboard(official_name):
#     with OFFICIALS_LOCK: sl=[n for n in OFFICIALS if n.lower()!=official_name.lower()]
#     return render_template_string(DASHBOARD_HTML,official_name=official_name,staff_list=sl)
@app.route("/dashboard/<path:official_name>")
def dashboard(official_name):
    with OFFICIALS_LOCK:
        if official_name not in OFFICIALS:
            return "Official not found.", 404
        sl = [n for n in OFFICIALS if n.lower() != official_name.lower()]
    return render_template_string(DASHBOARD_HTML, official_name=official_name, staff_list=sl)






@app.route("/dashboard/<path:official_name>")
def dashboard(official_name):
    with OFFICIALS_LOCK:
        if official_name not in OFFICIALS:
            return "Official not found.", 404
        sl = [n for n in OFFICIALS if n.lower() != official_name.lower()]
    return render_template_string(DASHBOARD_HTML, official_name=official_name, staff_list=sl)

# @app.route("/visits/<path:official_name>")
# def get_visits(official_name):
#     with VISITS_LOCK:
#         result=[v for v in VISITS.values() if v["official_name"].lower()==official_name.lower()]
#     result.sort(key=lambda x:x["timestamp"],reverse=True)
#     return jsonify({"visits":result})

if __name__ == "__main__":
    import socket
    port=5050; ip=socket.gethostbyname(socket.gethostname())
    print("="*55)
    print("  Locabot Server  v2.0")
    print(f"  Home  → http://localhost:{port}")
    print(f"  Admin → http://localhost:{port}/admin  (pw: {ADMIN_PASSWORD})")
    print(f"  Net   → http://{ip}:{port}")
    print("="*55)
    app.run(host="0.0.0.0",port=port,debug=False,threaded=True)