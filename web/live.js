// Separate from the operator dashboard. Local permission prompts always require a click.
const liveBox=$('monitor')
let room=null,peer=null,media=null,activeCall='',geo=null,device=null,sensor=null,polling=false,lastRead=0,lastGPS=0,binding='',cameraBusy=false
const who=()=>state?.portal
const nice=t=>new Date(t*1000).toLocaleTimeString()
function msg(v){$('liveMessage').textContent=v}
function allowed(k){return room?.allowed?.includes(k)}
function button(a,title,cls=''){return '<button class="'+cls+'" data-live="'+a+'">'+title+'</button>'}
async function rpc(data,subject=binding){
 const res=await fetch('/live/'+encodeURIComponent(subject),{method:data?'POST':'GET',headers:{'Content-Type':'application/json'},body:data?JSON.stringify(data):undefined,cache:'no-store',signal:AbortSignal.timeout(6500)})
 if(!res.ok)throw Error((await res.json().catch(()=>({}))).error||'Live service unavailable. Check access and reload.')
 return await res.json()
}
function endMedia(){
 if(peer){peer.onconnectionstatechange=null;peer.close();peer=null}
 media?.getTracks().forEach(t=>t.stop());media=null
 for(const k of ['me','them'])$(k).srcObject=null
 $('videos').hidden=true;activeCall=''
}
function stopGPS(){if(geo!==null)navigator.geolocation.clearWatch(geo);geo=null}
function stopWear(){
 if(sensor){sensor.removeEventListener('characteristicvaluechanged',receive);sensor.removeEventListener('characteristicvaluechanged',oximeter);sensor.stopNotifications().catch(()=>{});sensor=null}
 if(device?.gatt?.connected)device.gatt.disconnect()
 device=null
}
function stopAll(){stopGPS();stopWear();endMedia()}
function flashError(e){msg(e.message||'Unable to update.')}
function controls(){
 const w=who(),x=room
 let html=''
 if(!x?.shared){
  stopAll()
  $('inside').innerHTML='<p>Live services are off. The beneficiary can enable sponsor sharing in Family coordination.</p>';return
 }
 if(!allowed('location')||!x.visit||geo!==null&&lastGPS&&Date.now()-lastGPS>90000)stopGPS()
 if(!x.wearable)stopWear()
 if(!allowed('video')||(activeCall&&x.call?.id!==activeCall&&!cameraBusy))endMedia()
 if(w==='beneficiary'){
  html+='<section><h3>Sharing controls</h3><p>Choose what your assigned family contacts can access. You can turn each option off anytime.</p><div class="actions">'
  for(const [k,label] of [['location','Visit GPS'],['alerts','Family alerts'],['video','Video calls']])html+=button(k,label+(allowed(k)?' · on':' · off'),allowed(k)?'on':'')
  html+=button('wearable','Wearable readings'+(x.wearable?' · on':' · off'),x.wearable?'on':'')+'</div></section>'
 }
 if(w!=='caregiver'&&x.wearable){
  html+='<section><h3>Wearable readings</h3><div class="readings">'
  for(const r of x.readings){
   const stale=Date.now()/1000-r.at>120
   html+='<article><label>'+esc(r.name)+'</label><strong>'+esc(r.value)+' '+esc(r.unit==='/min'?r.name==='Heart rate'?'bpm':'/min':r.unit==='Cel'?'°C':r.unit)+'</strong><small>'+esc(r.source)+' • '+nice(r.at)+(stale?' • stale':'')+'</small></article>'
  }
  html+='</div>'+(!x.readings.length?'<p>Waiting for a sensor reading</p>':'')
  if(w==='beneficiary')html+=device?button('disconnect','Disconnect sensor'):button('connect','Pair heart-rate sensor')+' '+button('plx','Pair pulse oximeter')
  html+='<p>Sensor data can be inaccurate. No continuous clinical supervision.</p></section>'
 }
 if(allowed('location')){
  html+='<section><h3>Caregiver location</h3>'
  if(w==='caregiver'&&x.visit)html+=geo===null?button('gps','Share my GPS for this visit'):button('stop','Stop GPS sharing','warn')
  if(x.gps)html+='<p>'+esc(x.gps.lat)+', '+esc(x.gps.lon)+' • accuracy ±'+esc(x.gps.accuracy)+' m • '+nice(x.gps.at)+'</p>'+button('map','View in maps ↗')
  else html+='<p>'+(x.visit?'No recent location shared.':'Available during an active visit only.')+'</p>'
  html+='</section>'
 }
 if(allowed('video')&&w!=='caregiver'){
  html+='<section><h3>Private video</h3><div class="actions">'
  if(!x.call)html+=button('call','Start video call','primary')
  else if(x.call.caller!==w&&!x.call.answer)html+=button('answer','Accept incoming call','primary')+button('hangup','Decline')
  else html+='<span>'+esc(peer?.connectionState==='connected'?'Connected':x.call.answer?'Connecting…':'Calling…')+'</span>'+button('hangup','End call','warn')+(media?button('mic',media.getAudioTracks()[0]?.enabled?'Mute':'Unmute')+button('camera',media.getVideoTracks()[0]?.enabled?'Camera off':'Camera on'):'')
  html+='</div></section>'
 }
 if(allowed('alerts')){
  html+='<section class="urgent"><h3>Family alerts</h3><p>'+(x.live?'Provider enabled':'Simulation • no messages sent')+' · '+x.routeCount+' opted-in contacts</p>'
  if(w==='sponsor'){
   html+=x.verified?'<div class="actions">'+['SMS','WhatsApp'].map(k=>button(k,k+(x.channels.includes(k)?' · on':' · off'),x.channels.includes(k)?'on':'')).join('')+'</div>':'<p>Verify your phone number with your account administrator first.</p>'
  }else if(w==='beneficiary'||x.visit)html+=button('sos','SOS • Alert family','danger')
  if(x.incident){
   html+='<p><b>'+esc(x.incident.kind)+'</b> • '+nice(x.incident.at)+'</p><p>'+esc(x.delivery.map(d=>d.channel+' × '+d.count+' '+d.status).join(' · ')||'No messages queued')+'</p>'
   if(x.incident.ack)html+='<strong>Acknowledged at '+nice(x.incident.ack)+'</strong>'
   else if(w==='sponsor')html+=button('ack','Acknowledge alert')
   else html+='<strong>No acknowledgement yet</strong>'
  }
  html+='<p>Does not dispatch emergency services. Seek local emergency assistance immediately when needed.</p></section>'
 }
 $('inside').innerHTML=html||'<p>No optional services enabled for this assignment.</p>'
}
function receive(e){
 const v=e.target.value
 if(v.byteLength<2||Date.now()-lastRead<1000)return
 const flags=v.getUint8(0)
 if((flags&4)&&!(flags&2)){msg('Sensor has lost skin contact.');return}
 if((flags&1)&&v.byteLength<3)return
 const bpm=flags&1?v.getUint16(1,true):v.getUint8(1)
 lastRead=Date.now()
 rpc({action:'observe',reading:{at:lastRead/1000,bpm}}).catch(e=>{stopWear();flashError(e)})
}
function sfloat(value){
 if([0x07fe,0x07ff,0x0800,0x0801,0x0802].includes(value))return NaN
 const exponent=(value<<16)>>28,mantissa=(value<<20)>>20
 return Number((mantissa*10**exponent).toPrecision(6))
}
async function oximeter(e){
 const v=e.target.value
 if(v.byteLength<5||Date.now()-lastRead<1000)return
 // Accept the minimum continuous PLX frame. Never discard unparsed quality flags.
 if(v.getUint8(0)!==0){msg('This oximeter has additional status fields. Use a validated device bridge.');return}
 const oxygen=sfloat(v.getUint16(1,true)),bpm=sfloat(v.getUint16(3,true))
 if(!(oxygen>0&&oxygen<=100&&bpm>0&&bpm<=65535)){msg('Sensor did not supply a usable reading.');return}
 lastRead=Date.now();const at=lastRead/1000
 try{
  await rpc({action:'observe',reading:{at,oxygen}})
  await rpc({action:'observe',reading:{at,bpm}})
 }catch(e){stopWear();flashError(e)}
}
async function pair(plx){
 lastRead=0
 if(!navigator.bluetooth)throw Error('Web Bluetooth unavailable. Use a compatible HTTPS browser or a configured FHIR source.')
 const id=plx?0x1822:'heart_rate'
 device=await navigator.bluetooth.requestDevice({filters:[{services:[id]}]})
 device.addEventListener('gattserverdisconnected',()=>{device=null;sensor=null;msg('Sensor disconnected.')})
 const gatt=await device.gatt.connect()
 const service=await gatt.getPrimaryService(id)
 sensor=await service.getCharacteristic(plx?0x2a5f:'heart_rate_measurement')
 sensor.addEventListener('characteristicvaluechanged',plx?oximeter:receive)
 await sensor.startNotifications()
}
function gps(){
 if(!navigator.geolocation)throw Error('Location unavailable')
 if(!confirm('Share your current position with this beneficiary and their authorized family contacts until stopped or the visit ends?'))return
 lastGPS=0
 geo=navigator.geolocation.watchPosition(pos=>{
  if(geo===null||Date.now()-lastGPS<3000)return
  lastGPS=Date.now()
  rpc({action:'gps',lat:pos.coords.latitude,lon:pos.coords.longitude,accuracy:pos.coords.accuracy,at:pos.timestamp/1000,consent:true}).catch(e=>{stopGPS();flashError(e)})
 },()=>{stopGPS();rpc({action:'gpsOff'}).catch(()=>{});msg('Location unavailable or permission declined.')},{enableHighAccuracy:true,maximumAge:0,timeout:20000})
}
async function video(incoming){
 if(cameraBusy)return
 cameraBusy=true
 const call=room.call
 try{
  endMedia()
  media=await navigator.mediaDevices.getUserMedia({video:true,audio:true})
  const pc=peer=new RTCPeerConnection({iceServers:room.ice||[]})
  $('me').srcObject=media;$('videos').hidden=false
  for(const track of media.getTracks())pc.addTrack(track,media)
  pc.ontrack=e=>{$('them').srcObject=e.streams[0]}
  pc.onconnectionstatechange=()=>{if(pc.connectionState==='failed'){msg('Call failed. Check the connection or TURN relay.');endMedia()}}
  if(incoming)await pc.setRemoteDescription({type:'offer',sdp:call.offer})
  await pc.setLocalDescription(incoming?await pc.createAnswer():await pc.createOffer())
  if(pc.iceGatheringState!=='complete')await new Promise(resolve=>{
   const timeout=setTimeout(resolve,7000)
   pc.onicegatheringstatechange=()=>{if(pc.iceGatheringState==='complete'){clearTimeout(timeout);resolve()}}
  })
  if(peer!==pc)throw Error('Call stopped')
  if(!pc.localDescription.sdp.includes('a=candidate:'))throw Error('No media route available. Check your network and TURN service.')
  room=await rpc({action:incoming?'answer':'offer',call:call?.id,sdp:pc.localDescription.sdp})
  activeCall=room.call.id
 }catch(e){endMedia();throw e}finally{cameraBusy=false}
}
$('inside').onclick=async e=>{
 const a=e.target.dataset.live;if(!a)return
 let p={action:a};msg('')
 try{
  if(['video','alerts','location'].includes(a)){
   p={action:'permissions',allow:allowed(a)?room.allowed.filter(k=>k!==a):[...room.allowed,a]}
   if(!allowed(a)&&!confirm('Allow your assigned family contacts to use '+a+'?'))return
  }else if(a==='wearable'){
   if(!room.wearable&&!confirm('Share new wearable readings with your assigned family contacts?'))return
   p.enabled=!room.wearable
  }else if(['SMS','WhatsApp'].includes(a)){
   const removing=room.channels.includes(a)
   if(!removing&&!confirm('Opt in to urgent family updates by '+a+' at your verified number? Message and data charges may apply. Turn off here anytime.'))return
   p={action:'subscribe',channels:removing?room.channels.filter(k=>k!==a):[...room.channels,a],optIn:true}
  }else if(a==='connect'||a==='plx'){await pair(a==='plx');return}
  else if(a==='disconnect'){stopWear();return}
  else if(a==='gps'){gps();return}
  else if(a==='stop'){stopGPS();p.action='gpsOff'}
  else if(a==='map'){if(confirm('Give this position to OpenStreetMap to display it?'))window.open('https://www.openstreetmap.org/#map=17/'+room.gps.lat+'/'+room.gps.lon,'_blank','noopener,noreferrer');return}
  else if(a==='call'||a==='answer'){await video(a==='answer');return}
  else if(a==='mic'||a==='camera'){const t=a==='mic'?media.getAudioTracks()[0]:media.getVideoTracks()[0];t.enabled=!t.enabled;return}
  else if(a==='hangup'){p.call=room.call.id;endMedia()}
  else if(a==='sos'){if(!confirm('Request immediate help from opted-in family contacts? This does not dispatch emergency services.'))return}
  else if(a==='ack')p.incident=room.incident.id
  room=await rpc(p)
 }catch(err){if(a==='connect'||a==='plx')stopWear();flashError(err)}finally{controls()}
}
async function refreshLive(){
 if(polling||cameraBusy||!['beneficiary','sponsor','caregiver'].includes(who()))return
 if(!selected){stopAll();liveBox.hidden=true;return}
 if(binding!==selected){stopAll();room=null;binding=selected}
 polling=true;liveBox.hidden=false
 try{
  const response=await rpc()
  if(cameraBusy)return
  room=response
  if(peer&&peer.signalingState==='have-local-offer'&&room.call?.answer&&room.call.id===activeCall)await peer.setRemoteDescription({type:'answer',sdp:room.call.answer})
  controls()
 }catch(e){stopAll();room=null;$('inside').textContent='Live connection unavailable. Reconnecting…';flashError(e)}
 finally{polling=false}
}
window.addEventListener('pagehide',()=>{
 if(geo!==null)fetch('/live/'+binding,{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'gpsOff'})}).catch(()=>{})
 stopAll()
})
setInterval(refreshLive,2000)
