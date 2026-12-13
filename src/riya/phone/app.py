"""The phone app: one calm page, a manifest and a service worker (installable, offline shell)."""

from __future__ import annotations

import json
import struct
import zlib

MANIFEST = {
    "name": "RIYA", "short_name": "RIYA", "start_url": "/", "scope": "/", "display": "standalone",
    "background_color": "#fbfaf8", "theme_color": "#1c1c1c", "description": "Use RIYA on your computer from your phone.",
    "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}],
}

SERVICE_WORKER = """
const CACHE = 'riya-shell-v1';
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(['/', '/manifest.webmanifest', '/icon-192.png']))); self.skipWaiting(); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))); self.clients.claim(); });
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (url.pathname.startsWith('/api/')) return;            // data is never cached (not even offline)
  if (e.request.method !== 'GET') return;
  e.respondWith(fetch(e.request).catch(() => caches.match('/')));  // offline: the shell, which says "not connected"
});
"""


def icon_png(size: int) -> bytes:
    """A plain dark square with a pale ring, built without any imaging library."""

    rows = []
    centre, outer, inner = (size - 1) / 2, size * 0.34, size * 0.22

    for y in range(size):
        row = bytearray([0])

        for x in range(size):
            distance = ((x - centre) ** 2 + (y - centre) ** 2) ** 0.5
            row += bytes((236, 232, 224) if inner <= distance <= outer else (28, 28, 28))

        rows.append(bytes(row))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


PAGE = r"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name=theme-color content="#1c1c1c"><link rel=manifest href=/manifest.webmanifest>
<link rel=icon href=/icon-192.png><link rel=apple-touch-icon href=/icon-192.png><title>RIYA</title>
<style>
*{box-sizing:border-box}body{margin:0;font:17px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#1c1c1c;background:#fbfaf8;padding-bottom:84px}
main{max-width:640px;margin:0 auto;padding:18px 16px}h1{font-size:22px;margin:4px 0 14px;font-weight:600}h2{font-size:16px;margin:22px 0 8px}
nav{position:fixed;bottom:0;left:0;right:0;display:flex;background:#fff;border-top:1px solid #e4e0d8;padding-bottom:env(safe-area-inset-bottom)}
nav button{flex:1;background:none;border:0;padding:14px 2px;font:inherit;font-size:13px;color:#777}nav button.on{color:#000;font-weight:600;border-top:2px solid #000;margin-top:-1px}
button,input,select{font:inherit}input{width:100%;border:1px solid #cfc9bc;border-radius:8px;padding:12px;background:#fff}
.btn{background:#1c1c1c;color:#fff;border:0;border-radius:8px;padding:12px 16px}.quiet{background:none;color:#1c1c1c;border:1px solid #cfc9bc;border-radius:8px;padding:10px 14px}
.card{border-bottom:1px solid #ece8e0;padding:12px 0}.muted{color:#777;font-size:14px}pre{white-space:pre-wrap;background:#f1eee8;padding:10px;border-radius:8px;font-size:13px}
#log{white-space:pre-wrap;margin-top:12px}.tiles{display:grid;grid-template-columns:1fr 1fr;gap:10px}.tiles button{padding:18px 10px;border-radius:10px;background:#fff;border:1px solid #e4e0d8}
#mic{width:100%;padding:22px;border-radius:14px;background:#1c1c1c;color:#fff;border:0;font-size:18px;touch-action:none;user-select:none;-webkit-user-select:none}
#mic.rec{background:#9a2c2c}.row{display:flex;gap:8px;margin:10px 0}.row input{flex:1}img{max-width:100%;border-radius:8px}
</style></head><body><main id=app></main><nav id=nav hidden></nav>
<script>
const $=id=>document.getElementById(id);
const TABS=[['chat','Chat'],['approvals','Approvals'],['changes','Changes'],['auto','Automations'],['devices','Devices'],['quick','Quick']];
async function api(method,url,body,raw){
  const opt={method,credentials:'same-origin',headers:{'X-Riya-Phone':'1'}};
  if(raw){opt.body=raw;opt.headers['Content-Type']=raw.type||'application/octet-stream'}
  else if(body){opt.body=JSON.stringify(body);opt.headers['Content-Type']='application/json'}
  const r=await fetch(url,opt);let j={};try{j=await r.json()}catch(e){}
  if(r.status===401&&!url.includes('pair')){showPair();throw new Error('Not paired')}
  if(!r.ok)throw new Error(j.error||('Error '+r.status));return j}
function esc(t){return String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function showPair(msg){
  $('nav').hidden=true;
  $('app').innerHTML='<h1>RIYA</h1><p>Pair this phone with your computer. On the computer run <b>riya phone</b>, then scan the QR code, or type the 6-digit code here.</p>'+
  '<div class=row><input id=code inputmode=numeric placeholder="6-digit code" maxlength=6><button class=btn onclick="pair($(\'code\').value)">Pair</button></div>'+
  '<p id=msg class=muted>'+(msg||'')+'</p>'}
async function pair(secret){
  try{await api('POST','/api/pair',{secret,name:navigator.userAgent.includes('iPhone')?'iPhone':navigator.userAgent.includes('Android')?'Android phone':'Phone'});
    if(location.pathname.startsWith('/p/'))history.replaceState(null,'','/');start()}
  catch(e){showPair(esc(e.message))}}
function nav(tab){TABS.forEach(([k])=>0);$('nav').innerHTML=TABS.map(([k,l])=>'<button class="'+(k===tab?'on':'')+'" onclick="go(\''+k+'\')">'+l+'</button>').join('');$('nav').hidden=false}
async function go(tab){nav(tab);try{await VIEWS[tab]()}catch(e){if(e.message!=='Not paired')$('app').innerHTML='<p class=muted>'+esc(e.message)+'</p>'}}
const VIEWS={
 async chat(){$('app').innerHTML='<h1>Chat</h1><button id=mic>Hold to talk</button><div class=row><input id=goal placeholder="What should RIYA do?"><button class=btn onclick="send()">Go</button></div>'+
  '<label class=muted><input type=checkbox id=laptop style="width:auto"> also speak the reply on the computer</label><div id=log></div>';
  const m=$('mic');m.onpointerdown=e=>{e.preventDefault();rec()};m.onpointerup=m.onpointercancel=m.onpointerleave=()=>stopRec();
  $('goal').onkeydown=e=>{if(e.key==='Enter')send()};setTimeout(autoListen,300)},
 async approvals(){const h=(await api('GET','/api/holds')).filter(x=>x.status==='pending');
  $('app').innerHTML='<h1>Approvals</h1>'+(h.length?h.map(x=>'<div class=card><b>'+esc(x.summary)+'</b><div class=muted>from '+esc(x.source)+'</div>'+(x.preview?'<pre>'+esc(x.preview)+'</pre>':'')+
   '<button class=btn onclick="act(\'/api/holds/'+x.id+'/approve\',\'approvals\')">Approve</button> <button class=quiet onclick="act(\'/api/holds/'+x.id+'/deny\',\'approvals\')">Reject</button></div>').join(''):'<p class=muted>Nothing is waiting for you.</p>')},
 async changes(){const c=(await api('GET','/api/changes')).reverse();
  $('app').innerHTML='<h1>Changes</h1>'+(c.length?c.map(x=>'<div class=card><b>'+esc(x.op)+'</b> '+esc(x.target)+'<div class=muted>'+esc(x.provider)+' - '+esc(x.status)+'</div>'+
   (x.undo&&x.status==='applied'?'<button class=quiet onclick="act(\'/api/changes/'+x.id+'/undo\',\'changes\')">Undo</button>':'')+'</div>').join(''):'<p class=muted>No changes yet.</p>')},
 async auto(){const a=await api('GET','/api/automations');const names=Object.keys(a);
  $('app').innerHTML='<h1>Automations</h1>'+(names.length?names.map(n=>{const e=a[n];return '<div class=card><b>'+esc(n)+'</b> <span class=muted>'+esc(e.trigger.type)+(e.enabled===false?' - paused':'')+'</span><div class=muted>'+esc(e.goal||('chain of '+e.chain.length))+'</div>'+
   '<button class=quiet onclick="act(\'/api/automations/'+n+'/run\',\'auto\')">Run now</button> <button class=quiet onclick="act(\'/api/automations/'+n+(e.enabled===false?'/resume':'/pause')+'\',\'auto\')">'+(e.enabled===false?'Resume':'Pause')+'</button></div>'}).join(''):'<p class=muted>None yet. Add one on the computer with riya auto add.</p>')},
 async devices(){const d=await api('GET','/api/devices');const peers=Object.values(d.peers);
  $('app').innerHTML='<h1>Devices</h1><p>This computer: <b>'+esc(d.me.name)+'</b> ('+esc(d.me.os)+')</p><h2>Other RIYA devices</h2>'+(peers.length?peers.map(p=>'<div class=card>'+esc(p.name)+' <span class=muted>'+esc(p.host)+'</span></div>').join(''):'<p class=muted>None paired.</p>')},
 async quick(){const s=await api('GET','/api/status');
  $('app').innerHTML='<h1>Quick</h1><p class=muted>Battery '+esc(s.battery)+' - volume '+esc(s.volume)+'</p><div class=tiles>'+
  [['volume_up','Volume up'],['volume_down','Volume down'],['mute','Mute / unmute'],['lock','Lock the computer'],['battery','Battery'],['screenshot','Show the screen']].map(([k,l])=>'<button onclick="quick(\''+k+'\')">'+l+'</button>').join('')+'</div><div id=out class=muted style="margin-top:14px"></div>'}
};
async function act(url,tab){try{await api('POST',url,{})}catch(e){alert(e.message)}go(tab)}
async function quick(a){const o=$('out');o.textContent='...';
  try{if(a==='screenshot'){o.innerHTML='<img src="/api/screenshot?'+Date.now()+'">';return}
   const j=await api('POST','/api/quick',{action:a});o.textContent=j.message;go('quick')}catch(e){o.textContent=e.message}}
async function send(){unlockAudio();const g=$('goal').value.trim();if(!g)return;$('goal').value='';const L=$('log');L.textContent='Working...';
  const {job}=await api('POST','/api/do',{goal:g,speak_on_laptop:$('laptop').checked});let seen=0,lines=[];
  for(;;){const j=await api('GET','/api/jobs/'+job+'?since='+seen);seen=j.event_count;
   j.events.forEach(ev=>{if(ev.kind==='call')lines.push('> '+ev.tool);if(ev.kind==='result')lines.push(ev.ok?'  done':'  failed')});
   if(j.pending&&!j.answering){j.answering=1;L.innerHTML='<b>'+esc(j.pending.prompt)+'</b><div class=row><button class=btn id=y>Approve</button><button class=quiet id=n>Reject</button></div>';
     await new Promise(res=>{$('y').onclick=async()=>{await api('POST','/api/jobs/'+job+'/confirm',{approve:true});res()};$('n').onclick=async()=>{await api('POST','/api/jobs/'+job+'/confirm',{approve:false});res()}})}
   else if(j.status==='running')L.textContent=lines.join('\n')||'Working...';
   if(j.status!=='running'){L.textContent=j.summary||'Done.';speak(j.summary);break}
   await new Promise(r=>setTimeout(r,700))}}
let player=null;
function unlockAudio(){if(!player){player=new Audio();player.src='data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAESsAACJWAAACABAAZGF0YQAAAAA=';player.play().catch(()=>{})}}
async function speak(t){if(!t)return;
  try{const r=await fetch('/api/speak',{method:'POST',credentials:'same-origin',headers:{'X-Riya-Phone':'1','Content-Type':'application/json'},body:JSON.stringify({text:t})});
   if(!r.ok)throw new Error('no voice');unlockAudio();player.src=URL.createObjectURL(await r.blob());await player.play()}
  catch(e){if('speechSynthesis' in window){speechSynthesis.cancel();speechSynthesis.speak(new SpeechSynthesisUtterance(t))}}}
let recorder,chunks=[],stream;
async function rec(){unlockAudio();const L=$('log');
  if(!navigator.mediaDevices||!window.MediaRecorder){L.textContent='This browser cannot record here. Open the HTTPS address and allow the microphone.';return}
  try{stream=await navigator.mediaDevices.getUserMedia({audio:true})}catch(e){L.textContent='Microphone blocked: '+e.message;return}
  chunks=[];recorder=new MediaRecorder(stream);recorder.ondataavailable=e=>chunks.push(e.data);
  recorder.onstop=async()=>{stream.getTracks().forEach(t=>t.stop());$('mic').classList.remove('rec');$('mic').textContent='Hold to talk';
    const blob=new Blob(chunks,{type:recorder.mimeType||'audio/webm'});if(blob.size<1500){L.textContent='Too short. Hold the button while you speak.';return}
    L.textContent='Listening...';try{const j=await api('POST','/api/audio',null,blob);$('goal').value=j.text;if(j.text)send();else L.textContent='I did not catch that.'}catch(e){L.textContent=e.message}};
  recorder.start();$('mic').classList.add('rec');$('mic').textContent='Listening... release to send'}
function stopRec(){if(recorder&&recorder.state==='recording')recorder.stop()}
// Hands-free: when the app opens (or comes back to the front) it starts listening by itself, as far as the
// browser allows, and stops when you stop talking. Browsers only allow this once the microphone has been
// allowed for this address; the first time, tap the button once and choose Allow.
let auto=false;
async function autoListen(){
  if(auto||!navigator.mediaDevices||!window.MediaRecorder||!$('mic'))return;auto=true;
  try{
    if(navigator.permissions){const p=await navigator.permissions.query({name:'microphone'});if(p.state!=='granted'){$('log').textContent='Tap and hold the button once to allow the microphone. After that RIYA listens as soon as you open it.';auto=false;return}}
    stream=await navigator.mediaDevices.getUserMedia({audio:true});
    const ctx=new (window.AudioContext||window.webkitAudioContext)();const src=ctx.createMediaStreamSource(stream);const an=ctx.createAnalyser();an.fftSize=1024;src.connect(an);
    const buf=new Uint8Array(an.fftSize);chunks=[];recorder=new MediaRecorder(stream);recorder.ondataavailable=e=>chunks.push(e.data);
    $('mic').classList.add('rec');$('mic').textContent='Listening... just speak';$('log').textContent='';
    recorder.onstop=async()=>{stream.getTracks().forEach(t=>t.stop());ctx.close();$('mic').classList.remove('rec');$('mic').textContent='Hold to talk';auto=false;
      const blob=new Blob(chunks,{type:recorder.mimeType||'audio/webm'});if(blob.size<2500){$('log').textContent='';return}
      $('log').textContent='Listening...';try{const j=await api('POST','/api/audio',null,blob);if(j.text){$('goal').value=j.text;send()}else $('log').textContent='I did not catch that.'}catch(e){$('log').textContent=e.message}};
    recorder.start();let spoke=0,quiet=0,t0=Date.now();
    const tick=()=>{if(!recorder||recorder.state!=='recording')return;an.getByteTimeDomainData(buf);let m=0;for(const v of buf)m=Math.max(m,Math.abs(v-128));
      if(m>14){spoke++;quiet=0}else quiet++;
      const ms=Date.now()-t0;
      if((spoke>3&&quiet>22)||ms>15000||(spoke<=3&&ms>7000)){recorder.stop();return}
      setTimeout(tick,50)};tick();
  }catch(e){auto=false;$('log').textContent='Tap and hold the button to talk.'}}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&$('mic'))autoListen()});
async function start(){try{await api('GET','/api/me');go('chat')}catch(e){if(e.message==='Not paired')return}}
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
const m=location.pathname.match(/^\/p\/(.+)$/);
if(m){pair(decodeURIComponent(m[1]))}else{start()}
</script></body></html>"""
