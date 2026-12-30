"""The "My Profile" page — what Ekalavya has saved about the learner.

Shows the full profile.md (viewable and editable), the exact active goals with
their deadlines, and the mastery map. A plain page like the dashboard/journey,
loaded in an iframe by the web UI. Editing writes straight back to profile.md.
"""

from __future__ import annotations

import html
import re

from . import config, report
from .dashboard import _BOW, _CSS, _icon


def read_profile() -> str:
    try:
        return config.PROFILE_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def write_profile(text: str) -> None:
    config.PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.PROFILE_PATH.write_text(text, encoding="utf-8")


def profile_summary(limit: int = 200) -> tuple[str, str, int]:
    """(title, lead, n_sections) for the Overview's "About you" card: the H1 title, the first
    line of real text with markdown stripped (cut at a word near `limit`), and how many
    level-2 sections carry content."""
    title, lead, n = "", "", 0
    in_section, counted = False, False
    for line in read_profile().splitlines():
        t = line.strip()
        if t.startswith("# ") and not title:
            title = t[2:].strip()
        elif t.startswith("## "):
            in_section, counted = True, False
        elif t and not t.startswith("#"):
            if in_section and not counted:
                n, counted = n + 1, True
            if not lead:
                lead = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t)          # [text](url) → text
                lead = re.sub(r"^([-*+]|\d+\.)\s+", "", lead)
                lead = re.sub(r"[*_`]+", "", lead).strip()
    if len(lead) > limit:
        lead = lead[:limit].rsplit(" ", 1)[0].rstrip(",;:·—-") + "…"
    return title, lead, n


def render() -> str:
    profile = read_profile()
    ov = report.overview()
    goals, grid = ov["goals"], ov["grid"]

    # mastery map: the Overview's skill map (untouched tracks folded into "Not started yet")
    from .overview_view import MAP_CSS, skill_map
    mastery = skill_map(grid, "Mastery map")

    # goals with deadlines
    if goals:
        goal_html = "".join(
            f'<div class="quest {g["horizon"]}" onclick="this.classList.toggle(\'open\')" title="click to expand">'
            f'<span class="hz {g["horizon"]}">{g["horizon"]}</span>'
            f'<span class="qtext">{html.escape(g["text"])}</span>'
            + (f'<span class="muted qd">· {html.escape(g["deadline"])}</span>' if g.get("deadline") else "")
            + "</div>"
            for g in goals
        )
    else:
        goal_html = '<span class="muted">No goals yet — set some during onboarding or ask Ekalavya.</span>'

    raw = html.escape(profile)  # embedded in a <textarea>; .value recovers the original

    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>My Profile</title>
<link rel="stylesheet" href="/static/fonts.css">
<script src="/static/marked.min.js"></script>
<script src="/static/purify.min.js"></script>
<style>{_CSS}{MAP_CSS}{_PCSS}</style></head><body><div class="wrap">
  <header class="hero"><div class="brand"><div class="logo"><span class="bowmark">{_BOW}</span> <span class="g">MY PROFILE</span></div>
    <div class="creed" style="font-family:var(--f-serif);font-style:italic">what Ekalavya knows about you</div></div></header>

  <section class="card pcard">
    <h2>{_icon("user")} Your profile
      <span class="grow"></span>
      <button id="ptoggle" class="pbtn" onclick="toggleAll()" aria-pressed="false">Expand all</button>
      <button id="pedbtn" class="pbtn" onclick="editProfile()">{_icon("pencil", 13)} Edit</button>
      <button id="psave" class="pbtn ok hidden" onclick="saveProfile()">Save</button>
      <button id="pcancel" class="pbtn hidden" onclick="cancelProfile()">Cancel</button>
    </h2>
    <div id="playout" class="playout">
      <details id="ptoc" class="ptoc"><summary>Contents <span id="ptoc-n"></span></summary>
        <ol id="pnav" class="pnav"></ol></details>
      <div class="pmain">
        <div id="ptitle" class="ptitle"></div>
        <div id="pview" class="prose"></div>
        <div id="paccordion" class="paccordion"></div>
      </div>
    </div>
    <textarea id="pedit" class="hidden" spellcheck="false">{raw}</textarea>
    <div id="psaved" class="saved hidden">saved ✓</div>
  </section>

  <section class="card"><h2>{_icon("target")} Goals
      <span class="grow"></span>
      <button class="pbtn" onclick="goalForm(null)">+ Add a goal</button></h2>
    <p class="muted gnote">Your goals steer what Ekalavya suggests. Change them any time: edit the words or the date,
      mark one done, or set it aside (it is kept, just no longer planned for).</p>
    <div id="gform"></div>
    <div id="glist" class="quests pquests">{goal_html}</div>
    <div id="gmsg" class="saved hidden" role="status"></div></section>
  {mastery}
</div>
<script>
const ta=document.getElementById('pedit'), view=document.getElementById('pview');
let savedText=ta.value;
function unsaved(){{ return !ta.classList.contains('hidden') && ta.value!==savedText; }}   // the page around this one asks before leaving
const nav=document.getElementById('pnav'), acc=document.getElementById('paccordion');
function slugify(s){{return s.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/(^-|-$)/g,'');}}
const toc=document.getElementById('ptoc'), title=document.getElementById('ptitle');
const hasText=n=>(n.textContent||'').trim().length>0 || (n.nodeType===1 && n.querySelector('img,table,pre,hr'));
function paint(){{
  const md=ta.value.trim();
  nav.innerHTML=''; acc.innerHTML=''; title.textContent='';
  if(!md){{
    toc.classList.add('hidden');
    view.innerHTML='<span class="muted">No profile yet. Click Edit to write one, or finish onboarding and Ekalavya fills it in.</span>';
    return;
  }}
  // render once into a detached buffer, then split into collapsible sections at the
  // outline level that repeats (usually ##); a lone # heading becomes the page title, and
  // sub-headings stay inside their section, so the contents list stays short.
  const buf=document.createElement('div');
  buf.innerHTML=DOMPurify.sanitize(marked.parse(md));
  const nodes=[...buf.childNodes];
  const level=n=>(n.nodeType===1 && /^H[1-6]$/.test(n.tagName)) ? +n.tagName[1] : 0;
  const counts={{}}; nodes.forEach(n=>{{const l=level(n); if(l) counts[l]=(counts[l]||0)+1;}});
  const levels=Object.keys(counts).map(Number).sort();
  const split=levels.find(l=>counts[l]>1) || levels[0] || 0;
  // preamble: anything before the first section heading stays visible above the accordion
  let i=0; const pre=document.createDocumentFragment();
  while(i<nodes.length && !(level(nodes[i]) && level(nodes[i])<=split)) pre.appendChild(nodes[i++]);
  view.innerHTML=''; view.appendChild(pre);
  const sections=[];
  while(i<nodes.length){{
    const head=nodes[i++]; const body=document.createElement('div'); body.className='psec-body';
    while(i<nodes.length && !(level(nodes[i]) && level(nodes[i])<=split)) body.appendChild(nodes[i++]);
    if(level(head)<split){{ if(!title.textContent) title.textContent=head.textContent.trim(); else view.appendChild(head); }}
    if(![...body.childNodes].some(hasText)) continue;   // an empty heading is a title, not a section
    sections.push({{title:head.textContent.trim(), body}});
  }}
  sections.forEach((sec,idx)=>{{
    const id='sec-'+slugify(sec.title||('s'+idx));
    const det=document.createElement('details'); det.className='psec'; det.id=id;
    if(idx===0) det.open=true;
    const sum=document.createElement('summary'); sum.textContent=sec.title||'Section';
    det.appendChild(sum); det.appendChild(sec.body); acc.appendChild(det);
    const li=document.createElement('li'); const a=document.createElement('a');
    a.href='#'+id; a.textContent=sec.title||'Section';
    a.onclick=e=>{{e.preventDefault(); det.open=true; det.scrollIntoView({{behavior:'smooth',block:'start'}});}};
    li.appendChild(a); nav.appendChild(li);
  }});
  document.getElementById('ptoc-n').textContent='('+sections.length+')';
  toc.classList.toggle('hidden', sections.length<2);
  toc.open=matchMedia('(min-width:900px)').matches;
  syncToggle();
}}
function syncToggle(){{
  const all=[...acc.querySelectorAll('details.psec')], b=document.getElementById('ptoggle');
  const open=all.length>0 && all.every(d=>d.open);
  b.textContent=open?'Collapse all':'Expand all'; b.setAttribute('aria-pressed',open);
  b.classList.toggle('hidden', all.length<2 || !ta.classList.contains('hidden'));
}}
function toggleAll(){{
  const all=[...acc.querySelectorAll('details.psec')], open=all.every(d=>d.open);
  all.forEach(d=>d.open=!open); syncToggle();
}}
acc.addEventListener('toggle', syncToggle, true);
paint();
function editProfile(){{
  document.getElementById('playout').classList.add('hidden'); document.getElementById('ptoggle').classList.add('hidden');
  ta.classList.remove('hidden');
  document.getElementById('pedbtn').classList.add('hidden');
  document.getElementById('psave').classList.remove('hidden');
  document.getElementById('pcancel').classList.remove('hidden');
  ta.focus();
}}
function stopEdit(){{
  ta.classList.add('hidden'); document.getElementById('playout').classList.remove('hidden');
  document.getElementById('pedbtn').classList.remove('hidden');
  document.getElementById('psave').classList.add('hidden');
  document.getElementById('pcancel').classList.add('hidden');
}}
function cancelProfile(){{ location.reload(); }}
// --- goals: edit, mark done, set aside, add (all saved straight away) ---
const HZ={{vision:'Vision: where you want to end up',long:'Long term',medium:'Medium term',short:'Short term',adhoc:'Other'}};
const glist=document.getElementById('glist'), gform=document.getElementById('gform');
let GOALS=[];
function gsay(t,bad){{const m=document.getElementById('gmsg'); m.textContent=t; m.classList.toggle('bad',!!bad);
  m.classList.remove('hidden'); clearTimeout(gsay.t); gsay.t=setTimeout(()=>m.classList.add('hidden'),3500);}}
function el(tag,cls,text){{const e=document.createElement(tag); if(cls) e.className=cls; if(text!=null) e.textContent=text; return e;}}
function gbtn(label,fn,cls){{const b=el('button','pbtn'+(cls?' '+cls:''),label); b.type='button'; b.onclick=fn; return b;}}
async function loadGoals(){{
  try{{ const r=await fetch('/api/goals'); if(!r.ok) return; GOALS=(await r.json()).goals; }}catch(e){{ return; }}
  glist.innerHTML='';
  if(!GOALS.length){{ glist.appendChild(el('span','muted','No goals yet. Add one here, or tell Ekalavya in “Update my onboarding”.')); return; }}
  GOALS.forEach(g=>{{
    const row=el('div','quest '+g.horizon+' gedit');
    row.appendChild(el('span','hz '+g.horizon,g.horizon==='adhoc'?'other':g.horizon));
    const body=el('div','gbody'); body.appendChild(el('span','qtext',g.text));
    if(g.deadline){{ const d=el('span','muted qd','by '+g.deadline); body.appendChild(d);
      if(g.passed) body.appendChild(el('span','gpassed','date passed: done, a new date, or set it aside?')); }}
    const acts=el('div','gacts');
    acts.appendChild(gbtn('Edit',()=>goalForm(g)));
    if(g.horizon!=='vision') acts.appendChild(gbtn('Done',()=>goalStatus(g,'met')));
    acts.appendChild(gbtn('Set aside',()=>goalStatus(g,'dropped')));
    body.appendChild(acts); row.appendChild(body); glist.appendChild(row);
  }});
}}
function goalForm(g){{
  gform.innerHTML='';
  const f=el('form','gform'); f.onsubmit=e=>{{e.preventDefault(); saveGoal(g,f);}};
  const hz=el('select'); hz.name='horizon'; hz.setAttribute('aria-label','How far ahead');
  Object.entries(HZ).forEach(([k,v])=>{{const o=el('option',null,v); o.value=k; if((g?g.horizon:'short')===k) o.selected=true; hz.appendChild(o);}});
  const tx=el('textarea'); tx.name='text'; tx.rows=3; tx.required=true; tx.value=g?g.text:''; tx.setAttribute('aria-label','The goal');
  tx.placeholder='What do you want to be able to do, or where do you want to be?';
  const dl=el('input'); dl.name='deadline'; dl.value=g&&g.deadline?g.deadline:''; dl.placeholder='By when? e.g. 2027-03-31 (optional)';
  dl.setAttribute('aria-label','Deadline, optional');
  const row=el('div','grow2'); row.appendChild(hz); row.appendChild(dl);
  const acts=el('div','gacts'); const sv=gbtn(g?'Save changes':'Add goal',null,'ok'); sv.type='submit';
  acts.appendChild(sv); acts.appendChild(gbtn('Cancel',()=>{{gform.innerHTML='';}}));
  f.appendChild(el('div','gftitle',g?'Edit this goal':'Add a goal')); f.appendChild(tx); f.appendChild(row); f.appendChild(acts);
  gform.appendChild(f); tx.focus(); f.scrollIntoView({{block:'nearest'}});
}}
async function saveGoal(g,f){{
  const data={{horizon:f.horizon.value, text:f.text.value, deadline:f.deadline.value}};
  try{{
    const r=await fetch(g?'/api/goals/'+g.id:'/api/goals',{{method:g?'PUT':'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(data)}});
    const res=await r.json(); gsay(res.message,!res.ok);
    if(res.ok){{ gform.innerHTML=''; loadGoals(); }}
  }}catch(e){{ gsay('Could not save the goal. Check your connection and try again.',true); }}
}}
async function goalStatus(g,status){{
  const ask=status==='met'?'Mark this goal as done?':'Set this goal aside? It is kept, just no longer planned for.';
  if(!confirm(ask)) return;
  try{{
    const r=await fetch('/api/goals/'+g.id+'/status',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{status}})}});
    const res=await r.json(); gsay(res.ok?(status==='met'?'Marked done.':'Set aside.'):res.message,!res.ok); loadGoals();
  }}catch(e){{ gsay('Could not change the goal. Check your connection and try again.',true); }}
}}
loadGoals();
async function saveProfile(){{
  try{{
    const r=await fetch('/api/profile',{{method:'PUT',headers:{{'Content-Type':'application/json'}},
      body:JSON.stringify({{text:ta.value}})}});
    if(!r.ok) throw new Error(r.status);
    savedText=ta.value; stopEdit(); paint();
    const s=document.getElementById('psaved'); s.classList.remove('hidden');
    setTimeout(()=>s.classList.add('hidden'),1800);
  }}catch(e){{ alert('Could not save your profile.'); }}
}}
</script>
</body></html>"""


_PCSS = """
/* Goals and the mastery map stack full width under the profile. Goals' cards flow in a
   responsive row so the card fills its width instead of sitting half-empty. */
.wrap{max-width:1200px}   /* same width as the Overview */
.pquests{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:10px}
.pquests .quest.vision{grid-column:1/-1}   /* where it all leads: its own full row */
h2 .grow{flex:1}
.gnote{font-size:13px;margin:-4px 0 12px;line-height:1.5}
.gedit{cursor:default}
.gbody{display:flex;flex-direction:column;gap:6px;min-width:0;flex:1}
.gpassed{font-size:12.5px;color:var(--vermilion-glow)}
.gacts{display:flex;flex-wrap:wrap;gap:6px}
.gform{display:flex;flex-direction:column;gap:8px;padding:12px;margin-bottom:12px;border:1px solid var(--gold-deep);border-radius:10px;background:rgba(6,9,20,.5)}
.gform textarea,.gform input,.gform select{font:14px/1.45 var(--f-body);color:var(--parch);background:rgba(10,13,28,.7);border:1px solid var(--line-soft);border-radius:8px;padding:8px 10px;min-height:40px}
.gform .grow2{display:flex;flex-wrap:wrap;gap:8px}.gform .grow2>*{flex:1 1 220px}
.gftitle{font:600 14px var(--f-title);color:var(--gold-bright)}
#gmsg.bad{color:var(--vermilion-glow)}
.pbtn{font-family:var(--f-mono);font-size:12px;color:var(--parch-dim);background:rgba(6,9,20,.5);border:1px solid var(--line-soft);
  border-radius:6px;min-height:36px;padding:6px 12px;cursor:pointer;display:inline-flex;align-items:center;gap:5px;text-transform:none;letter-spacing:0}
@media(pointer:coarse){.pbtn{min-height:44px}}
.pbtn:hover{color:var(--gold-bright);border-color:var(--gold-deep)}
.pbtn.ok{color:var(--gold-bright);border-color:var(--gold-deep)}
.prose{font-size:15px;line-height:1.65;overflow-wrap:anywhere}
.prose h1,.prose h2,.prose h3{font-family:var(--f-display);letter-spacing:.01em;text-transform:none;color:var(--parch);
  margin:16px 0 6px;font-size:18px;font-weight:700}
.prose ul,.prose ol{margin:8px 0;padding-left:20px;color:var(--parch-dim)}.prose li{margin:4px 0}
.prose p{margin:8px 0;color:var(--parch-dim)}.prose strong{color:var(--parch)}
.prose code{font-family:var(--f-mono);font-size:13px;overflow-wrap:anywhere;word-break:break-word}
.prose pre{max-width:100%;overflow-x:auto;white-space:pre-wrap;word-break:break-word}
.prose table,.psec-body table{display:block;max-width:100%;overflow-x:auto}

/* profile body: a short contents list beside the sections (sticky on desktop, folded on
   phones), and the text held to a readable measure */
.playout{display:grid;grid-template-columns:240px minmax(0,96ch);gap:32px;align-items:start;justify-content:center}
.playout:has(.ptoc.hidden){grid-template-columns:minmax(0,1fr)}
.pmain{min-width:0}
.ptitle{font-family:var(--f-display);font-size:22px;font-weight:700;color:var(--parch);margin:0 0 12px}
.ptitle:empty{display:none}
.ptoc{position:sticky;top:16px;border-right:1px solid var(--line-soft);padding-right:16px}
.ptoc>summary{list-style:none;cursor:pointer;font-family:var(--f-mono);font-size:12px;letter-spacing:.08em;
  text-transform:uppercase;color:var(--parch-mute);padding:4px 0 8px}
.ptoc>summary::-webkit-details-marker{display:none}
.ptoc>summary:hover{color:var(--gold-bright)}
.pnav{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px;counter-reset:toc}
.pnav li{counter-increment:toc}
.pnav a{display:flex;gap:8px;font-family:var(--f-body);font-size:13px;line-height:1.35;color:var(--parch-dim);
  text-decoration:none;padding:5px 8px;border-radius:6px;transition:color .18s,background .18s}
.pnav a::before{content:counter(toc);font-family:var(--f-mono);font-size:10.5px;color:var(--parch-mute);min-width:1.4em;padding-top:2px}
.pnav a:hover,.pnav a:focus-visible{color:var(--gold-bright);background:rgba(231,182,75,.06)}
@media(max-width:899px){
  .playout{grid-template-columns:minmax(0,1fr);gap:14px}
  .ptoc{position:static;border-right:0;padding:0;border:1px solid var(--line-soft);border-radius:10px;background:var(--panel-inner)}
  .ptoc>summary{padding:11px 14px}
  .pnav{padding:0 8px 10px}
  .pmain{max-width:none}
}

/* accordion: each profile section collapses so the page is scannable, not a wall */
.paccordion{display:flex;flex-direction:column;gap:10px}
.psec{border:1px solid var(--line-soft);border-radius:10px;background:var(--panel-inner);box-shadow:var(--panel-inner-lift);overflow:hidden;scroll-margin-top:14px}
.psec>summary{list-style:none;cursor:pointer;padding:13px 16px;font-family:var(--f-title);font-size:15px;
  color:var(--parch);display:flex;align-items:center;gap:10px;user-select:none}
.psec>summary::-webkit-details-marker{display:none}
.psec>summary::before{content:"";width:7px;height:7px;border-right:1.5px solid var(--gold-deep);
  border-bottom:1.5px solid var(--gold-deep);transform:rotate(-45deg);transition:transform .2s;flex:none;margin-top:-2px}
.psec[open]>summary::before{transform:rotate(45deg)}
.psec>summary:hover{color:var(--gold-bright)}
.psec[open]>summary{border-bottom:1px solid var(--line-soft);background:rgba(231,182,75,.05)}
.psec-body{padding:6px 18px 16px;font-size:14.5px;line-height:1.62;color:var(--parch-dim);overflow-wrap:anywhere}
.psec-body h1,.psec-body h2,.psec-body h3{font-family:var(--f-title);color:var(--parch);margin:14px 0 6px;font-size:15px;font-weight:600}
.psec-body ul,.psec-body ol{margin:6px 0;padding-left:20px}.psec-body li{margin:3px 0}
.psec-body p{margin:7px 0}.psec-body strong{color:var(--parch)}
.psec-body code{font-family:var(--f-mono);font-size:13px;overflow-wrap:anywhere}
/* readable data table: zebra rows, aligned cells */
.psec-body table,.prose table{border-collapse:collapse;font-size:13px}
.psec-body table th,.psec-body table td,.prose table th,.prose table td{
  border:1px solid var(--line-soft);padding:6px 11px;text-align:left;white-space:nowrap}
.psec-body table th,.prose table th{font-family:var(--f-mono);font-size:12px;letter-spacing:.05em;
  text-transform:uppercase;color:var(--parch-mute);background:rgba(6,9,20,.5)}
.psec-body table tr:nth-child(even) td,.prose table tr:nth-child(even) td{background:rgba(6,9,20,.28)}
#pedit{width:100%;min-height:340px;background:rgba(6,9,16,.85);color:var(--peacock-bright);border:1px solid var(--line-gold);
  border-radius:10px;padding:14px 16px;font-family:var(--f-mono);font-size:13px;line-height:1.7;resize:vertical}
.hidden{display:none!important}
.saved{color:var(--gold-bright);font-family:var(--f-mono);font-size:12px;margin-top:8px}
/* touch screens only: 16px stops iOS zooming into the editor on focus; a 44px hit area on the small buttons and chips */
@media(pointer:coarse){
#pedit{font-size:16px}
.pbtn{position:relative}
.pbtn::after{content:"";position:absolute;left:0;right:0;top:50%;height:44px;transform:translateY(-50%)}
.pnav a{min-height:44px;align-items:center}
.psec>summary{min-height:44px}
}
"""
