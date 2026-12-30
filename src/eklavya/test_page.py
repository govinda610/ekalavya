"""The online test page (/test): a room of its own, without the tutor. All of it is one page:
the choice of a test, its rules, the test, and the result. online_test.py has the logic."""

PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Online test · Ekalavya</title>
<link rel="stylesheet" href="/static/fonts.css"><link rel="stylesheet" href="/static/eklavya.css">
<style>
:root{color-scheme:dark}
body{padding:0;min-height:100vh;background-image:none}
body::before{display:none}
button,input,select,textarea{font:inherit;color:inherit}
[hidden]{display:none!important}
section{padding:0}
pre,code,textarea{font-variant-ligatures:none!important}   /* `font:` below would bring => and >= back as one sign */
:focus-visible{outline:2px solid var(--gold-bright);outline-offset:2px}
.btn{justify-content:center;min-height:44px;padding:0 18px;border:1px solid var(--line-gold);border-radius:8px;background:transparent;color:var(--parch);font:600 15px var(--f-body);letter-spacing:0;cursor:pointer}
.btn:hover{border-color:var(--gold)}
.btn.main{background:var(--gold);border-color:var(--gold);color:#1d1406}
.btn.main:hover{background:var(--gold-bright)}
.btn:disabled{opacity:.5;cursor:default}
.err{color:#ff9d88;font:15px/1.5 var(--f-body);margin:12px 0 0}
code{font:.88em var(--f-mono);color:var(--gold-bright);background:rgba(255,255,255,.05);padding:1px 5px;border-radius:4px}
pre{margin:0;padding:12px 14px;background:#0a1018;border-radius:8px;font:13px/1.55 var(--f-mono);color:#dfe7f2;overflow:auto;white-space:pre;tab-size:4}

/* choosing */
.page a:not(.btn){color:var(--gold-bright);text-underline-offset:3px}
.page{max-width:820px;margin:0 auto;padding:clamp(28px,5vw,60px) 20px 80px}
.page a.back{display:inline-flex;align-items:center;gap:8px;min-height:44px;margin:0 0 10px;padding:0 16px 0 12px;border:1px solid var(--line-gold);border-radius:8px;font:600 15px var(--f-body);color:var(--parch);text-decoration:none}
.page a.back:hover{border-color:var(--gold)}
.back svg{flex:none;color:var(--gold)}
.page h1{margin:8px 0 12px;font:700 clamp(30px,5vw,44px)/1.15 var(--f-title);color:var(--parch)}
.page h2{margin:52px 0 12px;font:600 21px/1.3 var(--f-title);color:var(--parch)}
.lead{margin:0 0 34px;max-width:62ch;font:18px/1.6 var(--f-body);color:var(--parch-dim)}
.fmt{border-top:1px solid var(--line-gold)}
.fmt:last-of-type{border-bottom:1px solid var(--line-gold)}
.fmt>button{display:grid;grid-template-columns:1fr auto;gap:2px 18px;width:100%;padding:18px 4px;border:0;background:none;text-align:left;cursor:pointer}
.fmt>button:hover .n{color:var(--gold-bright)}
.fmt .n,.past a span:first-child{min-width:0;overflow-wrap:anywhere}
.fmt .n{font:600 19px/1.35 var(--f-title);color:var(--parch)}
.fmt .m{font:15px/1.6 var(--f-mono);color:var(--gold);white-space:nowrap}
.fmt .l{grid-column:1/-1;font:16px/1.5 var(--f-body);color:var(--parch-dim)}
.fmt .in{padding:0 4px 24px}
.fmt .in,.rq[open]>.in{animation:in .2s var(--ease)}
@keyframes in{from{opacity:0;transform:translateY(calc(-6px*var(--mv)))}}
.fmt ul{margin:0 0 18px;padding-left:20px;font:16px/1.65 var(--f-body);color:var(--parch-dim);max-width:66ch}
.fmt li{margin:4px 0}
.go{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center}
.go label{display:inline-flex;align-items:center;gap:8px;min-height:44px;font:15px var(--f-body);color:var(--parch-dim);cursor:pointer}
input[type=checkbox]{width:18px;height:18px;accent-color:var(--gold)}
.form{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:16px 20px;margin:0 0 20px}
.form label{display:block;font:15px/1.4 var(--f-body);color:var(--parch-dim)}
.form input[type=number],.form select{display:block;width:100%;height:44px;margin-top:6px;padding:0 12px;border:1px solid var(--line-gold);border-radius:8px;background:#0b1122;font:16px var(--f-body);color:var(--parch)}
.form .tick{display:flex;align-items:center;gap:8px;align-self:end;min-height:44px}
.past{width:100%;border-collapse:collapse;font:16px/1.5 var(--f-body)}
.past td{padding:0;border-top:1px solid var(--line-soft)}
.past a{display:grid;grid-template-columns:1fr auto 5.5ch;gap:14px;padding:12px 4px;color:var(--parch);text-decoration:none}
.past a:hover{color:var(--gold-bright)}
.past .d{color:var(--parch-mute)}
.past .s{text-align:right;font:15px/1.6 var(--f-mono);color:var(--gold)}

/* the test */
#room{position:fixed;inset:0;display:flex;flex-direction:column;background:#0d1220}
.bar{display:flex;align-items:center;gap:14px;padding:8px 14px;border-bottom:1px solid var(--line-gold);background:#0b0f1c}
.bar .name{font:600 15px var(--f-title);color:var(--parch-dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:22ch}
.qs{display:flex;gap:6px;overflow-x:auto;flex:1;padding:2px}
.qs button{flex:none;min-width:44px;height:44px;border:1px solid var(--line-soft);border-radius:8px;background:none;font:600 15px var(--f-mono);color:var(--parch-dim);cursor:pointer;position:relative}
.qs button[aria-current=true]{border-color:var(--gold);color:var(--parch);background:rgba(231,182,75,.1)}
.qs button.done::after{content:"";position:absolute;left:12px;right:12px;bottom:6px;height:2px;background:var(--peacock-bright)}
.clock{font:600 20px var(--f-mono);color:var(--parch);font-variant-numeric:tabular-nums;white-space:nowrap}
.clock.low{color:#ff9d88}
.split{flex:1;min-height:0;display:grid;grid-template-columns:minmax(320px,42%) 1fr}
.ask{overflow:auto;padding:24px 26px 60px;font:17px/1.65 var(--f-body);color:var(--parch)}
.ask h1{overflow-wrap:anywhere;margin:0 0 4px;font:600 25px/1.3 var(--f-title)}
.ask .pts{margin:0 0 18px;font:14px var(--f-body);color:var(--parch-mute)}
.ask h2{margin:26px 0 8px;font:600 16px var(--f-title);color:var(--parch-dim)}
.ask p{margin:0 0 12px;max-width:68ch}
.ask ul,.ask ol{margin:0 0 12px;padding-left:22px}
.ask .io{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:0 0 12px}
.ask .io>div>span{display:block;margin:0 0 4px;font:14px var(--f-body);color:var(--parch-mute)}
.ask .io pre{max-height:260px}
.ask .io>div{min-width:0}
.tbl{overflow:auto;margin:0 0 14px}
.tbl table{border-collapse:collapse;font:13px/1.5 var(--f-mono)}
.tbl caption{text-align:left;padding:0 0 4px;font:14px var(--f-mono);color:var(--gold-bright)}
.tbl th,.tbl td{padding:4px 12px 4px 0;text-align:left;border-bottom:1px solid var(--line-soft);white-space:nowrap}
.tbl th{color:var(--parch-mute);font-weight:500}
.work{min-width:0;min-height:0;display:flex;flex-direction:column;border-left:1px solid var(--line-gold)}
#ed{flex:1;min-height:120px;background:#0a1018}
#ed textarea{width:100%;height:100%;padding:10px 12px;border:0;resize:none;background:#0a1018;color:#dfe7f2;font:16px/1.5 var(--f-mono)}
.acts{display:flex;flex-wrap:wrap;align-items:center;gap:10px;padding:10px 14px;border-top:1px solid var(--line-gold);background:#0b0f1c}
.acts .sp{flex:1}
.go select,.acts select{height:44px;padding:0 10px;border:1px solid var(--line-gold);border-radius:8px;background:#0b1122;font:15px var(--f-body);color:var(--parch)}
.acts label{display:inline-flex;align-items:center;gap:8px;min-height:44px;font:15px var(--f-body);color:var(--parch-dim);cursor:pointer}
.out{max-height:42%;overflow:auto;padding:14px;border-top:1px solid var(--line-soft);font:15px/1.55 var(--f-body);color:var(--parch-dim)}
.out>*+*{margin-top:10px}
.out b{color:var(--parch)}
.out pre{max-height:200px}
.own{width:100%;min-height:90px;padding:10px 12px;border:1px solid var(--line-gold);border-radius:8px;background:#0a1018;font:14px/1.5 var(--f-mono);color:#dfe7f2}
.marks{display:flex;flex-wrap:wrap;gap:6px 14px;margin:0;padding:0;list-style:none;font:14px var(--f-mono)}
.ok{color:var(--peacock-bright)}.no{color:#ff9d88}
.quiz{flex:1;overflow:auto;padding:clamp(20px,5vw,56px) 20px 80px;font:18px/1.6 var(--f-body)}
.quiz .q{max-width:680px;margin:0 auto}
.quiz .pts{margin:0 0 10px;font:14px var(--f-body);color:var(--parch-mute)}
.quiz h1{margin:0 0 18px;font:500 21px/1.5 var(--f-body);color:var(--parch)}
.quiz pre{margin:0 0 18px;font-size:14px}
.opt{display:flex;gap:12px;align-items:flex-start;margin:0 0 10px;padding:12px 16px;border:1px solid var(--line-soft);border-radius:8px;cursor:pointer;transition:border-color .15s ease,background-color .15s ease}
.opt:hover{border-color:var(--line-gold)}
.opt:has(input:checked){border-color:var(--gold);background:rgba(231,182,75,.08)}
.opt input{margin:6px 0 0;width:16px;height:16px;accent-color:var(--gold);flex:none}
.nav{display:flex;gap:10px;margin-top:22px}
.nav .btn:first-child{margin-right:auto}
.sides{display:none}
dialog{max-width:560px;width:calc(100% - 32px);max-height:calc(100dvh - 32px);overflow:auto;padding:26px;border:1px solid var(--line-gold);border-radius:12px;background:#121a30;color:var(--parch);font:16px/1.6 var(--f-body)}
dialog::backdrop{background:rgba(4,6,14,.72)}
dialog,dialog::backdrop{opacity:0;transition:opacity .15s ease,transform .15s ease,display .15s allow-discrete,overlay .15s allow-discrete}
dialog{transform:scale(calc(1 - .03*var(--mv)))}
dialog[open],dialog[open]::backdrop{opacity:1;transform:none;transition-duration:.22s;transition-timing-function:var(--ease)}
@starting-style{dialog[open]{opacity:0;transform:scale(calc(1 - .04*var(--mv)))}dialog[open]::backdrop{opacity:0}}
dialog h2{margin:0 0 10px;font:600 23px/1.3 var(--f-title)}
dialog p{margin:0 0 14px;color:var(--parch-dim)}
.sure{margin:0 0 14px;padding:0;border:0}
.sure legend{padding:0;color:var(--parch);font-weight:600}
.sure div{display:flex;flex-wrap:wrap;gap:0 18px}
.sure label{display:inline-flex;align-items:center;gap:8px;min-height:44px;color:var(--parch-dim);cursor:pointer}
.sure input{accent-color:var(--gold);width:16px;height:16px}
dialog .go{margin-top:20px}

/* the result */
.score{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 18px;margin:0 0 6px}
.score b{font:700 clamp(52px,10vw,80px)/1 var(--f-body);font-variant-numeric:lining-nums;color:var(--gold-bright)}
.score span{font:18px/1.5 var(--f-body);color:var(--parch-dim)}
.adv{margin:22px 0 26px;padding:0;list-style:none;font:17px/1.6 var(--f-body)}
.adv li{margin:0 0 10px;max-width:66ch}
.rq{border-top:1px solid var(--line-gold)}
.rq>summary{display:grid;grid-template-columns:1fr auto;gap:2px 16px;padding:15px 4px;cursor:pointer;list-style:none}
.rq>summary::-webkit-details-marker{display:none}
.rq>summary:hover .t{color:var(--gold-bright)}
.rq .t{font:600 18px/1.4 var(--f-title)}
.rq .p{font:15px/1.7 var(--f-mono);color:var(--gold);white-space:nowrap}
.rq .w{grid-column:1/-1;font:15px/1.5 var(--f-body);color:var(--parch-dim)}
.rq .in{padding:0 4px 26px;font:16px/1.6 var(--f-body);color:var(--parch-dim)}
.rq h3{margin:20px 0 6px;font:600 15px var(--f-title);color:var(--parch)}
.rq p{margin:0 0 10px;max-width:68ch}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.two>div{min-width:0}.two pre{max-height:460px}

@media(max-width:820px){
  .bar{flex-wrap:wrap;gap:8px 12px;padding:8px 10px}
  .bar .name{display:none}
  .qs{order:3;flex-basis:100%}
  .clock{flex:1}
  .sides{display:flex;border-bottom:1px solid var(--line-soft)}
  .sides button{flex:1;height:44px;border:0;border-bottom:2px solid transparent;background:none;font:600 15px var(--f-body);color:var(--parch-dim)}
  .sides button[aria-pressed=true]{color:var(--parch);border-color:var(--gold)}
  .split{grid-template-columns:1fr}
  .split[data-side=ask] .work,.split[data-side=work] .ask{display:none}
  .work{border-left:0}
  .ask{padding:18px 16px 50px}
  .acts{gap:8px;padding:10px}
  .acts .sp{flex-basis:100%}
  .acts .btn{padding:0 11px}
  #run,#submit{flex:1;text-align:center}
  .acts select{padding:0 4px}
  .two,.ask .io{grid-template-columns:1fr}
}
</style></head><body>
<main id="app" class="page" aria-live="polite"><p class="lead">One moment…</p></main>
<div id="room" hidden>
  <div class="bar"><span class="name" id="tname"></span><nav class="qs" id="qs" aria-label="Questions"></nav>
    <span class="clock" id="clock" role="timer" title="Time left"></span><button class="btn" id="finish">Finish</button></div>
  <div class="sides" id="sides"><button data-side="ask" aria-pressed="true">Question</button><button data-side="work" aria-pressed="false">Your answer</button></div>
  <div class="split" id="split" data-side="ask"><section class="ask" id="ask"></section>
    <section class="work"><div id="ed"></div>
      <div class="out" id="ownbox" hidden><label for="own">Your own input, as the program will read it</label><textarea class="own" id="own" spellcheck="false"></textarea></div>
      <div class="out" id="out" aria-live="polite" hidden></div>
      <div class="acts"><select id="lang" aria-label="Language"></select><label id="ownl"><input type="checkbox" id="ownon">Own input</label><button class="btn" id="reset">Start over</button><span class="sp"></span>
        <button class="btn" id="run" title="Ctrl or ⌘ + Enter">Run</button><button class="btn main" id="submit">Submit</button></div></section></div>
  <section class="quiz" id="quiz" hidden></section>
</div>
<dialog id="dlg" aria-labelledby="dlgh"></dialog>
<script src="/static/monaco/vs/loader.js"></script>
<script>
const $=id=>document.getElementById(id), app=$('app');
const back=(to,label)=>'<a class="back" href="'+to+'"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M19 12H5M11 6l-6 6 6 6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'+label+'</a>';
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const code=s=>esc(s).split(/(`[^`]+`)/).map(x=>/^`.+`$/s.test(x)?'<code>'+x.slice(1,-1)+'</code>':x.replace(/\*(\w[^*]*)\*/g,'<em>$1</em>')).join('');
const n=(k,one,many)=>k+' '+(k===1?one:many||one+'s');
// a statement: paragraphs apart by an empty line, and numbered lines
function prose(text){
  return text.split(/\n\s*\n/).map(p=>/^\d+\. /.test(p.trim())
    ? '<ol>'+p.trim().split(/\n(?=\d+\. )/).map(x=>'<li>'+code(x.replace(/^\d+\. /,''))+'</li>').join('')+'</ol>'
    : '<p>'+code(p)+'</p>').join('');
}
async function api(path, body){
  let r;
  try{ r=await fetch('/api/test'+path, body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}); }
  catch(e){ throw new Error('The server could not be reached. Your text is still here; try again.'); }
  if(r.status===401){ location.href='/login'; throw new Error('Please log in again.'); }
  const d=await r.json().catch(()=>({}));
  if(!r.ok) throw Object.assign(new Error(d.error||'Something went wrong. Try again.'),{status:r.status,data:d});
  return d;
}

// ===== choosing =====
let home=null;
async function showHome(){
  let d;
  for(;;){
    try{ d=await api(''); break; }
    catch(e){
      if(e.status!==429&&!(e.data&&e.data.wait)){ app.innerHTML=back('/','Back to Ekalavya')+'<p class="err">'+esc(e.message)+'</p><button class="btn" onclick="showHome()">Try again</button>'; return; }
      app.innerHTML='<p class="lead">Checking the answers of your last test…</p>'; await new Promise(r=>setTimeout(r,2500));
    }
  }
  if(d.running) return enter(d.running);
  home=d; $('room').hidden=true; app.hidden=false; document.title='Online test · Ekalavya';
  const row=(key,name,time,like,inside)=>'<section class="fmt"><button aria-expanded="false" data-open="'+key+'"><span class="n">'+esc(name)+'</span><span class="m">'+time+'</span><span class="l">'+esc(like)+'</span></button><div class="in" hidden>'+inside+'</div></section>';
  const pick=d.languages.length>1?'<label>Language<select data-lang>'+d.languages.map(l=>'<option value="'+l.key+'"'+(l.key===d.language?' selected':'')+'>'+esc(l.name)+'</option>').join('')+'</select></label>':'';
  const go=key=>'<div class="go"><button class="btn main" data-start="'+key+'">Start the clock</button>'+pick+'<label><input type="checkbox" data-full checked>Full screen</label></div><p class="err" hidden></p>';
  const num=(k,label,v,max,min)=>'<label>'+label+'<input type="number" name="'+k+'" value="'+v+'" min="'+(min||0)+'" max="'+max+'"></label>';
  app.innerHTML=back('/','Back to Ekalavya')+'<h1>Online test</h1>'+
    '<p class="lead">The timed test a company sends before it talks to you. Pick the kind on your invitation, or the one you know least. New questions each time, chosen for your weaker topics. Ekalavya stays out until the end, then goes through it with you.</p>'+
    d.formats.map(f=>row(f.key,f.name,f.minutes+' min','Like '+f.like+'. '+f.about,'<ul>'+f.rules.map(x=>'<li>'+code(x)+'</li>').join('')+'</ul>'+go(f.key))).join('')+
    row('surprise','Surprise me','60 to 90 min','You learn the format when the clock starts, as with a platform you have never seen.',go('surprise'))+
    row('custom','My invitation says…','your times','Any other platform: enter what the company told you.',
      '<form class="form" onsubmit="return false">'+num('minutes','Minutes',60,240,10)+num('code','Coding questions',2,6)+num('sql','SQL questions',0,4)+num('quiz','Multiple-choice questions',0,30)+
      '<label>Multiple choice about<select name="area"><option value="cs">Programming and computer science</option><option value="ml">Machine learning</option></select></label>'+
      '<label>You answer by<select name="answer"><option value="stdin">reading input and printing</option><option value="function">filling in a function</option></select></label>'+
      '<label>After a submission you see<select name="feedback"><option value="cases">which hidden cases passed</option><option value="count">how many hidden cases passed</option><option value="none">nothing until the end</option></select></label>'+
      '<label class="tick"><input type="checkbox" name="negative">Wrong choices cost points</label></form>'+go('custom'))+
    '<h2>One large task in levels</h2><p class="lead" style="margin:0">Some tests give you a single project that grows step by step over 90 minutes, such as CodeSignal\'s industry assessment. Practise those in <a href="/arena?labs=1">Labs</a>: “A bank in levels” and “In-memory database” work that way, with a clock.</p>'+
    (d.write.ready?'<h2>New questions</h2><p class="lead" style="margin:0 0 14px">Ekalavya can write more for you, on your weaker topics. One is only used if its hidden cases catch a typical mistake, slow code fails on the harder ones, and a second model reaches the same answers from the text alone. It takes a few minutes, and you can leave this page.</p>'+
      '<div class="go"><label>Kind<select id="wkind">'+Object.entries(d.write.kinds).map(([k,v])=>'<option value="'+k+'">'+esc(v)+'</option>').join('')+'</select></label><button class="btn" id="wgo">Write one</button></div><p class="lead" id="wsay" role="status" style="margin:12px 0 0"></p>':'')+
    (d.missing.length?'<h2>More languages</h2><p class="lead" style="margin:0">Not installed on this computer yet. '+d.missing.map(esc).join('. ')+'. Then restart Ekalavya.</p>':'')+
    (d.results.length?'<h2>Your tests</h2><table class="past"><tbody>'+d.results.map(r=>'<tr><td><a href="/test?result='+r.id+'"><span>'+esc(r.name)+'</span><span class="d">'+day(r.started_at)+'</span><span class="s">'+Math.round(r.score)+'</span></a></td></tr>').join('')+'</tbody></table>':'');
  wrote(d.write);
}
let watching=0;
function wrote(w){
  const s=$('wsay'); if(!s) return; clearTimeout(watching);
  const have=w.written?n(w.written,'question')+' written for you, '+(w.new?w.new+' not asked yet.':'all asked by now.'):'';
  $('wgo').disabled=w.state==='writing';
  s.textContent=w.state==='writing'?w.step+'…':(w.state==='done'?(w.done?'Added '+n(w.done,'question')+'. ':'No draft was good enough this time, so nothing was added. Try again. '):'')+have;
  if(w.state==='writing') watching=setTimeout(()=>api('/written').then(wrote).catch(()=>{ watching=setTimeout(()=>api('/written').then(wrote).catch(()=>{}),10000); }),4000);
}
const day=t=>new Date(t*1000).toLocaleDateString(undefined,{day:'numeric',month:'short',year:'numeric'});
app.addEventListener('click',async e=>{
  const b=e.target.closest('button'); if(!b) return;
  if(b.id==='wgo'){ b.disabled=true; try{ await api('/write',{kind:$('wkind').value}); wrote(await api('/written')); }catch(x){ $('wsay').textContent=x.message; b.disabled=false; } return; }
  if(b.dataset.drop){ b.disabled=true; try{ await api('/drop',{slug:b.dataset.drop}); b.textContent='It will not be asked again'; }catch(x){ b.disabled=false; } return; }
  if(b.dataset.open){
    const open=b.getAttribute('aria-expanded')==='true';
    app.querySelectorAll('[data-open]').forEach(x=>{ x.setAttribute('aria-expanded',x===b&&!open); x.nextElementSibling.hidden=!(x===b&&!open); });
  } else if(b.dataset.start){
    const box=b.closest('.in'), err=box.querySelector('.err'), f=box.querySelector('form'); let custom;
    if(f){ custom=Object.fromEntries(new FormData(f)); for(const k of ['minutes','code','sql','quiz']) custom[k]=parseInt(custom[k],10); custom.negative=!!f.negative.checked; }
    b.disabled=true; err.hidden=true;
    const full=box.querySelector('[data-full]').checked && document.documentElement.requestFullscreen ? document.documentElement.requestFullscreen().catch(()=>{}) : null;
    try{ const t=await api('/start',{format:b.dataset.start,custom,language:(box.querySelector('[data-lang]')||{}).value}); await full; enter(t); }
    catch(x){ if(document.fullscreenElement) document.exitFullscreen(); err.textContent=x.message; err.hidden=false; b.disabled=false; }
  }
});

// ===== the test =====
let T=null, at=0, skew=0, editor=null, filling=false, saveTimer=0, dirty=false, busy=false, ending=false, tick=0;
const outs={};      // what the last run showed, by question
const Q=()=>T.questions[at];
function enter(t){
  T=t; ending=false; dirty=false; for(const k in outs) delete outs[k]; skew=t.now*1000-Date.now(); app.hidden=true; $('room').hidden=false; $('tname').textContent=t.name; document.title=t.name+' · Ekalavya';
  clearInterval(tick); tick=setInterval(clock,500); clock();
  makeEditor(()=>show(t.at,true));
}
function clock(){
  const left=Math.max(0,Math.round((T.deadline*1000-Date.now()-skew)/1000)), c=$('clock');
  c.textContent=(left>=3600?Math.floor(left/3600)+':':'')+String(Math.floor(left%3600/60)).padStart(2,'0')+':'+String(left%60).padStart(2,'0');
  c.classList.toggle('low',left<300);
  if(!left&&!ending) end({},true);
}
function makeEditor(done){
  if(editor) return done();
  const plain=()=>{ const ta=document.createElement('textarea'); ta.spellcheck=false; ta.setAttribute('aria-label','Your answer'); $('ed').appendChild(ta); ta.addEventListener('input',typed);
    ta.addEventListener('paste',e=>{ if((e.clipboardData.getData('text')||'').length>200) note('pastes'); });
    editor={get:()=>ta.value,set:v=>{ta.value=v;},layout:()=>{}}; done(); };
  if(!window.require) return plain();
  window.MonacoEnvironment={getWorkerUrl:()=>URL.createObjectURL(new Blob(["self.MonacoEnvironment={baseUrl:'"+location.origin+"/static/monaco/'};importScripts('"+location.origin+"/static/monaco/vs/base/worker/workerMain.js');"],{type:'text/javascript'}))};
  require.config({paths:{vs:'/static/monaco/vs'}});
  require(['vs/editor/editor.main'],()=>{
    monaco.editor.defineTheme('ek',{base:'vs-dark',inherit:true,rules:[],colors:{'editor.background':'#0a1018'}});
    // no suggestions: most test editors have none
    const m=monaco.editor.create($('ed'),{value:'',language:'python',theme:'ek',fontSize:matchMedia('(pointer:coarse)').matches?16:14,minimap:{enabled:false},scrollBeyondLastLine:false,automaticLayout:true,
      fontFamily:"'JetBrains Mono',monospace",quickSuggestions:false,suggestOnTriggerCharacters:false,wordBasedSuggestions:'off',parameterHints:{enabled:false},ariaLabel:'Your answer'});
    m.onDidChangeModelContent(typed);
    m.onDidPaste(e=>{ if(m.getModel().getValueLengthInRange(e.range)>200) note('pastes'); });
    m.addCommand(monaco.KeyMod.CtrlCmd|monaco.KeyCode.Enter,()=>$('run').click());
    editor={get:()=>m.getValue(),set:(v,l)=>{ monaco.editor.setModelLanguage(m.getModel(),l); m.setValue(v); },layout:()=>m.layout()}; done();
  },plain);
}
function typed(){ if(filling||!T||ending) return; Q().draft=editor.get(); dirty=true; clearTimeout(saveTimer); saveTimer=setTimeout(save,1200); marks(); }
function note(what){ if(T&&!ending) api('/note',{id:T.id,what}).catch(()=>{}); }
async function save(){
  clearTimeout(saveTimer); if(!T||ending) return;
  const q=Q(); dirty=false;
  try{ await api('/save',q.kind==='quiz'?{id:T.id,n:at,choice:q.choice,clear:q.choice===null}:{id:T.id,n:at,answer:q.draft}); }
  catch(e){ if(e.data&&e.data.over) return leave(T.id); dirty=true; saveTimer=setTimeout(save,4000); }
}
function marks(){
  $('qs').innerHTML=T.questions.map((q,i)=>{ const done=q.kind==='quiz'?q.choice!==null:q.tries.length>0;
    return '<button data-q="'+i+'" aria-current="'+(i===at)+'" class="'+(done?'done':'')+'" aria-label="Question '+(i+1)+(done?', answered':'')+'">'+(i+1)+'</button>'; }).join('');
}
function show(i,first){
  if(!first&&dirty) save();
  at=i; const q=Q(), quiz=q.kind==='quiz'; marks();
  const b=$('qs').children[i]; if(b) b.scrollIntoView({block:'nearest',inline:'nearest'});
  $('quiz').hidden=!quiz; $('split').hidden=$('sides').hidden=quiz;
  if(quiz) drawQuiz(q); else drawTask(q);
  if(!first) save();   // tells the server which question is on the screen
}
function drawQuiz(q){
  $('quiz').innerHTML='<div class="q"><p class="pts">'+n(q.points,'point')+(T.negative?', wrong costs '+q.points/4:'')+'</p><h1>'+code(q.q)+'</h1>'+(q.code?'<pre>'+esc(q.code)+'</pre>':'')+
    '<div role="radiogroup" aria-label="Answers">'+q.options.map((o,k)=>'<label class="opt"><input type="radio" name="o" value="'+k+'"'+(q.choice===k?' checked':'')+'><span>'+code(o)+'</span></label>').join('')+'</div>'+
    '<div class="nav"><button class="btn" data-clear'+(q.choice===null?' disabled':'')+'>Clear</button>'+(at<T.questions.length-1?'<button class="btn main" data-next>Next</button>':'')+'</div></div>';
  $('quiz').scrollTop=0;
}
$('quiz').addEventListener('change',e=>{ Q().choice=+e.target.value; $('quiz').querySelector('[data-clear]').disabled=false; marks(); save(); });
$('quiz').addEventListener('click',e=>{
  if(e.target.closest('[data-next]')) show(at+1);
  if(e.target.closest('[data-clear]')){ Q().choice=null; save(); drawQuiz(Q()); marks(); }
});
const cell=v=>v===null?'NULL':v;
const table=(name,cols,rows)=>'<div class="tbl"><table>'+(name?'<caption>'+esc(name)+'</caption>':'')+'<thead><tr>'+cols.map(c=>'<th>'+esc(c)+'</th>').join('')+'</tr></thead><tbody>'+
  rows.map(r=>'<tr>'+r.map(v=>'<td>'+esc(cell(v))+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
function drawTask(q){
  let h='<h1>'+esc(q.title)+'</h1><p class="pts">'+n(q.points,'point')+(q.kind==='fix'?', the code has a bug':'')+'</p>'+prose(q.statement);
  if(q.language==='sql'){
    const columns=t=>{ const m=q.schema.match(new RegExp('CREATE TABLE '+t+'\\s*\\(([^;]*)\\)','i')); return m?m[1].split(',').map(x=>x.trim().split(/\s+/)[0]):[]; };
    h+='<h2>Tables</h2><pre>'+esc(q.schema.trim())+'</pre><h2>Example</h2>'+Object.entries(q.tables).map(([t,r])=>table(t,columns(t),r)).join('')+
      '<h2>Expected result</h2>'+table('',q.samples[0].output.columns,q.samples[0].output.rows)+(q.why?'<p>'+code(q.why)+'</p>':'');
  } else {
    if(q.input_format.length) h+='<h2>Input</h2><ul>'+q.input_format.map(x=>'<li>'+code(x)+'</li>').join('')+'</ul>';
    h+='<h2>'+(q.input_format.length?'Output':'Return')+'</h2><p>'+code(q.output_format)+'</p><h2>Limits</h2><ul>'+q.limits.map(x=>'<li>'+code(x)+'</li>').join('')+'</ul>'+
      q.samples.map((s,i)=>'<h2>Example '+(i+1)+'</h2><div class="io"><div><span>Input</span><pre>'+esc(s.input)+'</pre></div><div><span>'+(q.input_format.length?'Output':'Returns')+'</span><pre>'+esc(s.output)+'</pre></div></div>').join('')+
      (q.why?'<p>'+code(q.why)+'</p>':'');
  }
  $('ask').innerHTML=h; $('ask').scrollTop=0;
  filling=true; editor.set(q.draft,q.language); filling=false;
  $('lang').hidden=q.languages.length<2; $('lang').innerHTML=q.languages.map(l=>'<option value="'+l.key+'"'+(l.key===q.language?' selected':'')+'>'+esc(l.name)+'</option>').join('');
  const own=T.answer==='stdin'&&q.language!=='sql'; $('ownl').hidden=!own; $('ownbox').hidden=!own||!$('ownon').checked;
  if(own&&q.own===undefined) q.own=q.samples[0].input; $('own').value=q.own||'';
  out(outs[at]||''); buttons();
}
function buttons(){ $('run').disabled=$('submit').disabled=$('lang').disabled=busy; }
// each language keeps its own draft; questions not begun yet open in the new one too
$('lang').addEventListener('change',async e=>{
  const q=Q(), i=at, to=e.target.value; clearTimeout(saveTimer); dirty=false; busy=true; buttons();
  try{ const t=await api('/language',{id:T.id,n:i,language:to,answer:q.draft}); if(!t.questions) return leave(T.id);
    t.questions.forEach((x,k)=>{ x.own=T.questions[k].own; if(k!==i&&x.language===T.questions[k].language) x.draft=T.questions[k].draft; }); T.questions=t.questions; outs[i]=''; busy=false; show(at,true); }
  catch(x){ busy=false; if(x.data&&x.data.over) return leave(T.id); e.target.value=q.language; buttons(); out('<p class="err" style="margin:0">'+esc(x.message)+'</p>'); }
});
function out(html){ outs[at]=html; $('out').innerHTML=html; $('out').hidden=!html; }
function side(s){ $('split').dataset.side=s; $('sides').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.side===s)); if(s==='work'&&editor) editor.layout(); }
$('sides').addEventListener('click',e=>{ const b=e.target.closest('button'); if(b) side(b.dataset.side); });
$('qs').addEventListener('click',e=>{ const b=e.target.closest('button'); if(b) show(+b.dataset.q); });
$('ownon').addEventListener('change',e=>{ $('ownbox').hidden=!e.target.checked; });
$('own').addEventListener('input',e=>{ Q().own=e.target.value; });
$('reset').addEventListener('click',()=>ask('Put the editor back to how this question started?','What you wrote for it is lost. Submissions stay.','Start over',()=>{ const q=Q(); q.draft=q.starter; filling=true; editor.set(q.draft,q.language); filling=false; save(); marks(); }));
async function work(label,fn){
  if(busy) return; busy=true; buttons(); const i=at; out('<p>'+label+'</p>');
  let html; clearTimeout(saveTimer); dirty=false;
  try{ html=await fn(Q()); }
  catch(e){ if(e.data&&e.data.over){ busy=false; return leave(T.id); } html='<p class="err" style="margin:0">'+esc(e.message)+'</p>'; }
  busy=false; if(ending) return; outs[i]=html; buttons(); marks(); if(i===at) out(html);
}
const shown=v=>v&&v.columns?table('',v.columns,v.rows):'<pre>'+esc(v===''||v==null?'(nothing)':v)+'</pre>';
const said=r=>(r.timed_out?'<p class="no">Stopped: out of time.</p>':r.error?'<pre>'+esc(r.error)+'</pre>':'');
$('run').addEventListener('click',()=>work('Running…',async q=>{
  const own=!$('ownl').hidden&&$('ownon').checked, d=await api('/run',Object.assign({id:T.id,n:at,answer:q.draft},own?{input:q.own}:{}));
  const b=d.own?d:d.cases[0]; if(b.build) return '<b class="no">It does not compile</b><pre>'+esc(b.error)+'</pre>';
  if(d.own) return '<b>Your input</b>'+said(d)+'<p>Printed in '+d.seconds.toFixed(2)+' s:</p>'+shown(d.got);
  return d.cases.map((c,i)=>'<div><b class="'+(c.ok?'ok':'no')+'">Example '+(i+1)+(c.ok?': right':': wrong')+'</b></div>'+
    (c.ok?'':said(c)+(c.timed_out||(c.error&&T.answer!=='stdin')?'':'<p>Your answer:</p>'+shown(c.got)))+(c.stdout?'<p>You also printed:</p><pre>'+esc(c.stdout)+'</pre>':'')).join('')+
    (d.cases.every(c=>c.ok)?'<p>The examples pass. They do not count: submit to run the hidden cases.</p>':'');
}));
$('submit').addEventListener('click',()=>work(T.feedback==='none'?'Sending…':'Running the hidden cases…',async q=>{
  const d=await api('/submit',{id:T.id,n:at,answer:q.draft}); q.tries.push(d); const best=Math.max(...q.tries.map(t=>t.passed||0));
  if(T.feedback==='none') return '<p><b>Received.</b> You can still change your answer and submit again. The last one counts.</p>';
  if(d.build) return '<b class="no">It does not compile, so no hidden case passes</b><pre>'+esc(d.build)+'</pre>'+(best?'<p>Your best submission still counts ('+best+').</p>':'');
  return '<p><b class="'+(d.passed===d.total?'ok':'no')+'">'+d.passed+' of '+d.total+' hidden cases pass.</b>'+(q.tries.length>1&&best>d.passed?' An earlier submission did better ('+best+'); the better one counts.':'')+'</p>'+
    (d.cases?'<ul class="marks">'+d.cases.map((c,i)=>'<li class="'+(c.ok?'ok':'no')+'">'+(i+1)+' '+(c.ok?'passed':c.slow?'too slow':'failed')+'</li>').join('')+'</ul>':'');
}));

// leaving: a real platform would have noticed
document.addEventListener('visibilitychange',()=>{ if(!T||ending) return; if(document.hidden) note('away'); else clock(); });
addEventListener('pagehide',()=>{ if(T&&!ending&&dirty) fetch('/api/test/save',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({id:T.id,n:at,answer:Q().draft})}); });

function ask(title,text,yes,then,more){
  const d=$('dlg'); d.innerHTML='<h2 id="dlgh">'+esc(title)+'</h2><p>'+esc(text)+'</p>'+(more||'')+'<div class="go"><button class="btn main" data-yes>'+esc(yes)+'</button><button class="btn" data-no>Keep going</button></div>';
  d.querySelector('[data-no]').onclick=()=>d.close(); d.querySelector('[data-yes]').onclick=()=>{ const f=d.querySelectorAll('input:checked'); d.close(); then(f); }; d.showModal();
}
$('finish').addEventListener('click',()=>{
  const open=T.questions.filter(q=>q.kind==='quiz'?q.choice===null:!q.tries.length&&q.draft.trim()===q.starter.trim()).length;
  const tasks=T.questions.map((q,i)=>[q,i]).filter(([q])=>q.kind!=='quiz'&&(q.tries.length||q.draft.trim()!==q.starter.trim()));
  ask('Finish the test?',(open?n(open,'question has','questions have')+' no answer yet. ':'')+'What is in the editor is handed in, and the clock stops.','Finish and see the result',
    f=>end(Object.fromEntries([...f].map(x=>[x.name,+x.value]))),
    tasks.length?'<p style="margin:0 0 6px">Before you see the result: how sure are you of each answer?</p>'+tasks.map(([q,i])=>'<fieldset class="sure"><legend>'+esc(q.title)+'</legend><div>'+
      ['Guessing','Fairly sure','Certain'].map((x,k)=>'<label><input type="radio" name="'+i+'" value="'+(k+1)+'"'+(k===1?' checked':'')+'>'+x+'</label>').join('')+'</div></fieldset>').join(''):'');
});
async function end(sure,late){
  if(ending) return; clearTimeout(saveTimer);
  const q=Q(), last=q.kind==='quiz'?null:{id:T.id,n:at,answer:q.draft};
  ending=true; clearInterval(tick); if($('dlg').open) $('dlg').close();
  if(last) for(let i=0;i<3;i++){ try{ await api('/save',last); break; }catch(e){ if(e.data&&e.data.over) break; await new Promise(r=>setTimeout(r,1000)); } }
  leave(T.id,sure,late);
}
async function leave(id,sure,late){
  ending=true; clearInterval(tick); if(document.fullscreenElement) document.exitFullscreen().catch(()=>{});
  $('room').hidden=true; app.hidden=false; app.innerHTML='<h1>'+(late?'Time is up':'The test is over')+'</h1><p class="lead">Your answers are being checked against the hidden cases. This can take a minute.</p>';
  for(let i=0;;i++){
    try{ const r=await api('/finish',{id,sure:sure||{}}); T=null; history.replaceState(null,'','/test?result='+id); return showResult(r); }
    catch(e){ if(i>60||(e.status&&e.status!==429&&e.status!==503&&!(e.data&&e.data.wait))){ app.innerHTML='<h1>The test is over</h1><p class="lead">Your answers are saved, but checking them failed: '+esc(e.message)+'</p><button class="btn main" onclick="location.href=\'/test\'">Try again</button>'; return; } await new Promise(r=>setTimeout(r,2500)); }
  }
}

// ===== the result =====
function showResult(r){
  document.title='Result · Ekalavya'; $('room').hidden=true; app.hidden=false; scrollTo(0,0);
  const mins=s=>Math.max(1,Math.round(s/60))+' min';
  const flags=[r.away?'left the page '+n(r.away,'time'):'',r.pastes?'pasted '+n(r.pastes,'large block'):''].filter(Boolean).join(' and ');
  const wrongOne=q=>q.own?'<p>Ekalavya wrote this question for you. <button class="btn" data-drop="'+esc(q.own)+'">Something is wrong with it: never ask it again</button></p>':'';
  const item=q=>{
    if(q.kind==='quiz') return '<details class="rq"><summary><span class="t">'+(q.n+1)+'. '+code(q.q)+'</span><span class="p">'+q.points+' of '+q.of+'</span><span class="w '+(q.right?'ok':q.chose===null?'':'no')+'">'+(q.right?'Right':q.chose===null?'No answer':'Wrong')+'</span></summary><div class="in">'+
      (q.code?'<pre>'+esc(q.code)+'</pre>':'')+(q.right?'':'<p>'+(q.chose===null?'':'You chose: '+code(q.chose)+'. ')+'The answer: '+code(q.answer)+'.</p>')+'<p>'+code(q.why)+'</p>'+wrongOne(q)+'</div></details>';
    const c=q.correct, f=q.fast;
    const how=!q.tries?'No answer':q.build?'Did not compile':q.points===q.of?'Everything right':[c[0]+' of '+c[1]+' correctness cases',f[1]?f[0]+' of '+f[1]+' large cases'+(q.slow&&f[0]<f[1]?', too slow':''):''].filter(Boolean).join(', ');
    return '<details class="rq"><summary><span class="t">'+(q.n+1)+'. '+esc(q.title)+'</span><span class="p">'+q.points+' of '+q.of+'</span><span class="w">'+how+'. '+(q.seconds<5?'':mins(q.seconds)+' (about '+q.minutes+' is usual). ')+esc(q.topic)+'</span></summary><div class="in">'+
      '<h3>The idea</h3><p>'+code(q.idea)+'</p>'+(q.build?'<h3>The compiler said</h3><pre>'+esc(q.build)+'</pre>':'')+(q.miss?'<h3>A case that failed</h3><pre>'+esc(q.miss.input.trimEnd()+'\n\nexpected: '+q.miss.expected+'\nyours:    '+q.miss.got)+'</pre>':'')+
      '<div class="two"><div><h3>Your answer'+(q.language==='SQL'?'':' in '+esc(q.language))+'</h3><pre>'+esc(q.answer||'(none)')+'</pre></div><div><h3>One good solution'+(q.solution_language===q.language?'':' (in '+esc(q.solution_language)+')')+'</h3><pre>'+esc(q.solution)+'</pre></div></div><h3>The question</h3>'+prose(q.statement)+wrongOne(q)+'</div></details>';
  };
  app.innerHTML=back('/test','All tests')+'<div class="score"><b>'+Math.round(r.score)+'</b><span>of 100 · '+esc(r.name)+', '+mins(r.used)+' of '+r.minutes+'</span></div>'+
    '<ul class="adv">'+r.advice.map(x=>'<li>'+esc(x)+'</li>').join('')+(flags?'<li>You '+flags+'. Many platforms report that to the company.</li>':'')+'</ul>'+
    '<div class="go"><a class="btn main" style="display:inline-flex;align-items:center;text-decoration:none" href="/arena?test='+r.id+'">Go through it with Ekalavya</a><a class="btn" style="display:inline-flex;align-items:center;text-decoration:none" href="/">Back to the forest</a></div>'+
    '<h2>Question by question</h2>'+r.questions.map(item).join('')+'<p class="lead" style="margin-top:22px">Every question you answered now counts in your Forest, and the topics come back in your reviews: soon where you slipped, later where you did well.</p>';
}
const wanted=new URLSearchParams(location.search).get('result');
if(wanted) api('/result/'+encodeURIComponent(wanted)).then(showResult).catch(e=>{ app.innerHTML=back('/test','All tests')+'<p class="err">'+esc(e.message)+'</p>'; });
else showHome();
</script></body></html>"""
