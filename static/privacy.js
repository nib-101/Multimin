async function privacyPanel(feedback=''){
 const panel=$('#privacyPanel')
 if(!panel)return
 try{
  const response=await fetch('/privacy')
  if(!response.ok)throw Error()
  const data=await response.json()
  if(!panel.isConnected)return
  panel.innerHTML=`<h2>Activity privacy</h2>
   <p>${data.total} event${data.total===1?"":"s"} stored · Up to 5,000 events. Running jobs are protected. Changes here have their own review step.</p>
   <div class="prefFields">
    <div><label>Automatic retention<select id="keepDays"><option value="0">Event limit only</option></select></label>
    <button id="reviewDays">Review retention</button></div>
    <div><label>One-time cleanup<select id="cleanupScope"><option value="all">Entire fleet, including older records</option></select></label>
    <label>Delete events<select id="cleanupAge"><option value="0">All finished events</option></select></label>
    <button class="danger" id="reviewDelete">Review deletion</button></div>
   </div>
   <p>Server cleanup uses a unique server ID. Older entries without an ID and fleet summaries are only included in fleet-wide cleanup. Backups, downloaded files and delivered messages are unaffected.</p>
   <div role="status" id="privacyResult"></div>`
  for(const days of [7,30,90,180,365]){
   $('#keepDays').add(new Option(days+' days',days))
   $('#cleanupAge').add(new Option('Older than '+days+' days',days))
  }
  $('#keepDays').value=data.days
  $('#keepDays').onchange=()=>{$('#reviewDays').disabled=Number($('#keepDays').value)===data.days}
  $('#keepDays').onchange()
  for(const [key,name] of Object.entries(data.servers)){
   $('#cleanupScope').add(new Option(name+' · '+key.slice(-6),key))
  }
  $('#reviewDays').onclick=()=>reviewCleanup(true)
  $('#reviewDelete').onclick=()=>reviewCleanup(false)
  $('#privacyResult').textContent=feedback
 }catch{panel.textContent='Could not load Activity preferences.'}
}

async function reviewCleanup(automatic){
 const scope=automatic?'all':$('#cleanupScope').value
 const days=Number($(automatic?'#keepDays':'#cleanupAge').value)
 const title=automatic?'Change automatic retention':'Delete Activity records'
 const description=automatic?(days?'Automatically delete finished events older than '+days+' days across the fleet.':'Stop age-based cleanup. The event limit still applies.'):
  $('#cleanupScope').selectedOptions[0].textContent+' · '+$('#cleanupAge').selectedOptions[0].textContent
 const status=$('#privacyResult')
 try{
  const plan=await fleetRequest('/privacy/review',{scope,days,automatic})
  if(!status.isConnected)return
  if(!automatic&&!plan.count){status.textContent='No finished events match this selection.';return}
  show(`<h2>${title}</h2><p>${escapeHTML(description)}</p>
   <strong>${plan.count} event${plan.count===1?"":"s"} will be deleted now.</strong>
   <p>Deletion is permanent. Running jobs are protected. Confirmation expires in two minutes.</p>
   <form id="confirmCleanup"><label>Type ${plan.phrase} to confirm<input required autocomplete="off" name="phrase"></label>
   <button class="danger" disabled>${automatic?'Apply retention':'Delete events'}</button></form>`)
  const f=$('#confirmCleanup'), button=f.querySelector('button')
  f.oninput=()=>{button.disabled=f.elements.phrase.value!==plan.phrase}
  f.onsubmit=async e=>{
   e.preventDefault()
   button.disabled=true
   try{
    const result=await fleetRequest('/privacy/confirm',{nonce:plan.nonce,confirm:f.elements.phrase.value})
    if(f.isConnected)dialog.close()
    await privacyPanel((automatic?'Retention updated. ':'')+result.deleted+(result.deleted===1?' event deleted.':' events deleted.'))
   }catch(err){if(f.isConnected)dialog.close();status.textContent=err.message}
  }
 }catch(err){status.textContent=err.message}
}

function reviewRemoval(h){
 show(`<h2>Remove ${escapeHTML(h.name)}?</h2>
  <p>Multimin will disconnect this server and remove its saved credentials, monitoring selections and notification overrides. Nothing changes on the remote server.</p>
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
