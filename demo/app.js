'use strict'
const $=s=>document.querySelector(s)
const icons={
 pulse:'M2 12h5l3-9 4 18 3-9h5',grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 play:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M10 8l6 4-6 4z',
 mute:'M11 4 5 9H2v6h3l6 5zM16 9l6 6m0-6-6 6',sound:'M11 4 5 9H2v6h3l6 5zM15 8q4 4 0 8M18 5q7 7 0 14',
 full:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',
 github:'M9 22v-4c-4 1-4-2-6-2m12 6v-4c0-1 0-2-1-2 4-.5 7-2 7-7 0-1.6-.6-3-2-4 .3-1 .3-2 0-3-1.5 0-3 1-4 1.5a12 12 0 0 0-6 0C8 3 6 2 5 2c-.3 1-.3 2 0 3-1.4 1-2 2.4-2 4 0 5 3 6.5 7 7-1 0-1 1-1 2',
 bolt:'M14 2 3 14h8l-1 8 11-13h-8z',terminal:'M4 6l6 6-6 6m9 0h7',arrow:'M4 12h16m-6-6 6 6-6 6',left:'M20 12H4m6-6-6 6 6 6',
 mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2m-7 9v3',
 send:'M3 3l19 9-19 9 3-9zm3 9h16',info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 16v-5m0-4v.2',
 close:'M6 6l12 12M6 18 18 6',up:'M6 18 18 6M6 6h12v12',
 desktop:'M2 4h20v13H2zM8 21h8m-4-4v4',phone:'M6 2h12v20H6zM11 19h2',
 scan:'M3 8V3h5m8 0h5v5m0 8v5h-5m-8 0H3v-5M8 9v2m8-2v2m-7 4q3 3 6 0',
 mission:'M21 12a9 9 0 1 1-9-9m5 9a5 5 0 1 1-5-5m0 5 9-9m-4 0v4h4',
 brain:'M12 5C11 1 5 2 6 6c-4 0-5 6-2 8-3 6 6 10 8 5 2 5 11 1 8-5 3-2 2-8-2-8 1-4-5-5-6-1v14M6 6l2 3m10-3-2 3M4 14l4-1m12 1-4-1',
 note:'M5 2h10l4 4v16H5zM9 10h6m-6 4h6m-6 4h4',clock:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2'
}
const icon=k=>'<i><svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+icons[k]+'"/></svg></i>'
document.querySelectorAll('[data-i]').forEach(i=>i.outerHTML=icon(i.dataset.i))
const escapeHTML=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const button=(a,t,cls='secondary')=>`<button class="${cls}" data-act="${a}">${t}</button>`
const lead=(tag,heading,text)=>`<div class="eyebrow">${tag}</div><h3>${heading}</h3><p>${text}</p>`
const launches=[
 ['desktop','Virtual desktop','#56deff'],['phone','Android mirror','#5de8b2'],['scan','Face lock','#b79aff'],['mission','Mission control','#ffbc71'],['brain','Memory graph','#ff8fbb']]
$('#shortcuts').innerHTML=launches.map(([a,t,c])=>`<button data-act="${a}" style="--t:${c}">${icon(a)}${t}${icon('up')}</button>`).join('')
const panel=$('#panel'),view=$('#view'),state=$('#state'),reply=$('#reply')
const clock=()=>new Date().toTimeString().slice(0,8)
function log(text){
 let el=document.createElement('div');el.innerHTML='<time>'+clock()+'</time><span>'+escapeHTML(text)+'</span>';el.title=text
 $('#logs').prepend(el);if($('#logs').children.length>4)$('#logs').lastChild.remove()
}
;['Core initialized','Memory loaded','Tools connected','Ready for input'].forEach(log)
let historyData=Array.from({length:60},(_,i)=>12+Math.random()*17+(i%17<2?32:0))
function refresh(){
 $('#clock').textContent=clock()+' LOCAL'
 const cpu=Math.round(10+Math.random()*22+(Math.random()<.12?33:0))
 historyData.push(cpu);historyData.shift()
 $('#cpu').textContent=cpu+'%';$('#ram').textContent=(6+cpu*.022).toFixed(1)+' / 16 GB'
 $('#meter').innerHTML=Array.from({length:34},(_,i)=>'<span class="'+(i<13+cpu/14?'used':'')+'"></span>').join('')
 const g=$('#graph').getContext('2d')
 g.clearRect(0,0,430,86);g.beginPath()
 historyData.forEach((v,i)=>g.lineTo(i*430/59,82-v*1.18))
 g.strokeStyle='#45e4ff';g.lineWidth=2.5;g.stroke();g.lineTo(430,86);g.lineTo(0,86)
 let grad=g.createLinearGradient(0,12,0,86);grad.addColorStop(0,'#00dfff66');grad.addColorStop(1,'#00ccff00');g.fillStyle=grad;g.fill()
 updateTimer()
}
let speaking=false,recognition=null,resetState
function say(text,mode='AURA READY'){
 energize();reply.textContent=text;reply.classList.toggle('long',text.length>32);state.textContent=mode;log(text)
 clearTimeout(resetState);resetState=setTimeout(()=>{if(!recognition)state.textContent='AURA READY'},3500)
 if(speaking&&'speechSynthesis'in window){
  speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(text);u.lang='en-IN';u.rate=1.03;speechSynthesis.speak(u)
 }
}
const SR=window.SpeechRecognition||window.webkitSpeechRecognition
function listen(){
 closePanel()
 if(recognition){recognition.abort();return}
 if(!SR){say('Voice input is unavailable here. Try typing a command.');return}
 window.speechSynthesis?.cancel()
 const r=new SR();recognition=r;r.lang='en-IN';r.interimResults=true
 let done=false
 r.onresult=e=>{
  const item=e.results[0];$('#input').value=item[0].transcript
  if(item.isFinal){done=true;run(item[0].transcript);$('#input').value=''}
 }
 r.onerror=()=>{done=true;say('Microphone stopped. You can type instead.')}
 r.onend=()=>{recognition=null;$('.mic').classList.remove('listening');if(!done)say('Ready when you are.')}
 try{r.start();state.textContent='LISTENING';$('.mic').classList.add('listening');energize(5000)}
 catch{recognition=null;say('Voice unavailable. Use the keyboard.')}
}
let tour=-1,returnTo='',filter='',tab='All',cancelView=()=>{}
const stops=['pilot','phone','scan','mission','brain','quiz']
function show(title,html){
 cancelView();cancelView=()=>{}
 $('#title').textContent=title;view.innerHTML=html;view.scrollTop=0
 $('#back').hidden=!returnTo||tour>=0
 $('#tourbar').innerHTML=tour<0?'':button('end','Exit tour')+'<span>'+(tour+1)+' / '+stops.length+'</span>'+button('next',tour===stops.length-1?'Finish tour':'Next stop '+icon('arrow'),'primary')
 if(!panel.open)panel.showModal();else panel.focus()
 log(title);energize()
}
function cleanup(){cancelView();cancelView=()=>{};returnTo='';tour=-1;energize()}
function closePanel(){if(panel.open)panel.close();cleanup()}
panel.oncancel=e=>{e.preventDefault();closePanel()}
panel.onclick=e=>{if(e.target===panel&&e.target.closest('dialog')&&e.clientX<panel.getBoundingClientRect().left)closePanel()}
const actions={
 home(){closePanel();say('How can I help you?')},close:closePanel,back(){const prev=returnTo;returnTo='';act(prev)},core(){changeColor();say('Core color shifted.')},
 sound(){
  if(!window.speechSynthesis)return say('Speech playback is unavailable here.')
  speaking=!speaking;const b=$('[data-act=sound]');b.innerHTML=icon(speaking?'sound':'mute');b.title=(speaking?'Mute':'Enable')+' spoken replies';b.setAttribute('aria-label',b.title)
  if(!speaking)speechSynthesis.cancel();say(speaking?'Voice output enabled.':'Voice muted.')
 },
 async full(){try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen()}catch{say('Fullscreen is unavailable in this browser.')} },
 mic(){if(recognition)return listen();show('Voice input',lead('OPTIONAL · MICROPHONE','Give Aura one command','Your browser may send audio to its speech recognition service. Aura uses the transcript for a single command. Avoid sensitive information.')+button('listen','Start listening','primary'))},listen,
 about(){show('About this demo',lead('AURA OS / WEB EDITION','Your browser is the sandbox.','This is a command-based preview. No hosted language model or connection to a real PC, phone, account or camera is involved. Device readings, messages, face scans and desktop actions are simulations.')+'<p>Notes, memory and timers live in this tab until reload. The optional microphone uses browser speech recognition, which may process audio online. The sound button enables browser speech synthesis.</p><p>Built by Ayush Viradiya. Aura OS adapts Mark-LVII / MARK 56 by FatihMakes. CC BY-NC 4.0. Face geometry adapted from MediaPipe (Apache 2.0).</p>'+button('reset','Reset demo session'))},
 reset(){location.reload()},tour(){tour=0;act(stops[0])},next(){if(++tour===stops.length)actions.end();else act(stops[tour])},end(){closePanel();say('Explore any feature in the playground.')},
 library(){returnTo='';show('Feature playground',lead('68 PLUGINS   /   22 ACTIONS   /   22 SKILL PACKS','Choose a capability','Try an interactive tool or step through a scripted example. All examples stay inside this demo.')+'<input type="search" id="find" placeholder="Search tools, skills and actions" aria-label="Search features"><div class="tabs"></div><div id="matches" class="cards"></div>')
 $('#find').value=filter;$('#find').oninput=e=>{filter=e.target.value;list()};list()
 }
}
function list(){
 $('.tabs').innerHTML=['All','Plugin','Action','Skill'].map(t=>button('tab:'+t,t==='All'?t:t+'s',t===tab?'selected':'')).join('')
 $('#matches').innerHTML=catalog.map(([k,name,example,tool],i)=> (tab==='All'||tab===k)&&(name+' '+example).toLowerCase().includes(filter.toLowerCase().replace(/[_-]/g,' '))?
 `<button data-act="feature:${i}"><span class="tag">${k} · ${tool?'TRY':'SCENARIO'}</span><b>${name}</b><span>${example.split('|')[0]}</span></button>`:'').join('')||'<p>No matching tools. Try “voice” or select All.</p>'
}
function feature(i){
 const [k,name,example,tool]=catalog[i];returnTo='library'
 if(tool){if(tool==='sound'||tool==='core')closePanel();return act(tool)}
 const [question,answer]=example.split('|')
 show(name,lead(k.toUpperCase()+' / SCRIPTED EXAMPLE',question,'Run this example to see a sample result. No device or service is connected.')+'<div id="sample">'+button('simulate','Run example','primary')+'</div>')
 actions.simulate=()=>{$('#sample').innerHTML='<div class="output">'+escapeHTML(answer)+'</div>'+button('back','More examples');log(name+' simulated')}
}
function act(a){
 if(a.startsWith('tab:')){tab=a.slice(4);list();return}
 if(a.startsWith('feature:'))return feature(Number(a.slice(8)))
 if(Object.hasOwn(actions,a))actions[a]()
}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-act],[data-q]');if(!b)return
 if(b.dataset.q)run(b.dataset.q);else act(b.dataset.act)
})
document.addEventListener('keydown',e=>{if(e.key==='/'&&!panel.open&&e.target!==$('#input')){e.preventDefault();$('#input').focus()}})
$('#command').onsubmit=e=>{e.preventDefault();run($('#input').value);$('#input').value=''}


// Virtual devices share only in-memory demo state.
let note='Orbit launch checklist\n\n1. Review the prototype\n2. Prepare the briefing\n3. Rehearse the demo',messages=['Welcome back. Your Orbit checklist is ready.'],remembered=['Orbit launch','Design review','Friday'],timerEnd=0,remaining=1500,missionStep=0,missionRunning=false
function desktop(app=''){
 const tabs=[['chrome','Chrome','grid'],['draft','Notes','note'],['files','Files','desktop']]
 const bar=tabs.map(([a,t,i])=>button(a,icon(i)+t,a===app?'selected':'')).join('')
 const pages={
  chrome:'<form class="field" id="search"><input placeholder="Search the demo web" aria-label="Search demo"><button class="primary">Search</button></form><div id="results"><p>Try a local result</p>'+button('quiz','Study hub')+' '+button('brain','Orbit project')+'</div>',
  draft:'<textarea id="draft" rows="7" aria-label="Live draft"></textarea><div class="row"><span id="count"></span>'+button('download','Export .txt')+'</div>',
  files:'<div class="actions">'+button('draft',icon('note')+' Orbit notes.txt')+button('brief',icon('note')+' Mission brief.txt')+'</div>'
 }
 show('Virtual desktop',lead('SIMULATED WINDOWS SESSION','Orbit workspace','Open an app below. Notes are editable and stay in this tab.')+(app?'':'<div class="actions">'+button('pilot',icon('play')+' Run Desktop Pilot','primary')+'</div>')+'<div class="desktop">'+(app?'<div class="window"><div class="row"><b>'+tabs.find(x=>x[0]===app)[1]+'</b>'+button('desktop',icon('close'),'winclose')+'</div>'+pages[app]+'</div>':'<div class="wall"><img src="mark.svg" width="72" alt=""><div>ORBIT</div></div>')+'<div class="tabs">'+bar+'</div></div>')
 if(app==='draft'){
  const d=$('#draft');d.value=note;d.oninput=()=>{note=d.value;$('#count').textContent=note.length+' characters · in tab'};d.oninput()
 }
 if(app==='chrome')$('#search').onsubmit=e=>{
  e.preventDefault();const q=e.target.elements[0].value.toLowerCase().trim()
  const hits=catalog.map(([k,n,t],i)=>(n+' '+t).toLowerCase().includes(q)?button('feature:'+i,n):'').filter(Boolean).slice(0,5)
  $('#results').innerHTML='<p>Local demo results</p>'+(hits.join(' ')||'No results. Try “screen” or “voice”.')
 }
}
function exportNote(){
 const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([note],{type:'text/plain'}));link.download='Aura-notes.txt';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),2000)
}
function phone(){
 show('Android mirror',lead('SIMULATED PHONE','Send a message to the demo phone','The conversation is local. Nothing is delivered to a contact.')+
 '<div class="phone"><div class="row">'+clock().slice(0,5)+'<span>◉　▰</span></div><h2>'+icon('phone')+' Orbit team</h2><div id="messages"></div><form class="field" id="chat"><input aria-label="Message" placeholder="Type a message" maxlength="180" required><button aria-label="Send">'+icon('send')+'</button></form></div>')
 function paint(){const m=$('#messages');m.innerHTML=messages.map(t=>'<div>'+escapeHTML(t)+'</div>').join('');m.scrollTop=m.scrollHeight}
 paint();$('#chat').onsubmit=e=>{e.preventDefault();let field=e.target.elements[0];if(!field.value.trim())return;messages.push(field.value,'Received in the simulator ✓');field.value='';paint();log('Demo message sent')}
}
let endFace=()=>{}
function scan(){
 show('Face lock',lead('SIMULATED SCAN · NO CAMERA','Choose a visitor','Compare how a sample owner match and an unknown visitor change the lock screen.')+
 '<div class="scanner"><div><canvas id="face" width="430" height="420"></canvas></div><strong id="result">Awaiting a sample</strong></div><div class="actions">'+button('owner','Owner sample','primary')+button('guest','Guest sample')+'</div>')
 endFace=drawFace($('#face'));cancelView=endFace
}
function identify(ok){
 if(cancelView!==endFace){cancelView();endFace=drawFace($('#face'))}const el=$('.scanner');el.className='scanner scanning';$('#result').textContent='Matching sample…'
 const id=setTimeout(()=>{el.className='scanner '+(ok?'good':'bad');$('#result').textContent=ok?'Owner matched · demo unlocked':'Unknown visitor · demo stays locked';log($('#result').textContent)},1250)
 cancelView=()=>{clearTimeout(id);endFace()}
}
const stages=['Read the Orbit notes','Extract checklist items','Build a briefing']
let missionJob,source='',brief=''
function mission(){
 show('Mission control',lead('IN-BROWSER WORKFLOW','Prepare a project briefing','Run a three-step mission on your virtual notes. Pause between steps or edit the source before starting.')+'<div id="steps"></div><div class="actions" id="missionButtons"></div><div id="brief"></div>')
 paintMission()
}
function paintMission(){
 if(!$('#steps'))return
 $('#steps').innerHTML=stages.map((s,i)=>'<div class="step '+(i<missionStep?'done':'')+'">'+(i<missionStep?'✓':i+1)+'　'+s+(i===missionStep&&missionRunning?' …':'')+'</div>').join('')
 $('#missionButtons').innerHTML=(missionStep===3?button('restart','New mission'):button('toggleMission',missionRunning?'Pause':missionStep?'Resume':'Run mission','primary'))+button('draft','Edit notes')
 $('#brief').innerHTML=brief?'<div class="output">'+escapeHTML(brief)+'</div>':''
}
function toggleMission(){
 if(missionRunning){clearInterval(missionJob);missionRunning=false;paintMission();return}
 if(!missionStep)source=note
 missionRunning=true;paintMission()
 missionJob=setInterval(()=>{
  log(stages[missionStep]);missionStep++
  if(missionStep===3){
   clearInterval(missionJob);missionRunning=false
   const lines=source.split('\n').map(l=>l.trim()).filter(Boolean)
   const items=lines.filter(l=>/^([-*]|\d+[.)])/.test(l))
   brief=(lines[0]||'Untitled')+'\n'+items.length+' checklist items\n'+(items.length?items.join('\n'):lines.slice(1).join('\n')||'Add a numbered list to your notes.')
   say('Your briefing is ready in Mission Control.')
  }
  paintMission()
 },1300)
}
function memory(){
 show('Memory graph',lead('SESSION MEMORY','Connect a thought','Add a short fact or ask “What do you remember?” on the console. Reloading clears the session.')+'<div class="network"><img src="mark.svg" width="46" alt="Aura">'+remembered.slice(-4).map(t=>'<span>'+escapeHTML(t)+'</span>').join('')+'</div><form id="save" class="field"><input required maxlength="40" aria-label="Fact" placeholder="Remember a detail"><button class="primary">Add</button></form><div class="output">'+escapeHTML(remembered.join('  ·  '))+'</div>'+button('forget','Clear memory'))
 $('#save').onsubmit=e=>{e.preventDefault();const t=e.target.elements[0].value.trim();if(t){remembered.push(t);memory()}}
}
const questions=[
 ['Which planet has the shortest day?',['Earth','Jupiter','Venus'],1,'Jupiter rotates in about ten hours.'],
 ['Which language runs this demo in your browser?',['Python','Rust','JavaScript'],2,'The desktop app uses Python. This web demo uses JavaScript.'],
 ['What does CPU stand for?',['Central processing unit','Control program utility','Core power unit'],0,'The CPU executes program instructions.']]
let qi=0,score=0
function quiz(){
 const [q,options,correct,why]=questions[qi]
 show('Study coach',lead('QUESTION '+(qi+1)+' / 3',q,'Choose one answer.')+'<div class="choices">'+options.map((o,i)=>button('pick'+i,o)).join('')+'</div><div id="grade"></div>')
 options.forEach((_,i)=>actions['pick'+i]=()=>{
  if(i===correct)score++
  document.querySelectorAll('.choices button').forEach((b,j)=>{b.disabled=true;if(j===correct)b.classList.add('good');else if(j===i)b.classList.add('bad')})
  $('#grade').innerHTML='<p>'+(i===correct?'Correct! ':'Answer: '+options[correct]+'. ')+why+'</p>'+button('advance',qi===2?'See score':'Next question','primary')
 })
}
function timer(){
 show('Focus timer',lead('LOCAL TIMER','One task at a time','Keep this tab open. The timer keeps counting while you explore.')+'<div class="digits"></div><div class="actions">'+button('toggleTimer',timerEnd?'Pause':'Start','primary')+button('short','1 minute')+button('long','25 minutes')+'</div>')
 updateTimer()
}
function updateTimer(){
 if(timerEnd){
  remaining=Math.max(0,Math.ceil((timerEnd-Date.now())/1000))
  if(!remaining){timerEnd=0;say('Focus session complete.');if($('.digits'))timer()}
 }
 const label=[Math.floor(remaining/60),remaining%60].map(v=>String(v).padStart(2,'0')).join(':')
 if($('.digits'))$('.digits').textContent=label
 if(!recognition&&!panel.open&&timerEnd)state.textContent='FOCUS · '+label
}
function setTimer(n,start=false){remaining=n;timerEnd=start?Date.now()+n*1000:0;state.textContent='AURA READY';timer()}
Object.assign(actions,{
 desktop:()=>desktop(),draft:()=>desktop('draft'),chrome:()=>desktop('chrome'),files:()=>desktop('files'),download:exportNote,
 phone,scan,owner:()=>identify(true),guest:()=>identify(false),mission,brief:mission,toggleMission,
 restart(){brief='';missionStep=0;paintMission()},brain:memory,forget(){remembered=[];memory()},
 quiz(){qi=score=0;quiz()},advance(){if(++qi<3)quiz();else show('Study coach',lead('QUIZ COMPLETE',score+' out of 3','You finished the practice round.')+button('quiz','Try again','primary'))},
 timer,short:()=>setTimer(60),long:()=>setTimer(1500),toggleTimer:()=>setTimer(remaining||1500,!timerEnd),
 health(){show('System diagnostics',lead('BROWSER CAPABILITIES','Readiness check','These checks describe this browser. CPU and memory graphs on the console use sample data.')+[['Voice input API',!!SR],['Speech synthesis','speechSynthesis'in window],['Fullscreen',document.fullscreenEnabled],['Built-in examples',catalog.length]].map(([n,v])=>'<div class="step row">'+n+'<b>'+(typeof v==='number'?v:v?'Available':'Unavailable')+'</b></div>').join(''))}
})
function run(raw){
 const text=raw.trim().replace(/^(hey )?(aura|jarvis)[ ,]+/i,'').replace(/[?.!]+$/,'')
 const q=text.toLowerCase();if(!q)return
 if(/^remember /.test(q)){remembered.push(text.slice(9,89));say('Saved for this session.');return}
 if(/^write /.test(q)){note=text.slice(6);act('draft');return}
 if(/^(hi|hey|hello|namaste|kaise ho|hii)$/.test(q)){say('Hi! Try “Open Chrome” or “Quiz me”.');return}
 if(/who (are you|made you)|your name/.test(q)){say('I’m Aura, Ayush Viradiya’s desktop assistant demo.');return}
 if(/what time|current time/.test(q)){say('It’s '+clock()+' on your device.');return}
 if(/focus|timer/.test(q)){
  const m=q.match(/(\d+)\s*(s(ec(ond)?s?)?|m(in(ute)?s?)?)\b/)
  setTimer(m?Math.min(5999,Math.max(1,+m[1]*(m[2][0]==='m'?60:1))):1500,/start|begin/.test(q));return
 }
 if(/open (github|git hub)/.test(q)){
  const names=[...text.matchAll(/['‘“"]([^’”'"]+)[’”'"]/g)].map(m=>m[1])
  show('Live Operator',lead('READ-ONLY · NAME REVIEW','Project preview','The last quoted name wins. No repository will be created.')+'<div class="output">'+(names.length?names.map((n,i)=>i===names.length-1?'<b class="done">'+escapeHTML(n)+'</b>':'<del>'+escapeHTML(n)+'</del>').join(''): 'Try: Open GitHub, call it “Orbit”, no “Orbit Studio”')+'</div>');return
 }
 const exact=catalog.findIndex(([,name])=>name.toLowerCase()===q)
 if(exact>=0)return feature(exact)
 const routes=[
 [/pilot|automate/,'pilot'],
 [/what can|help|skills|playground|features/,'library'],[/tour|show me around/,'tour'],[/health|diagnostic|readiness|system status/,'health'],
 [/quiz|study|flashcard/,'quiz'],[/chrome|browser|internet/,'chrome'],[/file/,'files'],[/notes?|draft|notepad/,'draft'],[/phone|android|message|whatsapp/,'phone'],
 [/desktop|windows|computer/,'desktop'],[/scan|face|security|lock|kaun hai/,'scan'],[/memory|remember|recall|yaad/,'brain'],
 [/mission|brief|project/,'mission'],[/theme|color|colour/,'core'],[/privacy/,'about'],[/voice|sound/,'sound']]
 const route=routes.find(([r])=>r.test(q))
 if(route)return act(route[1])
 const id=catalog.findIndex(([,name])=>q.includes(name.toLowerCase()))
 if(id>=0)return feature(id)
 say('Try “Open desktop”, “Remember Friday” or “Show skills”.','COMMAND NOT FOUND')
}
refresh();setInterval(refresh,1300)


// A visible cursor replays a deterministic routine only inside the simulated desktop.
actions.pilot=()=>{
 show('Desktop Pilot',lead('GUIDED AUTOMATION · SIMULATION','Find a study tool','Watch the pointer open Chrome, type a query and select a result in the virtual desktop.')+
 '<div class="desktop autopilot"><div class="window"><div class="eyebrow">ORBIT DESKTOP</div><div id="autoPage"></div></div><div class="tabs"><span id="autoChrome">◉ Chrome</span>　 Notes　 Files</div><div id="pointer">➤</div></div><div id="stepLog" class="output" aria-live="polite">Locating Chrome…</div><div class="actions">'+button('desktop','Take control')+button('pilot','Replay')+'</div>')
 const stage=$('.autopilot'),pointer=$('#pointer'),page=$('#autoPage'),status=$('#stepLog')
 function move(target){
  const a=stage.getBoundingClientRect(),b=$(target).getBoundingClientRect()
  pointer.style.left=b.left-a.left+b.width*.55+'px';pointer.style.top=b.top-a.top+b.height*.6+'px'
 }
 const jobs=[]
 function at(ms,fn){jobs.push(setTimeout(fn,ms))}
 cancelView=()=>jobs.forEach(clearTimeout)
 at(250,()=>move('#autoChrome'))
 at(1100,()=>{page.innerHTML='<p>Virtual Chrome</p><div id="query" class="field">Search tools…</div>';status.textContent='Chrome open. Locating search…';move('#query')})
 at(1950,()=>{status.textContent='Typing into the search field…';$('#query').textContent=''})
 ;[...'study coach'].forEach((c,i)=>at(2100+i*90,()=>$('#query').textContent+=c))
 at(3250,()=>{page.innerHTML+='<div class="output" id="autoResult">Study Coach · Start quiz</div>';status.textContent='Found one match. Selecting Study Coach…';move('#autoResult')})
 at(4300,()=>{page.innerHTML='<h3>Study Coach</h3>'+button('quiz','Start quiz','primary');status.textContent='✓ Verified: Study Coach is open. Your turn.';pointer.hidden=true;log('Pilot routine complete')})
}
actions.packs=()=>{filter='';tab='Skill';actions.library()}


// Small browser-native labs for tasks that do not require a desktop or model.
const labs={
 clean:['Smart clipboard','Clean pasted text','  Orbit    review     Friday  ',s=>s.trim().replace(/\s+/g,' ')],
 stats:['Data analysis','Enter numbers separated by spaces or commas','8, 15, 4, 16, 23, 42',s=>{
  const values=s.trim().split(/[,\s]+/).map(Number)
  if(!s.trim()||!values.every(Number.isFinite))return 'Please enter only numbers.'
  const sum=values.reduce((a,b)=>a+b,0)
  return 'Count: '+values.length+'\nMean: '+(sum/values.length).toFixed(2)+'\nMin: '+Math.min(...values)+'\nMax: '+Math.max(...values)
 }],
 live:['Live Operator','Correct a quoted name','Call it “Orbit”, no, “Orbit Studio”',s=>{
  const names=[...s.matchAll(/["“‘']([^"”’']+)["”’']/g)].map(m=>m[1])
  return names.length?'Revisions: '+names.join(' → ')+'\nFinal name: '+names.at(-1)+'\nRead-only preview.':'Put the names in quotation marks.'
 }],
 sort:['File organizer','Group filenames by extension','orbit.md\nlaunch.png\nnotes.md\nslides.pdf',s=>{
  const groups=new Map()
  for(const file of s.split('\n').map(x=>x.trim()).filter(Boolean)){
   const ext=file.includes('.')?file.split('.').at(-1).toUpperCase():'Other'
   if(!groups.has(ext))groups.set(ext,[])
   groups.get(ext).push(file)
  }
  return [...groups].map(([k,v])=>k+' → '+v.join(', ')).join('\n')
 }],
 compare:['Compare docs','Separate the two versions with a blank line','Orbit review\nTuesday\n\nOrbit review\nFriday',s=>{
  const [a,b]=s.trim().split(/\n\s*\n/)
  if(!b)return 'Insert a blank line between versions.'
  const old=a.split('\n'),next=b.split('\n')
  return [...old.filter(t=>!next.includes(t)).map(t=>'− '+t),...next.filter(t=>!old.includes(t)).map(t=>'+ '+t)].join('\n')||'Same lines in both versions.'
 }],
 lint:['Code lint','Check indentation and trailing spaces','def greet():\n\tprint("Hello")  ',s=>s.split('\n').map((line,i)=>[line.includes('\t')?'Tab found':'',/ +$/.test(line)?'Trailing spaces':''].filter(Boolean).map(t=>'Line '+(i+1)+' · '+t).join('\n')).filter(Boolean).join('\n')||'No tabs or trailing spaces.'],
 extract:['Knowledge extraction','Extract hashtags and mentions','Meet @OrbitTeam on Friday. #launch #demo',s=>[...new Set(s.match(/[@#][\p{L}0-9_]+/gu)||[])].join(' · ')||'Add a hashtag or mention.']
}
for(const [id,[name,question,initial,compute]] of Object.entries(labs)){
 actions[id]=()=>{
  show(name,lead('IN-BROWSER TOOL',question,'Edit the example to update the result. Use sample data only.')+'<textarea id="sourceText" rows="5" maxlength="3000" aria-label="Example input"></textarea><div class="output" id="computed" aria-live="polite"></div>')
  const field=$('#sourceText');field.value=initial;field.oninput=()=>$('#computed').textContent=compute(field.value)||'Enter a sample above.';field.oninput()
 }
}
actions.rewind=()=>{
 show('Laptop Rewind',lead('WEB SESSION ONLY','Recent demo activity','A timeline of your last four console events. No access to desktop activity.')+'<div class="output" id="recent"></div>')
 $('#recent').textContent=[...$('#logs').children].map(row=>row.firstChild.textContent+'   '+row.lastChild.textContent).join('\n')
}
actions.studio=()=>{
 show('Image Studio',lead('PROCEDURAL ART','Design a reactor wallpaper','Move the slider to recolor the reactor. Save the result as a PNG.')+'<canvas id="art" width="900" height="900" style="display:block;max-width:100%;width:min(340px,42vh);margin:auto"></canvas><input aria-label="Artwork hue" type="range" min="0" max="360" id="hue"><div class="actions">'+button('saveArt','Save PNG','primary')+'</div>')
 const art=$('#art'),c=art.getContext('2d')
 const paint=()=>{c.fillStyle='#040b12';c.fillRect(0,0,900,900);c.filter='hue-rotate('+$('#hue').value+'deg)';c.drawImage(core,0,0);c.drawImage($('.orb img'),375,382,150,136);c.filter='none'}
 $('#hue').value=hue;$('#hue').oninput=paint;paint()
 actions.saveArt=()=>{const a=document.createElement('a');a.download='Aura.png';a.href=art.toDataURL();a.click()}
}
