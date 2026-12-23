async function privacyPanel(feedback=''){
 const panel=$('#privacyPanel')
 if(!panel)return
 try{
  const response=await fetch('/privacy')
  if(!response.ok)throw Error()
  const data=await response.json()
  if(!panel.isConnected)return
  panel.innerHTML=`<h2>Activity history</h2>
   <p>Multimin records checks, updates and other actions here. <strong>${data.total.toLocaleString()} of 5,000 records stored.</strong></p>
   <label>Keep history for<select id="keepDays"><option value="0">Last 5,000 records (default)</option></select></label>
   <p id="historyHint"></p>
   <button id="reviewDays">Review change</button>
   <details><summary>Clear history…</summary>
    <p>Remove finished actions from Activity once. This won’t change your servers or your automatic cleanup setting.</p>
    <div class="prefFields">
    <label>Which servers?<select id="cleanupScope"><option value="all">All servers, including old records</option></select></label>
    <label>Which records?<select id="cleanupAge"><option value="0">All finished actions</option></select></label></div>
    <p>Choosing one server leaves group summaries and older records we can’t match to it. Backups, downloads and sent alerts stay unchanged.</p>
    <button class="danger" id="reviewDelete">Review deletion</button>
   </details>
   <div role="status" id="privacyResult"></div>`
  for(const days of [7,30,90,180,365]){
   $('#keepDays').add(new Option(days+' days',days))
   $('#cleanupAge').add(new Option('Older than '+days+' days',days))
  }
  $('#keepDays').value=data.days
  $('#keepDays').onchange=()=>{const days=Number($('#keepDays').value)
   $('#reviewDays').hidden=days===data.days
   $('#historyHint').textContent=days?'Finished actions older than '+days+' days are removed. The 5,000-record limit still applies.':'Once you reach 5,000 records, the oldest are deleted to make room for new ones. Actions in progress are always kept.'}
  $('#keepDays').onchange()
  for(const [key,name] of Object.entries(data.servers)){
   $('#cleanupScope').add(new Option(Object.values(data.servers).filter(n=>n===name).length>1?name+' · '+key.slice(-6):name,key))
  }
  $('#reviewDays').onclick=()=>reviewCleanup(true)
  $('#reviewDelete').onclick=()=>reviewCleanup(false)
  $('#privacyResult').textContent=feedback
 }catch{panel.textContent='Could not load Activity preferences.'}
}

async function reviewCleanup(automatic){
 const scope=automatic?'all':$('#cleanupScope').value
 const days=Number($(automatic?'#keepDays':'#cleanupAge').value)
 const title=automatic?'Change how long history is kept?':'Delete Activity records'
 const description=automatic?(days?'Automatically delete finished events older than '+days+' days across the fleet.':'Keep the last 5,000 records regardless of age.'):
  $('#cleanupScope').selectedOptions[0].textContent+' · '+$('#cleanupAge').selectedOptions[0].textContent
 const status=$('#privacyResult')
 try{
  const plan=await fleetRequest('/privacy/review',{scope,days,automatic})
  if(!status.isConnected)return
  if(!automatic&&!plan.count){status.textContent='No finished events match this selection.';return}
  show(`<h2>${title}</h2><p>${escapeHTML(description)}</p>
   <strong>${plan.count} event${plan.count===1?"":"s"} will be deleted now.</strong>
   <p>Deletion is permanent. Actions still in progress will stay in Activity. Confirm within two minutes.</p>
   <form id="confirmCleanup"><label>Type ${plan.phrase} to confirm<input required autocomplete="off" name="phrase"></label>
   <button class="danger" disabled>${automatic?'Save change':'Delete events'}</button></form>`)
  const f=$('#confirmCleanup'), button=f.querySelector('button')
  f.oninput=()=>{button.disabled=f.elements.phrase.value!==plan.phrase}
  f.onsubmit=async e=>{
   e.preventDefault()
   button.disabled=true
   try{
    const result=await fleetRequest('/privacy/confirm',{nonce:plan.nonce,confirm:f.elements.phrase.value})
    if(f.isConnected)dialog.close()
    await privacyPanel((automatic?'History setting saved. ':'')+result.deleted+(result.deleted===1?' event deleted.':' events deleted.'))
   }catch(err){if(f.isConnected)dialog.close();status.textContent=err.message}
  }
 }catch(err){status.textContent=err.message}
}

function reviewRemoval(h){
 show(`<h2>Remove ${escapeHTML(h.name)}?</h2>
  <p>Multimin will disconnect this server and forget its login, monitored services and custom alerts. Nothing changes on the remote server.</p>
  <label class="bulk"><input type="checkbox" id="eraseLinked">Also erase linked Activity history</label>
  <div id="eraseWarning" hidden><p>Finished records linked to this server will be permanently deleted. Fleet summaries, older unlinked records, backups and exports remain.</p>
  <label>Type ${escapeHTML(h.address)} to confirm<input id="eraseAddress" autocomplete="off"></label></div>
  <p id="keepWarning">Activity history will remain until it expires or you delete it.</p>
  <button class="danger" id="confirmRemoval">Remove server</button>`)
 const erase=$('#eraseLinked'), address=$('#eraseAddress'), remove=$('#confirmRemoval')
 erase.onchange=address.oninput=()=>{
  $('#eraseWarning').hidden=!erase.checked
  $('#keepWarning').hidden=erase.checked
  remove.disabled=erase.checked&&address.value!==h.address
  remove.textContent=erase.checked?'Remove and erase history':'Remove server'
 }
 remove.onclick=()=>act('remove',[h],{erase:erase.checked,confirm:address.value})
}
