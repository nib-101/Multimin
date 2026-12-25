function activityDuration(seconds){
 const minutes=Math.floor(seconds/60), rest=seconds%60
 return minutes?minutes+'m'+(rest?' '+rest+'s':''):rest+'s'
}

function rebootReport(event,opened){
 const {stopped,requested,healthy}=event.dockerResult
 const row=(label,value)=>`<div class="rebootLine"><span>${label}</span><strong>${escapeHTML(value)}</strong></div>`
 function expand(key,title,body){
  const id=event.id+'-'+key
  return `<details data-id="${escapeHTML(id)}" ${opened.has(id)?'open':''}><summary>${title}</summary>${body}</details>`
 }
 function group(key,label,names){
  if(names.length<2)return row(label,names[0]||'None')
  return expand(key,row(label,names.length+' containers'),
   '<ul>'+names.map(name=>'<li>'+escapeHTML(name)+'</li>').join('')+'</ul>')
 }
 const lines=[group('stopped','Containers stopped',stopped),row('System reboot','Confirmed')]
 if(requested){
  const independent=stopped.filter(name=>!requested.includes(name))
  lines.push(group('independent','Running without a start request',independent),
             group('requested','Start requested by Multimin',requested),
             row('Running after reboot',stopped.length+' of '+stopped.length))
  if(healthy){
   if(healthy.length)lines.push(group('healthy','Passed Docker health checks',healthy))
   const unchecked=stopped.filter(name=>!healthy.includes(name))
   if(unchecked.length)lines.push(group('unchecked','No health check configured',unchecked))
  }
 }else{
  lines.push(row('Container startup','Left to Docker'),row('Running after reboot','Not checked'))
 }
 if(event.detail)lines.push(expand('log','Original log','<p>'+escapeHTML(event.detail)+'</p>'))
 return '<div class="rebootReport">'+lines.join('')+'</div>'
}

async function openHistory(server=''){
 switchPage('historyBtn')
 $('#historyPage').innerHTML=`<section><div class="eyebrow">FLEET HISTORY</div>
  <h1>Activity</h1><p id="logCount" role="status">Loading…</p>
  <button class="primary" id="logExport" disabled>Export CSV</button></section>
  <div class="panel" id="activity">
  <div class="logFilters">
   <input type="search" id="logSearch" aria-label="Search activity" placeholder="Search packages, versions or servers…">
   <select id="logServer" aria-label="Filter by server"><option value="">All servers</option></select>
   <select id="logType" aria-label="Filter by action"><option value="">All actions</option>
    <option value="Install">Package installs</option><option value="Check">Update checks</option>
    <option>Notification</option><option>Connection</option><option>Reboot</option><option>Certificate</option><option>Server</option><option>Legacy</option></select>
   <select id="logOutcome" aria-label="Filter by outcome"><option value="">All outcomes</option>
    <option>Verified</option><option>Completed</option><option>Running</option><option>Attention</option><option>Expired</option><option>Legacy</option></select>
   <label>From <input type="date" id="logFrom"></label><label>To <input type="date" id="logTo"></label>
  </div>
  <div class="logTools"><h2>Events</h2><span></span><button id="logReset">Reset filters</button></div>
  <div id="logRows"></div><button hidden id="moreLog">Show more</button>
 </div>`
 const panel=$('#activity'), filters=$('.logFilters'), servers=$('#logServer')
 let entries=[], matches=[], limit=30
 const values=new Map(hosts.map(h=>[h.id,h.name]))
 function identify(e){
  if(e.server)return e.server
  const ids=hosts.filter(h=>h.name===e.name)
  return ids.length===1?ids[0].id:'legacy-'+e.name
 }
 function renderLog(){
  const terms=$('#logSearch').value.toLowerCase().trim().split(/\s+/)
  const type=$('#logType').value, outcome=$('#logOutcome').value
  const from=$('#logFrom').value, to=$('#logTo').value
  matches=entries.filter(e=>{
   if(servers.value&&servers.value!==e.owner||type&&type!==e.kind||outcome&&outcome!==e.outcome)return false
   if(from&&e.day<from||to&&e.day>to)return false
   return terms.every(t=>e.search.includes(t))
  })
  $('#logCount').textContent=matches.length+' of '+entries.length+' events'
  $('#logExport').disabled=!matches.length
  $('#moreLog').hidden=matches.length<=limit
  const opened=new Set([...panel.querySelectorAll('details[open]')].map(d=>d.dataset.id))
  $('#logRows').innerHTML=matches.slice(0,limit).map(e=>{
   const title=e.kind==='Install'?(e.outcome==='Verified'?'Version verified by Webmin':e.outcome==='Running'?'Installing':'Update needs review'):e.status
   const badge=e.simulated?'Simulated':e.outcome
   const tone=e.outcome==='Attention'?'attention':['Verified','Completed'].includes(e.outcome)?'ok':''
   const packages=e.packages.map(p=>escapeHTML(p.name))
   const summary=packages.slice(0,3).join(', ')+(packages.length>3?' +'+(packages.length-3):'')
   return `<details data-id="${escapeHTML(e.id)}" ${opened.has(e.id)?'open':''}>
    <summary><em class="${tone}">${escapeHTML(badge)}</em><strong>${escapeHTML(e.name)}</strong> · ${escapeHTML(title)}
    ${summary?'<div class="logNames">'+summary+'</div>':''}
    <small>${time(e.time)} · ${escapeHTML(e.kind)}${e.duration!=null?' · '+activityDuration(e.duration):''}</small></summary>
    ${e.kind==='Legacy'?'<p>Earlier status record. Package details weren’t recorded.</p>':''}
    ${e.address?'<small>'+escapeHTML(e.address)+'</small>':''}
    ${e.securityOnly?'<small>Security updates only</small>':''}
    ${e.dockerResult?rebootReport(e,opened):e.detail?'<p class="warning">'+escapeHTML(e.detail)+'</p>':''}
    ${packages.length?`<div class="panel"><table><thead><tr><th>Package</th><th>Previous</th><th>Requested</th><th>Installed</th></tr></thead>
     <tbody>${e.packages.map(p=>`<tr><td>${escapeHTML(p.name)}</td><td>${escapeHTML(p.previous||'—')}</td><td>${escapeHTML(p.target||'—')}</td><td>${escapeHTML(p.installed||'—')}${p.verified?' ✓':''}</td></tr>`).join('')}</tbody></table></div>`:''}
    ${e.reported?.length?'<p>Reported by Webmin · '+escapeHTML(e.reported.join(', '))+'</p>':''}
    ${e.remaining!=null?`<p>${e.remaining} updates remaining · ${e.reboot===true?'Reboot required':e.reboot===false?'No reboot flagged':'Reboot status unknown'}</p>`:''}
   </details>`
  }).join('')||'<p>No matching activity.</p>'
 }
 filters.oninput=()=>{limit=30;renderLog()}
 $('#logReset').onclick=()=>{
  filters.querySelectorAll('input,select').forEach(el=>el.value='')
  filters.oninput()
 }
 $('#moreLog').onclick=()=>{limit+=30;renderLog()}
 $('#logExport').onclick=()=>{
  const snapshot=matches.slice()
  show(`<h2>Export ${snapshot.length} events</h2>
   <p>The summary shows daily totals by action and result. It leaves out names, addresses, exact times and package details.</p>
   <button class="primary" id="exportSummary">Download summary CSV</button>
   <p>The full export includes server addresses, package versions and operational details. Keep this file private.</p>
   <button id="exportFull">Download full CSV</button>`)
  $('#exportSummary').onclick=()=>{exportSummary(snapshot);dialog.close()}
  $('#exportFull').onclick=()=>{exportHistory(snapshot);dialog.close()}
 }
 async function loadLog(){
  try{
   const r=await fetch('/activity')
   if(!r.ok)throw Error()
   const data=await r.json()
   if(!panel.isConnected)return
   entries=data.map(e=>{
    const owner=identify(e)
    if(!values.has(owner))values.set(owner,e.name+' (historical)')
    const day=new Date(e.time*1000).toLocaleDateString('sv-SE')
    const search=[e.name,e.address,e.kind,e.status,e.outcome,e.detail,day,...(e.reported||[]),
     ...e.packages.flatMap(p=>[p.name,p.previous,p.target,p.installed])].join(' ').toLowerCase()
    return {...e,owner,day,search}
   })
   if(servers.options.length===1){
    values.forEach((name,id)=>servers.add(new Option(name,id)))
    servers.value=server
   }
   renderLog()
   if(entries.some(e=>e.outcome==='Running'))setTimeout(()=>{if(panel.isConnected)loadLog()},2000)
  }catch{if(panel.isConnected)$('#logCount').textContent='Could not load activity. Reopen to retry.'}
 }
 await loadLog()
}
function exportSummary(entries){
 const counts=new Map()
 for(const e of entries){
  const key=JSON.stringify([e.day,e.kind,e.outcome])
  counts.set(key,(counts.get(key)||0)+1)
 }
 saveCsv([['Date (local)','Action','Outcome','Events'],
  ...Array.from(counts,([key,count])=>[...JSON.parse(key),count])],'multimin-summary.csv')
}
function exportHistory(entries){
 const rows=[['Event ID','Time UTC','Server','Address','Action','Outcome','Status','Duration seconds','Package','Previous','Requested','Installed','Verified','Webmin reported','Remaining','Reboot required','Detail','Simulated']]
 for(const e of entries){
  for(const p of e.packages.length?e.packages:[{}]){
   rows.push([e.id,new Date(e.time*1000).toISOString(),e.name,e.address,e.kind,e.outcome,e.status,e.duration,
    p.name,p.previous,p.target,p.installed,p.verified,e.reported?.join(', '),e.remaining,e.reboot,e.detail,!!e.simulated])
  }
 }
 saveCsv(rows,'multimin-activity.csv')
}
function saveCsv(rows,filename){
 function cell(v){
  const s=String(v??'')
  return '"'+(/^\s*[=+@-]/.test(s)?"'":'')+s.replaceAll('"','""')+'"'
 }
 const csv=rows.map(row=>row.map(cell).join(',')).join('\r\n')
 const a=document.createElement('a')
 a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}))
 a.download=filename
 a.click()
 setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
