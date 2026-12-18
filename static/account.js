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
   if(!await confirmIdentity())return new Response('Cancelled. No changes were made.',{status:409})
   authGeneration++
   response=await originalFetch(...args)
  }finally{verifying=false}
 }
 if(response.status===401){
  if(!verifying && generation===authGeneration)location.replace('/')
  else if((await originalFetch('/state')).status===401)location.replace('/')
 }
 return response
}
async function accountRequest(op,body={}){
 const r=await fetch('/account/'+op,{method:'POST',headers:{'Content-Type':'application/json','X-Multimin':'1'},body:JSON.stringify(body)})
 if(r.status===429)throw Error('Too many attempts. Wait '+r.headers.get('Retry-After')+' seconds.')
 if(!r.ok)throw Error([400,409].includes(r.status)?await r.text():'Could not complete the request.')
 return r.status===204?null:r.json()
}
let lastTouch=Date.now()
async function touchSession(e){
 if(!e.isTrusted||demo||Date.now()-lastTouch<60000)return
 lastTouch=Date.now()
 try{await accountRequest('touch')}catch{}
}
for(const type of ['pointerdown','keydown','wheel'])document.addEventListener(type,touchSession,{passive:true})
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()})

async function accountPanel(){
 const panel=$('#accountPanel')
 if(!panel||demo)return
 try{
  const status=await accountRequest('status')
  if(!panel.isConnected)return
  panel.innerHTML=`<h2>Account security</h2>
   <p>Signed in as admin · ${status.sessions} active session${status.sessions===1?'':'s'} · Sign-in expires after 30 minutes of inactivity or 12 hours.</p>
   <div class="prefTitle"><button id="logout">Sign out</button><button id="logoutAll">Sign out everywhere</button></div>
   <p>Two-factor authentication is <strong>${status.enabled?'on':'off'}</strong>.${status.enabled?' '+status.remaining+' recovery codes left.':' Add a code from an authenticator app to your password.'}</p>
   <button id="factor">${status.enabled?'Disable two-factor authentication':'Set up two-factor authentication'}</button>`
  for(const [selector,op] of [['#logout','logout'],['#logoutAll','logout-all']]){
   $(selector).onclick=async()=>{
    try{await accountRequest(op);location.replace('/')}catch(e){alert(e.message)}
   }
  }
  $('#factor').onclick=()=>factorDialog(status.enabled)
 }catch{panel.textContent='Unable to load account settings.'}
}
function factorDialog(enabled){
 const heading=enabled?'Disable two-factor authentication':'Set up two-factor authentication'
 show(`<h2>${heading}</h2><p>Confirm your password. Changing two-factor settings will sign out other sessions.</p>
 <form id="factorForm" method="post">
 <label>Admin password<input type="password" name="password" required autocomplete="current-password"></label>
 ${enabled?'<label>Authenticator or recovery code<input required name="code" autocomplete="one-time-code"></label>':''}
 <button class="primary">${enabled?'Disable two-factor authentication':'Continue'}</button>
 <p role="alert"></p></form>`)
 function bind(op,next){
  const f=$('#factorForm')
  f.onsubmit=async e=>{
   e.preventDefault()
   const b=f.querySelector('button')
   b.disabled=true
   try{
    const result=await accountRequest(op,Object.fromEntries(new FormData(f)))
    if(f.isConnected)next(result)
   }catch(err){f.querySelector('p').textContent=err.message}
   finally{b.disabled=false}
  }
 }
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
   content.innerHTML=`<h2>Save your recovery codes</h2>
   <p>Two-factor authentication is on. Save these codes in your password manager now. Each works once with your password and is only shown here.</p>
   <pre class="recoveryCodes">${result.codes.join('\n')}</pre><button class="primary" id="codesSaved">I saved my codes</button>`
   $('#codesSaved').onclick=()=>dialog.close()
   accountPanel()
  })
 })
}

function confirmIdentity(){
 return new Promise(resolve=>{
  const box=document.createElement('dialog')
  box.innerHTML=`<div class="panel"><h2>Confirm your identity</h2>
   <p>Sign in again to continue this action. Your selection stays open.</p>
   <form method="post"><label>Admin password<input type="password" name="password" autocomplete="current-password" required autofocus></label>
   <label>Authenticator or recovery code<input name="code" autocomplete="one-time-code" placeholder="Only if two-factor is enabled"></label>
   <p role="alert"></p><button class="primary">Confirm and continue</button>
   <button type="button">Cancel</button></form></div>`
  document.body.append(box)
  const form=box.querySelector('form')
  box.onclose=()=>{box.remove();resolve(box.returnValue==='confirmed')}
  form.querySelector('[type=button]').onclick=()=>box.close()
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
