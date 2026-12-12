const $=id=>document.getElementById(id)
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]))
let state, selected, action, token='', busy=false
document.title=cfg.brand
for(const k of ['brand','label','sub','title'])$(k).textContent=cfg[k]
for(const k of ['accent','glow'])document.documentElement.style.setProperty('--'+k,cfg[k])
function buttons(keys){return keys.map((k,i)=>'<button class="'+(i?'':'primary')+'" data-act="'+k+'">'+esc(cfg.forms[k][0])+'</button>').join('')}
$('top').innerHTML=buttons(cfg.top)
function download(name,data){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type:'text/plain'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)
}
async function sync(fields){
 let headers={'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()}
 if(token)headers.Authorization='Bearer '+token
 let res=await fetch('/api',{headers,method:fields?'POST':'GET',body:fields?JSON.stringify({rev:state.rev,action,fields}):undefined})
 if(res.status===401&&!fields){location.assign('/login');return}
 if(res.status===402)throw Error('An active subscription is required. Open Billing.');if(!res.ok)throw Error((await res.json().catch(()=>({}))).error||'Request failed • '+res.status)
 state=await res.json()
 if(state.portal==='sponsor'){
  document.body.classList.add('sponsor')
  $('title').textContent='Family updates'
  $('home').textContent='Refresh'
 }
 if(state.portal){$('export').hidden=true;$('top').innerHTML='';$('jobs').hidden=true;$('events').hidden=true;$('plans').hidden=state.portal!=='sponsor';$('label').textContent=state.portal.toUpperCase();$('sub').textContent=state.portal==='sponsor'?'Updates shared by your family • timestamps in your local time and Lagos time':'Only your assigned records are shown.'}
 $('mode').textContent=state.demo?'Sandbox  /  Synthetic records only':'Workspace';$('logout').hidden=state.demo
 $('stats').innerHTML=state.metrics.map(([k,v])=>'<article>'+esc(k)+'<strong>'+esc(v)+'</strong></article>').join('')
 $('filter').innerHTML=['All statuses',...new Set(state.rows.map(r=>r.status))].map(s=>'<option>'+esc(s)+'</option>').join('')
 render()
}
function render(){
 let rows=state.rows.filter(r=>(!$('filter').selectedIndex||r.status===$('filter').value)&&[r.title,r.subtitle,r.meta,r.status].join(' ').toLowerCase().includes($('search').value.toLowerCase()))
 let r=rows.find(x=>x.id===selected)||rows[0]
 selected=r?.id
 $('count').textContent=cfg.list+'  /  '+rows.length
 $('rows').innerHTML=rows.map(x=>'<button class="row '+(x.id===selected?'active':'')+'" data-id="'+x.id+'"><span>'+esc(x.title)+'<em>'+esc(x.subtitle)+'</em></span><mark class="'+(x.urgent?'hot':'')+'">'+esc(x.status)+'</mark><span>'+esc(x.value)+'<em>'+esc(x.meta)+'</em></span></button>').join('')||'<p class="empty">No records match.</p>'
 $('panel').innerHTML=r?'<label>'+esc(r.status)+'</label><h2>'+esc(r.title)+'</h2><pre>'+esc(r.detail)+'</pre><div class="actions">'+buttons(r.actions)+'</div><details open><summary>'+cfg.report+'</summary><pre>'+esc(r.report)+'</pre><button id="save">Download worksheet</button></details>':'Select or add a record.'
 if(r?.family)$('panel').querySelector('h2').insertAdjacentHTML('afterend',familyCard(r.family))
 if(state.directory)$('panel').innerHTML+='<details><summary>Profile & library</summary><pre>'+esc(state.profile)+'\n'+esc(state.directory.map(x=>[x.name,x.skills,x.proof].join(' • ')).join('\n'))+'</pre></details>'
 if(r&&state.demo===false&&!state.portal)$('panel').insertAdjacentHTML('beforeend','<p>Assignment ID • '+esc(r.id)+'</p>')
 if(state.portal&&r)$('save').closest('details').hidden=true
 if(r)$('save').onclick=()=>download(r.id+'.txt',r.report)
}
const modal=document.querySelector('dialog'),form=document.querySelector('form')
function show(k){
 action=k;let [title,...fields]=cfg.forms[k];form.querySelector('h2').textContent=title
 $('inputs').innerHTML=fields.map(f=>{
 let [name,label,type='text']=f.split('|')
 let input=type==='long'?'<textarea required name="'+name+'"></textarea>':type.includes('/')?'<select required name="'+name+'"><option value="">Choose…</option>'+type.split('/').map(x=>'<option>'+esc(x)+'</option>').join('')+'</select>':'<input required name="'+name+'" type="'+type+'">'
 return '<label>'+esc(label)+input+'</label>'}).join('')
 form.querySelector('p').textContent='';modal.showModal()
}
form.onsubmit=async e=>{
 e.preventDefault();if(busy)return;busy=true
 try{await sync({id:cfg.top.includes(action)&&action!=="connector"?"":selected,...Object.fromEntries(new FormData(form))});modal.close()}catch(e){form.querySelector('p').textContent=e.message}finally{busy=false}
}
$('cancel').onclick=()=>modal.close()
document.onclick=e=>{
 let b=e.target.closest('button');if(!b)return
 if(b.dataset.id){selected=b.dataset.id;render();if(innerWidth<900)$('panel').scrollIntoView()}
 if(b.dataset.act)show(b.dataset.act)
}
$('home').onclick=()=>location.reload()
$('events').onclick=()=>{$('panel').innerHTML='<h2>Activity</h2>'+state.history.map(e=>'<pre>'+esc([e.at,e.actor,e.action,e.ref].join(' • '))+'</pre>').join('');$('panel').scrollIntoView()}
$('export').onclick=()=>download(cfg.brand+'.json',JSON.stringify(state,null,2))
$('search').oninput=$('filter').onchange=render
sync().catch(e=>$('mode').textContent=e.message)

async function call(path,data){
 const res=await fetch(path,{method:data?'POST':'GET',headers:{'Content-Type':'application/json'},body:data?JSON.stringify(data):undefined})
 if(res.status===401){location.assign('/login');throw Error('Sign in again')}
 if(!res.ok)throw Error(res.status===403?'This role lacks access.':res.status===409?'Check current membership, consent or billing status.':'Service unavailable. Check configuration.')
 return res.json()
}
function showPanel(html){
 $('panel').innerHTML=html
 if(innerWidth<900)$('panel').scrollIntoView()
}
async function inbox(data){
 try{
  const {jobs}=await call('/agents',data)
  showPanel('<h2>Agent queue</h2><p>Scheduled work runs in the background. Acknowledging a draft never sends it.</p>'+jobs.map(j=>'<section><label>'+esc(j.kind)+' • '+esc(j.status)+'</label><p>'+esc(state.rows.find(r=>r.id===j.subject)?.title||j.subject)+'</p><pre>'+esc(j.result||'Waiting for the next worker cycle')+'</pre>'+(['failed','review'].includes(j.status)?'<button data-job="'+j.id+'" data-retry="'+(j.status==='failed')+'">'+(j.status==='failed'?'Retry':'Acknowledge')+'</button>':'')+'</section>').join('')+(!jobs.length?'<p>No active tasks.</p>':''))
  document.querySelectorAll('[data-job]').forEach(b=>b.onclick=()=>inbox({id:b.dataset.job,retry:b.dataset.retry==='true'}))
 }catch(e){showPanel(esc(e.message))}
}
$('jobs').onclick=()=>inbox()
$('logout').onclick=async()=>{await fetch('/logout',{method:'POST'});location.replace('/login')}
$('plans').onclick=async()=>{
 try{
  const info=await call('/billing'),subject=info.care?selected:'org',contract=info.contracts.find(c=>c.subject===subject),r=state.rows.find(x=>x.id===selected)
  let html='<h2>Billing</h2><p>'+esc(info.care?r?.title||'Select a family':'Organization subscription')+'</p>'
  if(!info.enabled)html+='<pre>Preview only • payment processor disconnected</pre>'
  if(contract)html+='<p>'+esc(contract.plan)+' • '+esc(contract.status)+(contract.until?' • period ends '+esc(new Date(contract.until*1000).toISOString().slice(0,10)):'')+'</p>'
  for(const [plan,cost] of Object.entries(info.plans)){
   if(info.care&&r?.meta!==plan)continue
   html+='<pre>'+esc(plan)+' • USD '+cost/100+' per billing period</pre>'
   if(info.enabled&&(!contract||['pending','expired'].includes(contract.status)))html+='<button data-plan="'+esc(plan)+'">Open Stripe Checkout</button>'
  }
  if(contract?.portal)html+='<button data-plan="">Manage subscription</button>'
  if(!state.portal)html+='<p><button id="finance">Download receipt and exception report</button></p>'
  showPanel(html)
  if($('finance'))$('finance').onclick=async()=>{try{download('receipts.json',JSON.stringify(await call('/finance'),null,2))}catch(e){showPanel(esc(e.message))}}
  document.querySelectorAll('[data-plan]').forEach(b=>b.onclick=async()=>{
   try{b.disabled=true;const {url}=await call('/billing',{subject,plan:b.dataset.plan,portal:!b.dataset.plan});location.assign(url)}
   catch(e){showPanel(esc(e.message))}
  })
 }catch(e){showPanel(esc(e.message))}
}

function familyCard(f){
 if(!f)return ''
 const title=state.demo?'SYNTHETIC FAMILY PREVIEW':'FAMILY UPDATES'
 if(!f.shared)return '<section class="family"><div><h3 class="private">Sharing is off</h3>Only the beneficiary can enable updates.</div></section>'
 const local=v=>new Date(v).toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short'})
 let c=f.caregiver
 let h='<section class="family" aria-live="polite"><div class="profile"><span class="live">'+title+'</span><h3>'+esc(f.date?'Visit • '+f.date+' (Nigeria)':f.hasVisit?'Appointment requested':'Family check-ins')+'</h3><small>Sharing through '+esc(f.until)+' • Lagos time</small>'
 if(c){
  h+='<p class="trust">✓ '+(state.demo?'Sample review':'CareBridge review recorded')+'</p><strong>'+esc(c.name)+'</strong><small>'+esc(c.role)+' • '+esc(c.organization)+'</small><div class="checks">'+c.checks.map(k=>'<span>✓ '+esc(k)+'</span>').join('')+'</div><small>Reviewed '+esc(c.reviewed)+' · Expires '+esc(c.expires)+'</small>'
 }else if(f.hasVisit)h+='<p class="warn">Caregiver not cleared. Contact the coordinator before proceeding.</p>'
 h+='</div><div><h4>Latest updates</h4>'
 for(const e of f.events){
  h+='<div class="entry '+(['Please call me','Unable to reach family','Request coordinator follow-up'].includes(e.label)?'warn':'')+'"><strong>'+esc(e.label)+'</strong><small>'+esc(e.source)+'</small><time>'+esc(local(e.at))+' local · '+esc(new Date(e.at).toLocaleTimeString(undefined,{timeZone:'Africa/Lagos',hour:'2-digit',minute:'2-digit'}))+' Lagos</time></div>'
 }
 return h+'<small>Reported by people, not medical monitoring. A lack of updates does not confirm safety. For urgent help, contact local emergency services.</small><small id="fresh">Updated '+esc(new Date().toLocaleTimeString())+'</small></section>'
}
let refreshing=false
async function refreshFamily(){
 if(state?.portal!=='sponsor'||refreshing)return
 refreshing=true
 try{
  const res=await fetch('/api',{cache:'no-store',signal:AbortSignal.timeout(4500)})
  if(!res.ok)throw Error('offline')
  const next=await res.json()
  if(next.portal!=='sponsor')throw Error('Access changed')
  const redraw=state.rev!==next.rev||JSON.stringify(state.rows)!==JSON.stringify(next.rows)
  state=next
  if(redraw)render()
  if($('fresh'))$('fresh').textContent='Synced '+new Date().toLocaleTimeString()+' • checks every 5 seconds'
 }catch{
  state.rows=[];$('rows').innerHTML='';$('panel').innerHTML='<p>Feed unavailable. Reconnecting…</p>'
 }finally{refreshing=false}
}
setInterval(refreshFamily,5000)
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshFamily()})
