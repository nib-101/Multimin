function switchPage(tab){
 const pages={fleet:'overview',healthNav:'healthPage',certNav:'certPage',historyBtn:'historyPage',settingsNav:'settingsPage'}
 for(const [key,id] of Object.entries(pages)){
  $('#'+id).hidden=key!==tab
  $('#'+key).classList.toggle('active',key===tab)
 }
 $('#historyPage').replaceChildren()
 $('#settingsPage').replaceChildren()
 if(dialog.open)dialog.close()
 window.scrollTo(0,0)
}
function daysLeft(c){
 return Math.ceil((Date.parse(c.expires)-Date.now())/86400000)
}
function awaitingTrust(h){
 const c=h.certificate
 return h.status==='TLS error'&&!h.pin&&c?.selfSigned&&c.validity==='valid'&&daysLeft(c)>0
}
function displayStatus(h){
 if(h.status==='Rebooting')return h.rebootStage||'Rebooting…'
 if(offline(h)&&!busy(h))return 'Unreachable'
 if(h.status!=='TLS error')return h.status
 const status=certStatus(h)
 if(status==='Expired')return 'Certificate expired'
 if(awaitingTrust(h))return 'Awaiting trust'
 return ['Not yet valid','Fingerprint changed'].includes(status)?status:h.status
}
function certWarning(h){
 if(offline(h)||!h.certificate||busy(h))return ''
 const s=certStatus(h)
 if(['Valid dates','Awaiting trust','Unavailable'].includes(s)||displayStatus(h)===s||displayStatus(h)==='Certificate expired')return ''
 return '<small class="warning">Certificate · '+s+'</small>'
}
function certStatus(h){
 const c=h.certificate
 if(h.status==='Renewing')return 'Renewing'
 if(h.expected)return 'Verify replacement'
 if(offline(h))return 'Unreachable'
 if(!c)return 'Awaiting check'
 if(c.error)return 'Unavailable'
 if(c.validity==='future')return 'Not yet valid'
 const days=daysLeft(c)
 if(days<=0)return 'Expired'
 if(h.pin&&h.pin!==c.pin)return 'Fingerprint changed'
 if(days<=Number($('#warningDays').value))return days+' days left'
 return awaitingTrust(h)?'Awaiting trust':'Valid dates'
}
function renderCertificates(){
 $('#certNav').hidden=false
 if(demo){
  $('#alerts').hidden=$('#rescan').hidden=true
  $('#alertNote').textContent='Simulation only · Inspect Atlas for renewal or Orion for expired certificate recovery. No servers are contacted.'
 }
 const count=hosts.filter(h=>certStatus(h)!=='Valid dates').length
 $('#certNav').textContent='Certificates'+(count?' · '+count:'')
 $('#certSummary').textContent=hosts.length+' monitored · '+count+' need attention'
 $('#certRows').innerHTML=hosts.map(h=>{
  const c=h.certificate||{},status=certStatus(h)
  return `<tr><td><strong>${escapeHTML(h.name)}</strong><small>${escapeHTML(h.address)}</small></td>
   <td>${offline(h)&&c.pin?'Last known · ':''}${c.pin?(c.selfSigned?'Self-signed':'Issuer-signed'):'—'}<small>${c.starts?'Issued '+c.starts.slice(0,10):''}</small></td>
   <td>${c.expires?.slice(0,10)||'—'}<small>${c.checked?'Checked '+time(c.checked):''}</small></td>
   <td><em class="${status==='Valid dates'?'ok':'attention'}">${status}</em></td>
   <td><button ${busy(h)?'disabled':''}>Inspect ›</button></td></tr>`
 }).join('')||'<tr><td colspan="5">Add a Webmin server in Overview to begin.</td></tr>'
 document.querySelectorAll('#certRows button').forEach((b,i)=>b.onclick=()=>openCertificate(hosts[i]))
}
async function readCert(h){
 if(demo)return {...h.certificate,subject:'Demo · '+h.name,names:[],fields:{countryName:'US'}}
 const r=await fetch('/certificate/'+h.id,{method:'POST',headers:{'X-Multimin':'1'}})
 if(!r.ok)throw Error('Unable to read the certificate for '+h.name+(r.status===400?' · '+await r.text():''))
 h.certificate=await r.json()
 renderCertificates()
 return h.certificate
}
function setupCertificates(){
 $('#certNav').onclick=()=>{switchPage('certNav');refresh()}
 $('#warningDays').value=localStorage.warnDays||'30'
 $('#warningDays').onchange=e=>{localStorage.warnDays=e.target.value;render()}
 $('#rescan').onclick=async e=>{
  const b=e.target
  b.disabled=true
  try{await Promise.allSettled(hosts.filter(h=>!busy(h)).map(readCert));await refresh()}
  finally{b.disabled=false}
 }
 setInterval(()=>{if(!demo&&!dialog.open)refresh()},60000)
}
async function openCertificate(h){
 if(offline(h)){review([h],true);return}
 show('<h2>Inspecting certificate…</h2>')
 const current=content.firstChild
 try{
  const c=await readCert(h)
  if(!current.isConnected||!dialog.open)return
  const expired=c.validity==='expired'
  const pinned=h.pin===c.pin
  const due=expired||daysLeft(c)<=Number($('#warningDays').value)
  const renew=c.selfSigned&&!c.unsupported&&c.validity!=='future'&&!h.expected
  content.innerHTML=`<h2>Server certificate</h2><strong>${escapeHTML(h.address)}</strong>
   <p>${escapeHTML(c.subject)}</p><em>${certStatus(h)}</em>
   <p>Valid from ${escapeHTML(c.starts)}<br>Expires ${escapeHTML(c.expires)}</p>
   ${pinned&&!expired&&!h.expected?'<strong>Trusted SHA-256</strong><p class="digest">'+escapeHTML(c.pin)+'</p>':''}
   ${h.renewalError?'<p class="warning">'+escapeHTML(h.renewalError)+'</p>':''}
   ${h.backup?'<p>Backup on server<br>'+escapeHTML(h.backup)+'</p>':''}
   ${h.expected?'<p>We couldn’t confirm which certificate is active. Check the server console before trusting the replacement or restoring the previous certificate.</p>':''}
   ${expired?'<p>Update checks are paused because this certificate expired. Renew it in Webmin or verify its fingerprint on the server to use recovery here.</p>':''}
   ${renew&&due?'<button class="primary" id="prepare">'+(expired?'Review recovery':'Review renewal')+'</button>':''}
   ${c.validity==='valid'&&(h.expected||(!pinned&&(c.selfSigned||h.status==='TLS error'||h.pin)))?`<p>Check the fingerprint on the server first. If you trust it, Multimin will require this exact certificate instead of checking its issuer and server name.</p><button class="${renew&&due?'':'primary'}" id="trust">Review certificate trust</button>`:''}
   ${renew&&!due?'<details><summary>Advanced options</summary><button id="prepare">Review early renewal</button></details>':''}
   <button id="reloadCert">Reload certificate</button>`
  if($('#trust'))$('#trust').onclick=()=>confirmTrust(h,c)
  if($('#prepare'))$('#prepare').onclick=()=>renewalForm(h,c)
  $('#reloadCert').onclick=()=>openCertificate(h)
 }catch(e){if(current.isConnected)content.textContent=e.message}
}
function renewalForm(h,c){
 const verify=c.validity==='expired'||h.pin!==c.pin
 const names=[...new Set([h.address.split(':')[0],...c.names])]
 content.innerHTML=`<h2>Renew self-signed certificate</h2>
 <strong>${escapeHTML(h.address)}</strong>
 <p>DNS names · ${escapeHTML(names.join(', '))}<br>RSA 4096 · 1825 days</p>
 ${demo?'<p class="warning">Simulation only. No keys are created and no services restart.</p>':''}
 <p>Webmin generates the key locally. Multimin backs up and replaces /etc/webmin/miniserv.pem, restarts Webmin, then verifies the replacement before updating trust. Existing sessions may disconnect.</p>
 <form id="renewForm">
 <label>Country code<input required name="country" pattern="[A-Z]{2}" maxlength="2"></label>
 ${verify&&demo?`<p>In a real recovery, verify the fingerprint independently via SSH or console. For this exercise, copy this simulated console output.</p>
 <code class="digest" id="samplePin">${escapeHTML(c.pin)}</code>
 <label>Paste the sample fingerprint<input required name="verified" autocomplete="off"></label>`:verify?`<p>Only continue if you trust the existing key. Use SSH or the server console to run</p>
 <code>sudo openssl x509 -in /etc/webmin/miniserv.pem -noout -fingerprint -sha256</code>
 <label>Paste the fingerprint after the equals sign to authorize this renewal only<input required name="verified" autocomplete="off"></label>`:''}
 <label>Type ${escapeHTML(h.address)} to confirm<input name="confirm" required autocomplete="off"></label>
 <button class="primary">${demo?'Simulate replacement':'Replace certificate and restart Webmin'}</button></form>`
 const f=$('#renewForm')
 f.elements.country.value=c.fields.countryName||''
 f.onsubmit=async e=>{
  e.preventDefault()
  const btn=f.querySelector('button')
  btn.disabled=true
  try{
   const r=await fetch((demo?'/demo/renew/':'/renew/')+h.id,{method:'POST',headers:{'Content-Type':'application/json','X-Multimin':'1'},body:JSON.stringify({pin:c.pin,inspection:c.inspection,...Object.fromEntries(new FormData(f))})})
   if(!r.ok)throw Error([400,409].includes(r.status)?await r.text():'Check Activity before retrying')
   dialog.close()
   await refresh()
   if(demo)show('<h2>Simulated renewal complete</h2><p>Webmin restart and fingerprint verification simulated for '+escapeHTML(h.name)+'. Inspect the new certificate or review Activity.</p>')
  }catch(err){alert(err.message);btn.disabled=false}
 }
}
function confirmTrust(h,c){
 const replacement=c&&h.pin&&c.pin!==h.pin
 content.innerHTML=`<h2>${c?(replacement?'Replace trusted certificate':'Trust a certificate'):'Restore standard TLS'}</h2>
 <strong>${escapeHTML(h.address)}</strong>
 ${replacement?'<p class="warning">The fingerprint changed. Stop unless you can verify the replacement independently.</p>':''}
 ${h.pin&&!h.expected?'<p>Currently trusted</p><p class="digest">'+escapeHTML(h.pin)+'</p>':''}
 <form id="trustForm">
 ${c?`${h.expected?'<p>Only the expected replacement or verified rollback is accepted. This clears the pending renewal.</p>':''}
 <p>Use the server console or a trusted SSH connection to check the active certificate. For the default Webmin file, run</p>
 <code>sudo openssl x509 -in /etc/webmin/miniserv.pem -noout -fingerprint -sha256</code>
 <p>Use the output from the server. Approval expires in five minutes.</p>
 <label>Paste the fingerprint after the equals sign<input name="verified" required autocomplete="off"></label>`:
 '<p>Future connections will require a trusted issuer and matching hostname.</p>'}
 <label>Type ${escapeHTML(h.address)} to confirm<input required name="confirm" autocomplete="off"></label>
 <button class="primary">${c?'Trust and check':'Restore and check'}</button></form>`
 const form=$('#trustForm')
 form.onsubmit=e=>{
  e.preventDefault()
  act(c?'trust':'unpin',[h],{...Object.fromEntries(new FormData(form)),pin:c?.pin||h.pin,inspection:c?.inspection,resolve:!!h.expected})
 }
}
