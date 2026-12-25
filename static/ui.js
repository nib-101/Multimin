const $=s=>document.querySelector(s), dialog=$('dialog'), content=$('#content')
let original=[], hosts=[], demo=false, selected=new Set(), visible=[]
const escapeHTML=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
const time=t=>new Date(t*1000).toLocaleString()
const busy=h=>['Installing','Checking','Renewing','Rebooting'].includes(h.status)
const offline=h=>!!h.link?.reason
const current=h=>!offline(h)&&h.status==='Current'
const eligible=h=>!offline(h)&&h.status==='Updates available'
const needsReboot=h=>h.reboot===true&&!offline(h)&&h.status!=='Rebooting'
const canReboot=h=>!h.dockerReview&&!offline(h)&&(current(h)||eligible(h))&&(demo||h.transport==='Native RPC')
let rebootOnly=false
function serverStatus(h){
 if(h.status==='Rebooting')return `<em class="rebootBadge rebootProgress"><span aria-hidden="true">↻</span>${escapeHTML(displayStatus(h))}</em>`
 const failed=['Reboot cancelled','Reboot unconfirmed','Reboot confirmed · check Docker'].includes(h.status)
 const color=failed?'rebootFailed':offline(h)?'attention':current(h)?'ok':busy(h)?'working':''
 return `<em class="${color}">●　${escapeHTML(displayStatus(h))}</em>`
}
function reboot(h,action=false){
 if(offline(h))return '<small>'+escapeHTML(h.link.reason)+'</small>'
 if(h.status==='Rebooting')return ''
 if(needsReboot(h)){
  const label='<span aria-hidden="true">↻</span> Reboot required'
  return action&&canReboot(h)
   ?`<button class="rebootBadge" title="Review reboot" aria-label="Review reboot for ${escapeHTML(h.name)}">${label}</button>`
   :`<small class="rebootBadge">${label}</small>`
 }
 if(demo)return ''
 return '<small>'+(h.reboot===false?'No reboot currently flagged':'Reboot status unknown')+'</small>'
}
function uptime(h,details=false){
 const m=h.metrics
 const age=Date.now()/1000-m?.checked
 const stale=offline(h)||h.status==='Rebooting'||m?.error||!Number.isFinite(age)||age>600||age< -60
 const valid=Number.isFinite(m?.uptime)&&m.uptime>=0
 const reason=offline(h)?'Server unreachable':h.status==='Rebooting'?'Reboot in progress':!valid||m?.error?'Uptime unavailable':'Waiting for a fresh reading'
 if(stale||!valid)return details?'<small>Uptime · '+reason+'</small>':'<span title="'+reason+'">—</span>'
 const minutes=Math.floor((m.uptime+Math.max(0,age))/60)
 const hours=Math.floor(minutes/60)
 const value=hours>=24?Math.floor(hours/24)+'d '+hours%24+'h':hours?hours+'h '+minutes%60+'m':minutes?minutes+'m':'<1m'
 const boot='Last boot · '+(m.boot?time(m.boot):'Unknown')
 return details?`<p class="uptime">Uptime · ${escapeHTML(value)}<small>${escapeHTML(boot)}</small></p>`:
  `<span class="uptime" title="${escapeHTML(boot)}">${escapeHTML(value)}</span>`
}
function theme(){
 document.documentElement.classList.toggle('light',localStorage.light==='yes')
 $('#mode').title=localStorage.light==='yes'?'Switch to dark mode':'Switch to light mode'
 $('#palette').selectedIndex=Number(localStorage.palette||0)
 document.documentElement.dataset.theme=$('#palette').value

}
$('#mode').onclick=()=>{localStorage.light=localStorage.light==='yes'?'no':'yes';theme()}
$('#palette').onchange=e=>{localStorage.palette=e.target.selectedIndex;theme()}
theme()
function render(){
 const mode=localStorage.serverSort||'custom'
 hosts=[...original]
 if(mode==='asc'||mode==='desc'){
  const byName=new Intl.Collator(undefined,{numeric:true,sensitivity:'base'})
  hosts.sort((a,b)=>byName.compare(a.name,b.name)*(mode==='asc'?1:-1))
 }
 document.querySelectorAll('.sort').forEach(s=>s.value=mode)
 document.querySelectorAll('.arrange').forEach(b=>b.disabled=hosts.length<2)
 renderCertificates()
 renderHealth()
 const matching=hosts.filter(h=>matchesLabels(h,"#groupFilter","#tagFilter")&&(h.name+' '+h.address).toLowerCase().includes($('#query').value.toLowerCase()))
 const required=matching.filter(needsReboot)
 const filter=$('#rebootFilter')
 filter.textContent='↻ '+required.length+(required.length===1?' reboot required':' reboots required')+(rebootOnly?' · Clear filter ×':'')
 filter.setAttribute('aria-pressed',String(rebootOnly))
 filter.title=rebootOnly?'Clear reboot filter':'Show servers that need a reboot'
 filter.disabled=!rebootOnly&&!required.length
 visible=rebootOnly?required:matching
 const targets=visible.filter(h=>!selected.size||selected.has(h.id))
 const ready=targets.filter(eligible)
 fleetActions(targets,ready)
 $('#label').textContent=demo?'DEMO  /  SIMULATED SERVERS':'WEBMIN FLEET'
 $('#summary').textContent=hosts.length+' servers  ·  '+hosts.filter(eligible).reduce((n,h)=>n+h.packages.length,0)+' pending updates  ·  '+hosts.filter(current).length+' current'+outageCount(hosts)
 $('#add').hidden=demo
 $('#scan').textContent=selected.size?'Check selected ('+selected.size+')':'↻　Check visible'
 $('#scan').disabled=!targets.some(h=>!busy(h))
 $('#scan').onclick=()=>act('scan',targets.filter(h=>!busy(h)))
 $('#review').disabled=!ready.length
 $('#review').textContent=(selected.size?'Review selected':'Review updates')+' ('+ready.length+') →'
 $('#review').onclick=()=>review(ready)
 $('#all').checked=visible.length>0&&visible.every(h=>selected.has(h.id))
 $('#servers').innerHTML=visible.map(h=>`<tr><td><input type="checkbox" aria-label="Select server" ${selected.has(h.id)?'checked':''}></td><td><i>▤</i>${escapeHTML(h.name)}<small>${escapeHTML(h.address)}</small>${labelText(h)}</td><td>${serverStatus(h)}${certWarning(h)}${h.dockerReview?'<small class="warning">Check Docker in Details</small>':''}${reboot(h,true)}</td><td>${eligible(h)?h.packages.length:current(h)?0:'—'}</td><td>${uptime(h)}</td><td><small>${time(offline(h)?h.link.checked:h.timestamp)}</small></td><td><button class="details">Details ›</button></td></tr>`).join('')||'<tr><td colspan="7">'+(hosts.length?'No matches. Try a different search or filter.':'Choose Add server to check your first Webmin server for updates.')+'</td></tr>'
 document.querySelectorAll('#servers tr').forEach((row,i)=>{
  const h=visible[i]
  if(!h)return
  row.querySelector('input').onchange=e=>{select(h,e.target.checked);render()}
  const badge=row.querySelector('button.rebootBadge')
  if(badge)badge.onclick=()=>reviewReboot([h])
  row.querySelector('.details').onclick=()=>review([h],true)
 })
}
function select(h,on){if(on)selected.add(h.id);else selected.delete(h.id)}
$('#rebootFilter').onclick=()=>{rebootOnly=!rebootOnly;selected.clear();render()}
$('#all').onchange=e=>{visible.forEach(h=>select(h,e.target.checked));render()}
$('#query').oninput=()=>{selected.clear();render()}
function show(html){content.innerHTML=html;dialog.showModal()}
$('#closeBtn').onclick=()=>dialog.close()
dialog.onclose=()=>{
 if(dialog.open)return
 const finish=content.querySelector('#tourDone, #addWebmin[data-tour]')
 content.replaceChildren()
 if(finish)finishTour()
}
$('#fleet').onclick=()=>{switchPage('fleet');rebootOnly=false;$('#query').value='';selected.clear();render()}
$("#historyBtn").onclick=()=>openHistory()
function review(list,details=false,securityOnly=false){
 const can=list.every(eligible)
 const candidate=(h,pkg)=>!securityOnly||h.security?.includes(pkg)
 const groups=list.map((h,i)=>`
  <strong>${escapeHTML(h.name)} · ${escapeHTML(h.address)}</strong>${reboot(h)}
  ${details?uptime(h,true):''}
  ${details&&h.dockerReview?'<p class="warning">A previous reboot needs review.</p><button id="dockerRecovery">Check Docker</button>':''}
  ${details&&needsReboot(h)&&canReboot(h)?'<button id="reviewReboot">Review reboot</button>':''}
  ${can?`<fieldset><legend><label><input type="checkbox" class="group"> All ${h.packages.filter(p=>candidate(h,p)).length} updates</label></legend>
   ${h.packages.map((pkg,n)=>{
    if(!candidate(h,pkg))return ''
    const [name,...version]=pkg.split(' ')
    return `<label class="pkg"><input type="checkbox" value="${n}">${escapeHTML(name)}${h.security?.includes(pkg)?'<em>Security</em>':''}<code>${escapeHTML(version.join(' '))}</code></label>`
   }).join('')}</fieldset>`:`<p>${escapeHTML(displayStatus(h))}</p>`}`).join('')
 show('<h2>'+(details?'Server details':securityOnly?'Security updates':'Review updates')+'</h2>'+
  (securityOnly?'<p>Only updates flagged by Webmin as security updates are shown. APT may also change dependencies.</p>':'')+
  (can?'<label class="bulk"><input type="checkbox" id="every"> Select all updates</label>':'')+
  groups+(can?`<p>${demo?'Simulated only.':'APT chooses versions when you install and may update related packages or restart services. The reboot notice shows the last check. Check again after installing. Multimin won’t request a reboot.'}</p>
  <button class="primary" id="install" disabled>Choose updates</button>`:'')+
  (details&&!demo&&!busy(list[0])?' <button id="remove">Remove</button>':''))
 if(can){
  const boxes=[...content.querySelectorAll('fieldset')]
  const every=$('#every'), install=$('#install')
  function sync(toggle,items){
   const count=items.filter(x=>x.checked).length
   toggle.checked=count===items.length
   toggle.indeterminate=count>0&&count<items.length
  }
  function update(){
   const picks={}
   let count=0
   boxes.forEach((box,i)=>{
    const items=[...box.querySelectorAll('.pkg input')]
    sync(box.querySelector('.group'),items)
    const chosen=items.filter(x=>x.checked).map(x=>Number(x.value))
    if(chosen.length)picks[list[i].id]=chosen
    count+=chosen.length
   })
   sync(every,[...content.querySelectorAll('.pkg input')])
   const targets=list.filter(h=>picks[h.id])
   install.disabled=!count
   install.textContent=count?`Confirm ${count} update${count===1?'':'s'} on ${targets.length} server${targets.length===1?'':'s'}`:'Choose updates'
   install.onclick=()=>act('install',targets,{securityOnly,picks,tokens:Object.fromEntries(targets.map(h=>[h.id,h.token]))})
  }
  for(const box of boxes){
   box.onchange=e=>{
    if(e.target.matches('.group'))box.querySelectorAll('.pkg input').forEach(x=>x.checked=e.target.checked)
    update()
   }
  }
  every.onchange=()=>{
   content.querySelectorAll('.pkg input').forEach(x=>x.checked=every.checked)
   update()
  }
 }
 if(details){
  if($('#dockerRecovery'))$('#dockerRecovery').onclick=()=>reviewDockerRecovery(list[0])
  if($('#reviewReboot'))$('#reviewReboot').onclick=()=>reviewReboot([list[0]])
  if(offline(list[0])){
   content.insertAdjacentHTML('beforeend',connectionPanel(list[0]))
   bindRetry(content,list[0])
  }
  content.insertAdjacentHTML("beforeend",' <button id="serverHistory">View activity</button>')
  content.insertAdjacentHTML('beforeend',' <button id="editLabels">Groups, tags & services</button>')
  $('#editLabels').onclick=()=>editLabels(list[0])
  $("#serverHistory").onclick=()=>openHistory(list[0].id)
 }
 if($('#remove')){
  const h=list[0]
  if(h.transport)content.insertAdjacentHTML("beforeend","<p>Last connection · "+escapeHTML(h.transport)+"</p>")
  if(h.status==='Missing XML::Parser'){
   content.insertAdjacentHTML('beforeend','<p>Native RPC was unavailable. The XML-RPC fallback requires XML::Parser. On the Debian or Ubuntu Webmin server, run <code>sudo apt install libxml-parser-perl</code>, then retry.</p><button id="retry">Retry check</button>')
   $('#retry').onclick=()=>act('scan',list)
  }
  if(h.renewalError)content.insertAdjacentHTML('beforeend','<p class="warning">'+escapeHTML(h.renewalError)+'</p>')
  if(h.certificate)content.insertAdjacentHTML('beforeend','<p>'+escapeHTML(certStatus(h))+'</p>')
  if(h.pin){
   content.insertAdjacentHTML('beforeend','<p>Trusted SHA-256<br>'+escapeHTML(h.pin)+'</p><button id="unpin">Restore standard TLS</button>')
   $('#unpin').onclick=()=>confirmTrust(h,null)
  }
  content.insertAdjacentHTML('beforeend',' <button id="inspect">View certificate</button>')
  $('#inspect').onclick=()=>openCertificate(h)
 }
 if(demo&&details&&!busy(list[0])){
  content.insertAdjacentHTML('beforeend',' <button id="inspect">View certificate</button>')
  $('#inspect').onclick=()=>openCertificate(list[0])
 }
 if($('#remove'))$('#remove').onclick=()=>reviewRemoval(list[0])
}
$('#add').onclick=()=>addServer()
function addServer(onResult){
 show('<h2>Add Webmin server</h2><p>Multimin will check for updates over HTTPS. Nothing will be installed.</p><form id="addWebmin"><label>Display name<input required name="name" placeholder="Home server"></label><label>Webmin address and port<input required name="address" placeholder="server.lan:10000"></label><label>Webmin username<input required name="user" autocomplete="username"></label><label>Webmin password<input required name="password" type="password" autocomplete="current-password"></label><p>Use a Webmin account with remote command (RPC) access. If you use a self-signed certificate, verify it in Details after saving.</p><button class="primary">Save and check</button></form>')
 const form=$('#addWebmin')
 if(onResult)form.dataset.tour='yes'
 form.onsubmit=async e=>{
  e.preventDefault()
  // Submitting closes the form. Wait for the save result before finishing setup.
  delete form.dataset.tour
  const saved=await act('add',[],Object.fromEntries(new FormData(e.target)))
  onResult?.(saved)
 }
}
async function act(op,list,extra={}){
 dialog.close()
 try{
  const r=await fetch('/action',{method:'POST',headers:{'Content-Type':'application/json','X-Multimin':'1'},body:JSON.stringify({op,ids:list.map(h=>h.id),...extra})})
  if(!r.ok)throw Error(r.status===400||r.status===409?await r.text():'Request failed')
  selected.clear()
  await refresh()
  return true
 }catch(err){alert(err.message);return false}
}
async function refresh(){
 if(verifying)return
 try{
  const data=await (await fetch('/state')).json()
  original=data.hosts;demo=data.demo;sampling=data.refreshing||[]
  $('#notice').textContent=''
  render()
  startup()
 }catch{$('#notice').textContent='Connection lost. Results may be out of date.'}
}
document.querySelectorAll('.sort').forEach(s=>s.onchange=()=>{
 localStorage.serverSort=s.value
 render()
})
document.querySelectorAll('.arrange').forEach(b=>b.onclick=arrange)
function arrange(){
 const previous=original.map(h=>h.id)
 const draft=[...hosts]
 show('<h2>Reorder servers</h2><p>Drag rows or use the arrows. Saving sets the custom order for the whole fleet.</p><div id="draft"></div><button class="primary" id="saveOrder">Save custom order</button> <button id="cancelOrder">Cancel</button>')
 let drag=null
 function move(from,to,focus){
  if(from===to||to<0||to>=draft.length)return
  draft.splice(to,0,draft.splice(from,1)[0])
  draw()
  const row=$('#draft').children[to]
  const btn=row.querySelector(focus||'button:enabled')
  if(btn&&!btn.disabled)btn.focus()
  else row.querySelector('button:enabled').focus()
 }
 function draw(){
  $('#draft').innerHTML=draft.map((h,i)=>`<div class="orderRow" draggable="true">
   <i>⠿</i><span>${escapeHTML(h.name)}<small>${escapeHTML(h.address)}</small></span>
   <button class="up" aria-label="Move up" ${i===0?'disabled':''}>↑</button>
   <button class="down" aria-label="Move down" ${i===draft.length-1?'disabled':''}>↓</button></div>`).join('')
  document.querySelectorAll('.orderRow').forEach((row,i)=>{
   row.querySelector('.up').onclick=()=>move(i,i-1,'.up')
   row.querySelector('.down').onclick=()=>move(i,i+1,'.down')
   row.ondragstart=e=>{drag=i;e.dataTransfer.setData('text/plain',String(i))}
   row.ondragover=e=>{if(drag!==null){e.preventDefault();row.classList.add('over')}}
   row.ondragleave=()=>row.classList.remove('over')
   row.ondragend=()=>{drag=null;row.classList.remove('over')}
   row.ondrop=e=>{e.preventDefault();row.classList.remove('over');if(drag!==null)move(drag,i);drag=null}
  })
 }
 draw()
 $('#cancelOrder').onclick=()=>dialog.close()
 $('#saveOrder').onclick=async e=>{
  e.target.disabled=true
  try{
   const r=await fetch('/order',{method:'POST',headers:{'Content-Type':'application/json','X-Multimin':'1'},body:JSON.stringify({previous,ids:draft.map(h=>h.id)})})
   if(!r.ok)throw Error(r.status===409?await r.text():'Could not save order')
   localStorage.serverSort='custom'
   dialog.close()
   await refresh()
  }catch(err){alert(err.message);e.target.disabled=false}
 }
}
setupCertificates()
setupFleet()
refresh()
setInterval(()=>{if(hosts.some(busy)||sampling.length)refresh()},1500)
// Refresh cached metrics without triggering new Webmin checks.
setInterval(()=>{if(!document.hidden&&!$('#overview').hidden&&!dialog.open&&!hosts.some(busy))refresh()},60000)
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!$('#overview').hidden&&!dialog.open)refresh()})
setInterval(()=>{if(!document.hidden&&!$('#healthPage').hidden&&!dialog.open)refresh()},30000)
