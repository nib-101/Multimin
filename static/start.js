// Only the tab that completed the one-time password form starts this tour.
async function beginTour(){
 if(sessionStorage.getItem('welcome')!=='yes')return
 sessionStorage.removeItem('welcome')
 const status=await accountRequest('status')
 if(dialog.open||hosts.length)return
 if(status.enabled)return tourAlerts()
 tourSecurity()
}
function tourSecurity(){
 show(`<div class="eyebrow">WELCOME · 2 OF 5</div><h2>Protect your sign-in</h2>
 <p>Your admin account is ready. Add a six-digit code from an authenticator app for extra protection. Keep the recovery codes somewhere safe.</p>
 <button class="primary" id="tourFactor">Set up two-factor authentication</button>
 <button id="tourSkip">Maybe later</button>`)
 $('#tourSkip').onclick=tourAlerts
 $('#tourFactor').onclick=()=>{
  let complete=false
  factorDialog(false,()=>{complete=true})
  dialog.addEventListener('close',()=>{
   if(complete)tourAlerts()
   else tourSecurity()
  },{once:true})
 }
}
function tourAlerts(){
 show(`<div class="eyebrow">WELCOME · 3 OF 5</div><h2>Check your servers for updates?</h2>
 <p>Multimin can check the Webmin servers you add for software updates and alert you through Pushover. You choose when to install them.</p>
 <p>Choose “Maybe later” to check manually. You can also turn on separate alerts for new versions of Multimin.</p>
 <button class="primary" id="tourConfigure">Set up server checks</button>
 <button id="tourSkip">Maybe later</button>`)
 $('#tourSkip').onclick=tourTheme
 $('#tourConfigure').onclick=async()=>{
  await $('#settingsNav').onclick()
  if(!$('#saveAlerts'))return
  const page=$('#settingsPage')
  page.classList.add('tourSetup')
  page.querySelector('h1').textContent='Server checks and alerts'
  $('#saveAlerts').textContent='Save and continue'
  $('#saveAlerts').insertAdjacentHTML('beforebegin','<button id="skipAlerts">Skip</button>')
  $('#skipAlerts').onclick=finishAlerts
 }
}
function finishAlerts(){
 $('#fleet').click()
 tourTheme()
}
function tourTheme(){
 show(`<div class="eyebrow">WELCOME · 4 OF 5</div><h2>Make it yours</h2>
 <p>Preview a theme for this browser. You can change it in the top bar anytime.</p>
 <div class="tourThemes">${[...$('#palette').options].map(o=>`<button data-palette="${o.index}">${o.value}</button>`).join('')}</div>
 <div class="tourActions"><button id="tourMode"></button><button class="primary" id="tourNext">Continue</button></div>`)
 const preview=()=>{
  $('#tourMode').textContent=$('#mode').title
  for(const b of content.querySelectorAll('[data-palette]')){
   b.setAttribute('aria-pressed',String(Number(b.dataset.palette)===$('#palette').selectedIndex))
   b.onclick=()=>{localStorage.palette=b.dataset.palette;theme();preview()}
  }
 }
 $('#tourMode').onclick=()=>{$('#mode').click();preview()}
 preview()
 $('#tourNext').onclick=tourServer
}

function tourServer(){
 show(`<div class="eyebrow">WELCOME · 5 OF 5</div><h2>Connect your first server</h2>
  <p>Have your Webmin address and login ready. Multimin will check this server for software updates without installing anything.</p>
  <div class="tourActions"><button class="primary" id="tourAdd">Add server</button><button id="tourDone">Explore first</button></div>`)
 $('#tourDone').onclick=()=>dialog.close()
 $('#tourAdd').onclick=()=>{
  addServer(saved=>{
   if(!dialog.open){
    if(saved)finishTour(true)
    else tourServer()
   }
  })
 }
}

function finishTour(added=false){
 show(`<div class="eyebrow">SETUP COMPLETE</div><h2>You’re all set!</h2>
  <p>${added?'Your server is saved. Open <strong>Details</strong> on Overview to see its status.':'Choose <strong>Add server</strong> on Overview whenever you’re ready to connect your first Webmin server.'}</p>
  <p>You can set up or change two-factor authentication, server update checks and alerts anytime in <strong>Settings</strong>.</p>
  <button class="primary" id="tourFinish">Go to dashboard</button>`)
 $('#tourFinish').onclick=()=>dialog.close()
 $('#tourFinish').focus()
}

async function releaseInfo(manual=false){
 const panel=$('#releaseInfo'),notice=$('#releaseNotice')
 if(panel&&manual){panel.textContent='Checking GitHub…'}
 try{
  const r=await fetch('/releases',manual?{method:'POST',headers:{'X-Multimin':'1'}}:{})
  if(!r.ok)throw Error(r.status===429?'Please wait a minute between checks.':'Unable to read update status.')
  const data=await r.json()
  const tag=data.tag, label=data.build==='private'?'private build':data.build==='source'?'source build':'Docker image'
  const news=data.available?'Multimin '+tag+' is available':tag?'No newer release found.':data.failed?'Check failed.':'No checks yet.'
  notice.hidden=!data.available
  notice.textContent=news+' · View update'
  notice.onclick=async()=>{
   if(!$('#about'))await $('#settingsNav').onclick()
   $('#about')?.scrollIntoView()
  }
  if(!panel?.isConnected)return
  panel.innerHTML=`<strong>v${escapeHTML(data.version)} · ${label}</strong>
    <p>${escapeHTML(news)} ${tag?'Latest on GitHub · '+escapeHTML(tag):''}</p>
    ${data.failed?'<p class="warning">GitHub check failed. Any displayed results are from an earlier check.</p>':''}
    ${data.checked?'<small>Last successful check · '+time(data.checked)+'</small>':''}
    <p><button id="checkRelease">Check for Multimin updates</button>
    <a target="_blank" rel="noreferrer" href="https://github.com/nib-101/Multimin/releases${tag?'/tag/'+encodeURIComponent(tag):''}">Release notes ↗</a></p>
`
  $('#checkRelease').onclick=()=>releaseInfo(true)
  if(data.available){
   const help=document.createElement('details')
   help.innerHTML='<summary>How to update</summary><p>Read the release notes, pause scheduled checks, wait for jobs to finish and verify your backup first.</p>'
   if(data.build==='image'){
    help.insertAdjacentHTML('beforeend',`<p>In your Multimin folder, change the Multimin image in compose.yaml to <code>nib101/multimin:${escapeHTML(tag.slice(1))}</code>. Keep your volumes and settings. Then run</p><pre>docker compose pull multimin &amp;&amp; docker compose up -d multimin</pre><p>Check the dashboard and resume your schedule.</p>`)
   }else{
    help.insertAdjacentHTML('beforeend','<p>This installation uses a local build. Use your existing deployment process to build the reviewed release and recreate Multimin. Pulling a public image won’t update this build.</p>')
   }
   panel.append(help)
  }
 }catch(err){
  if(panel?.isConnected){
   panel.textContent=err.message
   const retry=document.createElement('button')
   retry.textContent='Show saved result'
   retry.onclick=()=>releaseInfo()
   panel.append(' ',retry)
  }
 }
}
let initialized=false
function startup(){
 if(initialized||demo)return
 initialized=true
 beginTour().catch(()=>{$('#notice').textContent='Finish setup anytime in Settings.'})
 releaseInfo()
 setInterval(()=>{if(!document.hidden&&!$('#releaseInfo'))releaseInfo()},300000)
}
