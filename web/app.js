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
 if(res.status===401&&!fields){token=prompt('Keycloak access token (kept in memory only)');if(token)return sync()}
 if(!res.ok)throw Error((await res.json().catch(()=>({}))).error||'Request failed • '+res.status)
 state=await res.json()
 $('mode').textContent=state.demo?'Sandbox  /  Synthetic records only':'Restricted pilot'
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
 if(state.directory)$('panel').innerHTML+='<details><summary>Profile & library</summary><pre>'+esc(state.profile)+'\n'+esc(state.directory.map(x=>[x.name,x.skills,x.proof].join(' • ')).join('\n'))+'</pre></details>'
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
 try{await sync({id:cfg.top.includes(action)?"":selected,...Object.fromEntries(new FormData(form))});modal.close()}catch(e){form.querySelector('p').textContent=e.message}finally{busy=false}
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
