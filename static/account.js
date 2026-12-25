// Load before the other scripts so an expired session clears every dashboard view.
const originalFetch=window.fetch.bind(window)
let verifying=false, authGeneration=0
window.fetch=async(...args)=>{
 const generation=authGeneration
 let response=await originalFetch(...args)
 // Only retry after the server explicitly declined before doing any work.
 if(response.status===403 && response.headers.get('X-Multimin-Verify')==='1'){
  if(verifying)return new Response('Finish the open confirmation first.',{status:409})
  verifying=true
  try{
   if(!await confirmIdentity(response.headers.get('X-Multimin-Factor')!=='0'))return new Response('Cancelled. No changes were made.',{status:409})
   authGeneration++
   response=await originalFetch(...args)
  }finally{verifying=false}
 }
 if(response.status===401){
  if(!verifying && generation===authGeneration)location.replace('/?locked')
  else if((await originalFetch('/state')).status===401)location.replace('/?locked')
 }
 return response
}
async function accountRequest(op,body={}){
 const r=await fetch('/account/'+op,{method:'POST',headers:{'Content-Type':'application/json','X-Multimin':'1'},body:JSON.stringify(body)})
 if(r.status===429)throw Error('Too many attempts. Wait '+r.headers.get('Retry-After')+' seconds.')
 if(!r.ok){
  const error=Error([400,409].includes(r.status)?await r.text():'Could not complete the request.')
  error.status=r.status
  throw error
 }
 return r.status===204?null:r.json()
}
let lastTouch=0
async function touchSession(e){
 if(!e.isTrusted||demo||Date.now()-lastTouch<60000)return
 lastTouch=Date.now()
 try{await accountRequest('touch')}catch{}
}
for(const type of ['pointerdown','keydown','wheel'])document.addEventListener(type,touchSession,{passive:true})
window.addEventListener('pageshow',e=>{
 if(e.persisted)location.reload()
 else if(!document.hidden)touchSession(e)
})

async function accountPanel(){
 const panel=$('#accountPanel')
 if(!panel||demo)return
 try{
  const status=await accountRequest('status')
  if(!panel.isConnected)return
  panel.innerHTML=`<h2>Account security</h2>
   <p>Signed in as admin · ${status.sessions} active session${status.sessions===1?'':'s'} · ${duration(status.policy.idle)} idle limit · ${duration(status.policy.hours*60)} maximum.</p>
   <div class="prefTitle"><button id="logout">Sign out</button><button id="logoutAll">Sign out everywhere</button></div>
   <p>Two-factor authentication is <strong>${status.enabled?'on':'off'}</strong>.${status.enabled?' '+status.remaining+' recovery code'+(status.remaining===1?'':'s')+' left.':' Add a code from an authenticator app to your password.'}</p>
   ${status.enabled?'<details><summary>What are recovery codes?</summary><p>These are the eight backup codes you saved when you set up two-factor authentication. If you lose access to your authenticator, enter one with your password. Each works once. Normal sign-ins don’t use them.</p><p>Keep at least two codes safe. You may need one to sign in and another to turn off two-factor authentication before setting it up again.</p></details>':''}
   <button id="factor">${status.enabled?'Disable two-factor authentication':'Set up two-factor authentication'}</button>`
  for(const [selector,op] of [['#logout','logout'],['#logoutAll','logout-all']]){
   $(selector).onclick=async()=>{
    try{await accountRequest(op);location.replace('/')}catch(e){alert(e.message)}
   }
  }
  $('#factor').onclick=()=>factorDialog(status.enabled)
  sessionControls(panel,status)
 }catch{panel.textContent='Unable to load account settings.'}
}
function factorDialog(enabled,onEnabled){
 const heading=enabled?'Disable two-factor authentication':'Set up two-factor authentication'
 show(`<h2>${heading}</h2><p>Confirm your password. Changing two-factor settings will sign out other sessions.</p>
 <form id="factorForm" method="post">
 <label>Username<input name="username" autocomplete="username" value="admin" readonly></label>
   <label>Admin password<input type="password" name="password" required autocomplete="current-password"></label>
 ${enabled?'<div class="codeField"></div>':''}
 <button class="primary">${enabled?'Disable two-factor authentication':'Continue'}</button>
 <p role="alert"></p></form>`)
 function bind(op,next){
  const f=$('#factorForm')
  f.onsubmit=async e=>{
   e.preventDefault()
   const b=f.querySelector('.primary')
   b.disabled=true
   try{
    const result=await accountRequest(op,Object.fromEntries(new FormData(f)))
    if(f.isConnected)next(result)
   }catch(err){
    if(!f.isConnected||!dialog.open)return
    if(op==='enable'&&err.status===409){
     content.innerHTML=`<h2>QR code expired</h2>
      <p>The five-minute setup window ended. Two-factor authentication wasn’t enabled.</p>
      <p>Confirm your password again to get a new QR code. If you scanned the expired code, remove that entry from your authenticator before scanning the new one.</p>
      <button class="primary" id="retryFactor">Try again</button>`
     $('#retryFactor').onclick=()=>factorDialog(false,onEnabled)
     $('#retryFactor').focus()
     return
    }
    f.querySelector('p').textContent=err.message
    if(op==='enable'){f.elements.code.value='';f.elements.code.focus()}
   }
   finally{b.disabled=false}
  }
 }
 setupCodeField($('#factorForm'))
 bind(enabled?'disable':'enroll',data=>{
  if(enabled){dialog.close();accountPanel();return}
  content.innerHTML=`<h2>Connect an authenticator</h2>
   <p>Scan this QR code in your authenticator app within five minutes. Keep the setup key private.</p>
   <canvas id="otpQR" aria-label="Authenticator setup QR code"></canvas>
   <details><summary>Enter the key manually</summary><code>${data.secret}</code></details>
   <form id="factorForm" method="post"><label>Six-digit code<input name="code" required inputmode="numeric" pattern="[0-9]{6}" autocomplete="one-time-code"></label>
   <button class="primary">Verify and enable</button><p role="alert"></p></form>`
  const canvas=$('#otpQR'),ctx=canvas.getContext('2d')
  canvas.width=canvas.height=(data.qr.length+8)*6
  ctx.fillStyle='white'
  ctx.fillRect(0,0,canvas.width,canvas.height)
  ctx.fillStyle='black'
  data.qr.forEach((row,y)=>[...row].forEach((bit,x)=>{if(bit==='1')ctx.fillRect((x+4)*6,(y+4)*6,6,6)}))
  bind('enable',result=>{
   onEnabled?.()
   content.innerHTML=`<h2>Save your recovery codes</h2>
   <p>Two-factor authentication is on. Save these codes in your password manager now. Each works once with your password and is only shown here.</p>
   <pre class="recoveryCodes">${result.codes.join('\n')}</pre><button class="primary" id="codesSaved">I saved my codes</button>`
   $('#codesSaved').onclick=()=>dialog.close()
   accountPanel()
  })
 })
}

function confirmIdentity(withFactor){
 return new Promise(resolve=>{
  const box=document.createElement('dialog')
  box.innerHTML=`<h2>Confirm your identity</h2>
   <p>Verify your sign-in to continue. Your selection stays open.</p>
   <form method="post"><label>Username<input name="username" autocomplete="username" value="admin" readonly></label>
   <label>Admin password<input type="password" name="password" autocomplete="current-password" required autofocus></label>
   ${withFactor?'<div class="codeField"></div>':''}
   <p role="alert"></p><button class="primary">Confirm and continue</button>
   <button type="button" class="cancelVerify">Cancel</button></form>`
  document.body.append(box)
  const form=box.querySelector('form')
  box.onclose=()=>{box.remove();resolve(box.returnValue==='confirmed')}
  setupCodeField(form)
  form.querySelector('.cancelVerify').onclick=()=>box.close()
  form.onsubmit=async e=>{
   e.preventDefault()
   const button=form.querySelector('.primary')
   button.disabled=true
   try{
    await accountRequest('verify',Object.fromEntries(new FormData(form)))
    if(box.open)box.close('confirmed')
   }catch(err){form.querySelector('p').textContent=err.message}
   finally{button.disabled=false;form.reset()}
  }
  box.showModal()
 })
}

function duration(minutes){
 if(minutes<60)return minutes+' minutes'
 if(minutes===60)return '1 hour'
 return minutes===10080?'7 days':minutes/60+' hours'
}
function sessionControls(panel,status){
 const {idle,hours,days}=status.policy
 const allowed=status.enabled&&status.secure
 const options=(values,selected,label)=>values.map(v=>
  `<option value="${v}" ${v===selected?'selected':''}>${label(v)}</option>`).join('')
 panel.insertAdjacentHTML('beforeend',`<div class="sessionControls">
  <h2>Session security</h2>
  <form id="sessionPolicy">
   <div class="sessionGrid">
    <label>Lock after inactivity<select name="idle">${options([15,30,60,240,480],idle,duration)}</select></label>
    <label>Maximum time signed in<select name="hours">${options([8,12,24,168],hours,v=>duration(v*60))}</select></label>
    <label>Remember devices<select name="days" ${allowed?'':'disabled'}>${options([0,1,7,30],allowed?days:0,v=>v===0?'Off':v===1?'1 day':v+' days')}</select></label>
   </div>
   <p>${allowed?'Choose “Remember this device” when you sign in. Changing this period forgets all remembered devices.':'Remembering devices requires HTTPS and two-factor authentication.'} For sensitive actions, we’ll ask you to verify again after 10 minutes or whenever a remembered device signs you back in.</p>
   <button class="primary">Save session settings</button> <span role="status"></span>
  </form>
  <h3>Remembered devices · ${status.devices.length}</h3>
  ${status.devices.map(d=>`<div class="deviceRow"><div><strong>${escapeHTML(d.label)}${d.current?' · This device':''}</strong>
   <small>Remembered ${time(d.created)} · Last sign-in ${time(d.last)} · Expires ${time(d.expires)}</small></div>
   <button type="button">Revoke</button></div>`).join('')||'<small>No browsers are remembered.</small>'}
 </div>`)
 const f=$('#sessionPolicy')
 f.onsubmit=async e=>{
  e.preventDefault()
  const policy=Object.fromEntries(['idle','hours','days'].map(k=>[k,Number(f.elements[k].value)]))
  if(policy.days!==days&&status.devices.length&&!confirm('Revoke all remembered devices and save the new duration?'))return
  f.querySelector('button').disabled=true
  try{
   await accountRequest('policy',policy)
   await accountPanel()
   const note=$('#sessionPolicy [role=status]')
   if(note)note.textContent='Settings saved.'
  }catch(err){f.querySelector('[role=status]').textContent=err.message}
  finally{f.querySelector('button').disabled=false}
 }
 panel.querySelectorAll('.deviceRow button').forEach((button,i)=>{
  const device=status.devices[i]
  button.onclick=async()=>{
   if(!confirm(device.current?'Revoke this device and sign out?':'Revoke this device and end its sessions?'))return
   try{
    await accountRequest('revoke',{id:device.id})
    if(device.current)location.replace('/')
    else await accountPanel()
   }catch(err){alert(err.message)}
  }
 })
}
