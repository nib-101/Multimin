let sampling=[]
async function fleetRequest(path,data={}){
 const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Multimin':'1'},body:JSON.stringify(data)})
 if(!r.ok)throw Error([400,409].includes(r.status)?await r.text():'Request failed. Refresh before retrying.')
 if(r.headers.get('content-type')?.includes('application/json'))return r.json()
}
function matchesLabels(h,group,tag){
 return (!$(group).value||h.groups?.includes($(group).value))&&(!$(tag).value||h.tags?.includes($(tag).value))
}
function labelsFilter(selector,field){
 const el=$(selector), current=el.value
 const labels=[...new Set(hosts.flatMap(h=>h[field]||[]))].sort()
 el.replaceChildren(new Option('All '+field,''))
 for(const label of labels)el.add(new Option(label,label))
 if(labels.includes(current))el.value=current
}
function labelText(h){
 const names=[...(h.groups||[]),...(h.tags||[]).map(t=>'#'+t)]
 return names.length?'<small class="labels">'+escapeHTML(names.join(' · '))+'</small>':''
}
function editLabels(h){
 show(`<h2>Organize ${escapeHTML(h.name)}</h2>
 <form id="organize"><div class="labelFields">
 <label>Groups<input name="groups" placeholder="Home, Production"></label>
 <label>Tags<input name="tags" placeholder="DNS, Backup"></label></div>
 <small>Use groups for location or purpose and tags for labels. Separate each list with commas.</small><p>Pick services or Docker containers to track on the Monitoring tab. You can set up alerts in Settings.</p>
 <div class="switcher"><button type="button" data-kind="services"></button>
 <button type="button" data-kind="containers"></button></div>
 <input type="search" id="findMonitor" aria-label="Search monitors">
 <div role="status" id="inventoryNote"></div>
 <div id="choices"></div>
 <div class="logTools"><button class="primary">Save settings</button>
 <button type="button" id="discoverAgain">Refresh list</button></div></form>`)
 const f=$('#organize'), search=$('#findMonitor'), choices=$('#choices')
 for(const key of ['groups','tags'])f.elements[key].value=(h[key]||[]).join(', ')
 const selectedNames={services:new Set(h.services??['webmin']),containers:new Set(h.containers||[])}
 const limits={services:8,containers:128}, titles={services:'Services',containers:'Docker containers'}
 let kind='services', inventory={}, message=''
 function draw(){
  for(const b of f.querySelectorAll('[data-kind]')){
   const k=b.dataset.kind
   b.setAttribute('aria-pressed',k===kind)
   b.textContent=titles[k]+' · '+selectedNames[k].size+'/'+limits[k]
  }
  search.placeholder='Search '+titles[kind].toLowerCase()+'…'
  const services=kind==='services', chosen=selectedNames[kind], q=search.value.trim()
  const available=services?inventory.services||[]:Object.keys(inventory.containers||{})
  const names=[...new Set([...chosen,...available])].filter(n=>n.toLowerCase().includes(q.toLowerCase()))
  const manual=services&&/^[a-z0-9][a-z0-9_.@-]{0,62}$/i.test(q)&&!names.length
  if(manual)names.push(q)
  $('#inventoryNote').textContent=message||(services?available.length?'Select up to eight services.':'Enter a service name to add it manually.':
   inventory.dockerError||(available.length?'Tracks names across deployments.':'No containers found.'))
  choices.innerHTML=names.map((n,i)=>{
   const state=services?h.metrics?.services?.[n]:inventory.containers?.[n]
   return `<label><input type="checkbox" value="${i}" ${chosen.has(n)?'checked':''}>
    <span>${escapeHTML(n)}</span><small>${manual?'Add manually':escapeHTML(state||(!available.includes(n)?'Saved':''))}</small></label>`
  }).join('')||'<p>No matches</p>'
  function count(){
   for(const box of choices.querySelectorAll('input'))box.disabled=!box.checked&&chosen.size>=limits[kind]
   f.querySelector('[data-kind="'+kind+'"]').textContent=titles[kind]+' · '+chosen.size+'/'+limits[kind]
  }
  choices.onchange=e=>{
   const name=names[e.target.value]
   if(e.target.checked)chosen.add(name)
   else chosen.delete(name)
   count()
  }
  count()
 }
 async function discover(){
  const button=f.querySelector('#discoverAgain')
  button.disabled=true
  message='Discovering on '+h.name+'…'
  draw()
  try{inventory=await fleetRequest('/discover/'+h.id);message=''}
  catch(err){message=err.message}
  button.disabled=false
  if(f.isConnected)draw()
 }
 for(const b of f.querySelectorAll('[data-kind]'))b.onclick=()=>{
  kind=b.dataset.kind;search.value='';draw();search.focus()
 }
 search.oninput=draw
 search.onkeydown=e=>{if(e.key==='Enter')e.preventDefault()}
 $('#discoverAgain').onclick=discover
 discover()
 f.onsubmit=async e=>{
  e.preventDefault()
  const data=Object.fromEntries([...new FormData(f)].map(([k,v])=>[k,v.split(',').map(x=>x.trim()).filter(Boolean)]))
  for(const k in selectedNames)data[k]=[...selectedNames[k]]
  try{await fleetRequest('/labels/'+h.id,data);dialog.close();selected.clear();await refresh()}
  catch(err){alert(err.message)}
 }
}
function monitorBadges(h,field){
 const readings=h.metrics[field]||{}
 return Object.entries(readings).map(([s,v])=>`<em class="${offline(h)?'':['Running','Healthy'].includes(v)?'ok':'attention'}">${escapeHTML(s)} · ${escapeHTML(v)}</em>`).join('')
}
function fleetActions(targets,ready){
 const safe=ready.filter(h=>h.security?.length)
 const count=safe.reduce((n,h)=>n+h.security.length,0)
 $('#security').textContent='Security only ('+count+')'
 $('#security').disabled=!count
 $('#security').title='Check for updates first. Includes packages flagged by Webmin.'
 $('#security').onclick=()=>review(safe,false,true)
 $('#compare').disabled=!targets.length
 $('#compare').onclick=()=>comparePackages(targets)
 const explicit=visible.filter(h=>selected.has(h.id))
 $('#restart').textContent='Reboot selected'+(explicit.length?' ('+explicit.length+')':'')
 $('#restart').disabled=!explicit.length||explicit.some(h=>busy(h)||offline(h))
 $('#restart').title=explicit.some(offline)?'Deselect unreachable servers before rebooting':'Select servers to reboot'
 $('#restart').onclick=()=>reviewReboot(explicit)
}
function comparePackages(list){
 show(`<h2>Compare installed versions</h2><p>${list.length} servers · Enter the full package name, such as openssh-server.</p>
 <form id="comparison"><input name="package" aria-label="Package name" placeholder="openssl" required><button class="primary">Compare</button></form><div id="matrix"></div>`)
 const f=$('#comparison'), matrix=$('#matrix')
 f.onsubmit=async e=>{
  e.preventDefault()
  const name=f.elements.package.value.trim()
  f.querySelector('button').disabled=true
  matrix.textContent='Reading installed versions…'
  try{
   const versions=await fleetRequest('/compare',{ids:list.map(h=>h.id),package:name})
   const distinct=new Set(Object.values(versions).filter(v=>!['Unavailable','Not listed'].includes(v)))
   matrix.innerHTML=`<p>${escapeHTML(name)} · ${distinct.size} distinct installed versions${demo?' · simulated':''}</p>
    <div class="panel"><table><thead><tr><th>Server</th><th>Installed</th></tr></thead><tbody>${list.map(h=>`<tr><td>${escapeHTML(h.name)}</td><td>${escapeHTML(versions[h.id])}</td></tr>`).join('')}</tbody></table></div>`
  }catch(err){matrix.textContent=err.message}
  finally{f.querySelector('button').disabled=false}
 }
}
async function reviewReboot(list){
 const ids=list.map(h=>h.id)
 try{
  const plan=await fleetRequest('/reboot/review',{ids})
  show(`<h2>Confirm system reboot</h2>
   <p class="warning">${demo?'Simulated only.':'These machines may go offline together. Running jobs and connections will be interrupted.'}</p>
   ${list.map((h,i)=>`<p><strong>${escapeHTML(h.name)}</strong> · ${escapeHTML(plan.addresses[i])}${reboot(h)}</p>`).join('')}
   <form id="rebootForm"><label>Type <strong>${escapeHTML(plan.phrase)}</strong> within 90 seconds<input required name="confirm" autocomplete="off"></label>
   <button class="danger" disabled>Reboot ${ids.length} now</button> <button type="button" id="cancelReboot">Cancel</button></form>`)
  const form=$('#rebootForm'), confirm=form.elements.confirm, button=form.querySelector('button')
  $('#cancelReboot').onclick=()=>dialog.close()
  confirm.oninput=()=>button.disabled=confirm.value!==plan.phrase
  form.onsubmit=async e=>{
   e.preventDefault()
   if(button.disabled)return
   button.disabled=true
   try{
    await fleetRequest('/reboot/confirm',{ids,nonce:plan.nonce,confirm:confirm.value})
    selected.clear()
   }catch(err){alert(err.message)}
   dialog.close()
   await refresh()
  }
 }catch(err){alert(err.message)}
}
function gauge(label,value){
 return `<div>${label}<strong>${value==null?'—':value+'%'}</strong>
 <meter min="0" max="100" low="75" high="90" optimum="10" value="${value??0}" aria-label="${label}" ${value==null?'hidden':''}></meter></div>`
}
function renderHealth(){
 for(const id of ['#groupFilter','#healthGroup'])labelsFilter(id,'groups')
 for(const id of ['#tagFilter','#healthTag'])labelsFilter(id,'tags')
 const list=hosts.filter(h=>matchesLabels(h,'#healthGroup','#healthTag'))
 const stopped=list.filter(h=>!offline(h)&&Object.values(h.metrics?.services||{}).includes('Stopped')).length
 const degraded=list.filter(h=>!offline(h)&&Object.values(h.metrics?.containers||{}).some(v=>!['Healthy','Running'].includes(v))).length
 $('#healthSummary').textContent=list.length+' servers · '+stopped+' with stopped services · '+degraded+' with container warnings'+outageCount(list)+(demo?' · Simulated':'')
 $('#metrics').disabled=!!sampling.length
 $('#metrics').textContent=sampling.length?'Refreshing '+sampling.length+'…':'Refresh metrics'
 $('#healthCards').innerHTML=list.map(h=>{
  const m=h.metrics, up=m?.uptime
  const body=offline(h)&&(!m||m.error)?'':!m||m.error?`<p>${sampling.includes(h.id)?'Collecting…':m?.error?'Metrics unavailable · '+escapeHTML(m.error):'No sample yet. Check Webmin access and refresh.'}</p>`:`
   <p>${escapeHTML(m.os||'OS unknown')}<small>Kernel · ${escapeHTML(m.kernel||'Unknown')}</small></p>
   <div class="gauges">${gauge('CPU',m.cpu)}${gauge('Memory',m.memory)}${gauge('Disk',m.disk)}</div>
   <p>Uptime · ${up==null?'Unknown':Math.floor(up/86400)+'d '+Math.floor(up/3600%24)+'h '+Math.floor(up/60%60)+'m'}
   <small>Last boot · ${m.boot?time(m.boot):'Unknown'}</small></p>
   <div class="services">${monitorBadges(h,'services')||'No services configured'}</div>
   ${h.containers?.length?'<strong>Docker containers</strong><div class="services">'+monitorBadges(h,'containers')+'</div>':''}`
  return `<div class="panel healthCard"><button>Configure</button><h3>${escapeHTML(h.name)}</h3>${labelText(h)}
   ${offline(h)?connectionPanel(h):''}
   ${offline(h)&&body?'<strong class="warning">Last known readings · stale</strong>':''}
   ${body}
   <small>${m?.checked&&!m.error?'Sampled '+time(m.checked):''}</small></div>`
 }).join('')||'<p>No matching servers.</p>'
 document.querySelectorAll('.healthCard').forEach((card,i)=>{
  card.querySelector('button').onclick=()=>editLabels(list[i])
  bindRetry(card,list[i])
 })
 expiryAlerts()
}
function expiryAlerts(){
 for(const k of Object.keys(localStorage)){
  if(k.startsWith('expiry:')&&!hosts.some(h=>k==='expiry:'+h.id))localStorage.removeItem(k)
 }
 const soon=hosts.filter(h=>h.certificate?.expires&&daysLeft(h.certificate)<=Number($('#warningDays').value))
 const box=$('#expiryNotice')
 box.hidden=!soon.length
 box.textContent=soon.map(h=>h.name+' · '+(daysLeft(h.certificate)<=0?'Certificate expired':'Certificate expires in '+daysLeft(h.certificate)+' days')).join('   /   ')
 const enabled=!demo&&localStorage.expiryAlerts==='on'&&window.Notification?.permission==='granted'
 $('#alerts').textContent=enabled?'Disable browser alerts':'Enable browser alerts'
 if(enabled)for(const h of soon){
  const days=daysLeft(h.certificate), key='expiry:'+h.id
  const stage=h.certificate.pin+':'+(days<=0?0:days<=7?7:days<=14?14:'soon')
  if(localStorage[key]===stage)continue
  try{
   new Notification('Multimin · '+h.name,{body:days<=0?'Certificate expired':'Certificate expires in '+days+' days',tag:key})
   localStorage[key]=stage
  }catch{$('#alertNote').textContent='Browser notifications unavailable. In-app alerts remain on.'}
 }
}
function setupFleet(){
 for(const id of ['#groupFilter','#tagFilter'])$(id).onchange=()=>{selected.clear();render()}
 for(const id of ['#healthGroup','#healthTag'])$(id).onchange=renderHealth
 $('#healthNav').onclick=()=>{
  switchPage('healthNav')
  if(!hosts.some(h=>h.metrics))$('#metrics').click()
  else refresh()
 }
 $('#metrics').onclick=async()=>{
  try{await fleetRequest('/metrics');await refresh()}catch(err){alert(err.message)}
 }
 $('#alerts').onclick=async()=>{
  if(!window.Notification)return alert('Browser notifications require HTTPS or localhost and browser support.')
  if(localStorage.expiryAlerts==='on'&&Notification.permission==='granted')localStorage.expiryAlerts='off'
  else if(await Notification.requestPermission()==='granted')localStorage.expiryAlerts='on'
  else return alert('Allow notifications in your browser settings to receive certificate alerts.')
  expiryAlerts()
 }
}

function outageCount(list){
 const down=list.filter(offline).length
 return down?' · '+down+' unreachable':''
}
function connectionPanel(h){
 const checking=sampling.includes(h.id)||busy(h)
 return `<div class="connection">
  <strong>Unreachable · ${escapeHTML(h.link.reason)}</strong>
  <small>Since ${time(h.link.since)}</small>
  <small>Last contact · ${h.link.seen?time(h.link.seen):'Unknown'}</small>
  <small>Last attempt · ${time(h.link.checked)}</small>
  ${['Verify manually','Verify certificate','Reboot unconfirmed','Interrupted · verify manually'].includes(h.status)?'<p>'+escapeHTML(h.status)+' · Review Activity before retrying any changes.</p>':''}
  <button class="retryLink" ${checking?'disabled':''}>${checking?'Checking…':'Retry connection'}</button>
  <small>Automatic retry about once a minute</small>
 </div>`
}
function bindRetry(root,h){
 const button=root.querySelector('.retryLink')
 if(!button)return
 button.onclick=async()=>{
  button.disabled=true
  if(dialog.open)dialog.close()
  try{await fleetRequest('/retry/'+h.id)}catch(e){alert(e.message)}
  await refresh()
 }
}
