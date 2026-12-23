$('#settingsNav').onclick=async()=>{
 switchPage('settingsNav')
 $('#settingsPage').classList.remove('tourSetup')
 const root=$('#settingsPage')
 root.innerHTML='<p>Loading settings…</p>'
 try{
  const response=await fetch('/notifications')
  if(!response.ok)throw Error()
  const data=await response.json()
  if(!root.hidden)settingsView(data)
 }catch{root.innerHTML='<p>Unable to load settings. Reopen Settings to retry.</p>'}
}

function settingsView(data,feedback=''){
 const cfg=data.settings, prefs=data.preferences, overrides=data.overrides
 const root=$('#settingsPage')
 for(const key of Object.keys(overrides))if(!hosts.some(h=>h.id===key))delete overrides[key]
 const control=(key,title,type='text',attrs='')=>{
  const managed=data.managed.includes(key)
  const tag=managed?' · Compose':data.stored[key]?' · Saved':''
  return `<label class="${type==='checkbox'?'checkSetting':''}">${title}${tag}
   <input id="cfg-${key}" type="${type}" ${attrs} ${managed?'disabled':''}></label>`
 }
 root.innerHTML=`
 <section><div class="eyebrow">FLEET PREFERENCES</div><h1>Settings</h1>
 <p>${demo?'Demo · Settings are read-only':cfg.enabled?'Pushover enabled':'Pushover off'} · ${cfg.schedule==='manual'?'Manual scans':data.next?'Next scan '+time(data.next):'Scheduled scans'}</p></section>
 ${demo?"":"<div class='panel prefPanel' id='accountPanel'></div>"}
 ${demo?'':'<div class="panel prefPanel" id="privacyPanel">Loading Activity preferences…</div>'}
 <div class="settingsGrid">
 <div class="panel prefPanel">
 <div class="prefTitle"><img width="38" height="38" src="/static/multimin.png" alt=""><h2>Pushover</h2></div>
 ${data.deliveryPaused?'<p role="alert" class="warning">'+escapeHTML(data.deliveryPaused)+'</p>':''}
 <p>Get phone alerts with a Pushover account. <a href="/static/multimin.png" download="Multimin.png">Download app icon</a></p>
 <p>Pushover can see server, service and container names, update counts and your dashboard link. Choose minimal alerts to hide these details. Pushover still receives your keys, device and sound settings.</p>
 ${control('enabled','Enable Pushover','checkbox')}
 ${control('minimal','Send minimal alerts without a link','checkbox')}
 <div class="prefFields">
 ${control('token','Application API token','password','autocomplete="new-password"')}
 ${control('user','User key','password','autocomplete="new-password"')}
 </div>
 <details><summary>Device, sound and dashboard link</summary>
 <div class="prefFields">
 ${control('device','Device (optional)','text','placeholder="All devices"')}
 ${control('sound','Sound (optional)','text','placeholder="Device default" list="sounds"')}
 <datalist id="sounds">${['pushover','bike','bugle','cashregister','classical','cosmic','falling','gamelan','incoming','intermission','magic','mechanical','pianobar','siren','spacealarm','tugboat','alien','climb','persistent','echo','updown','vibrate','none'].map(s=>'<option>'+s+'</option>').join('')}</datalist>
 </div>
 ${control('url','Dashboard link (optional)','url','placeholder="https://multimin.example.com"')}
 </details>
 <p>Leave keys blank to keep the saved ones. Save changes before testing. Tests send a real alert even during quiet hours or when alerts are off.</p>
 <button id="testPush">Send test notification</button>
 <label class="checkSetting" id="clearRow">Forget saved keys on save<input id="clearKeys" type="checkbox"></label>
 </div>
 <div class="panel prefPanel">
 <h2>Server update checks</h2>
 <p>Choose how often to check your Webmin servers for software updates. Installation always requires your approval.</p>
 <div class="prefFields">
 <label>Scan frequency<select id="cfg-schedule">
 <option value="manual">Manual only</option><option value="1">Hourly</option>
 <option value="6">Every 6 hours</option><option value="12">Every 12 hours</option><option value="daily">Daily</option></select></label>
 ${control('daily','Daily scan time','time')}
 </div>
 ${control('zone','Time zone','text','list="zones"')}
 <datalist id="zones"></datalist>
 <button id="localZone">Use browser time zone</button>
 <p id="lastScan"></p>
 ${control('quiet','Hold alerts until quiet hours end','checkbox')}
 <div class="prefFields">${control('start','From','time')}${control('end','Until','time')}</div>
 <small>Times use the selected zone. The next scan above uses your browser clock.</small>
 </div></div>
 <div class="panel prefPanel rulesPanel">
 <h2>Notification rules</h2>
 <p>Choose what to hear about for all servers or customize one server. Outage alerts are off by default. You’ll get a recovery alert only if Pushover accepted the outage alert.</p>
 <div class="prefFields">
 ${control('threshold','Failed checks in a row before alerting','number','min="1" max="10"')}
 ${control('days','Certificate warning (days)','number','min="1" max="365"')}
 </div>
 <label>Apply rules to<select id="ruleScope"><option value="">All servers (defaults)</option></select></label>
 <div id="rules"></div>
 </div>
 ${demo?'':`<div class="panel prefPanel" id="about"><h2>About Multimin</h2>
 <div id="releaseInfo" aria-live="polite">Loading version…</div>
 <p>Check GitHub for new versions of Multimin, including betas. This check runs separately from server update checks. No server names or logins are sent. Updates are never installed automatically.</p>
 ${control('checkDaily','Check for Multimin updates daily','checkbox')}
 ${control('releasePush','Send a Pushover alert for new Multimin versions','checkbox')}
 <small>Requires Pushover above. Applies to manual and daily checks.</small></div>`}
 <div class="panel saveBar"><span role="status" id="settingsNote"></span>
 <button class="primary" id="saveAlerts">Save checks and alerts</button></div>`
 accountPanel()
 privacyPanel()
 if(!demo)releaseInfo()
 const el=k=>$('#cfg-'+k)
 for(const [k,v] of Object.entries(cfg)){
  if(demo&&['checkDaily','releasePush'].includes(k))continue
  if(typeof v==='boolean')el(k).checked=v
  else el(k).value=v
 }
 if(!cfg.url&&!data.managed.includes('url'))el('url').placeholder=location.origin
 for(const k of ['user','token'])if(data.stored[k])el(k).placeholder='••••••••••••'
 $('#clearRow').hidden=!['token','user'].some(k=>data.stored[k]&&!data.managed.includes(k))
 const zones=Intl.supportedValuesOf?.('timeZone')||[]
 for(const z of ['UTC',...zones])$('#zones').append(new Option(z,z))
 $('#localZone').onclick=()=>{el('zone').value=Intl.DateTimeFormat().resolvedOptions().timeZone;dirty()}
 function visibility(){
  el('daily').closest('label').hidden=el('schedule').value!=='daily'
  el('start').closest('.prefFields').hidden=!el('quiet').checked
 }
 visibility()
 el('schedule').onchange=el('quiet').onchange=visibility
 $('#lastScan').textContent=data.last?'Last scheduled scan started '+time(data.last):'No scheduled scans yet.'
 const scope=$('#ruleScope')
 for(const h of hosts)scope.add(new Option(h.name,h.id))
 function renderRules(){
  const id=scope.value, list=$('#rules')
  list.replaceChildren()
  for(const [k,title] of Object.entries(data.labels)){
   const label=document.createElement('label')
   label.textContent=title
   const field=document.createElement(id?'select':'input')
   if(id){
    field.add(new Option('Use default · '+(prefs[k]?'on':'off'),''))
    field.add(new Option('On','on'))
    field.add(new Option('Off','off'))
    const value=overrides[id]?.[k]
    field.value=value===undefined?'':value?'on':'off'
    field.onchange=()=>{
     const rules=overrides[id]??={}
     if(!field.value)delete rules[k]
     else rules[k]=field.value==='on'
     if(!Object.keys(rules).length)delete overrides[id]
    }
   }else{
    field.type='checkbox'
    field.checked=prefs[k]
    field.onchange=()=>{prefs[k]=field.checked}
   }
   label.append(field)
   list.append(label)
  }
 }
 scope.onchange=renderRules
 renderRules()
 const note=$('#settingsNote'), save=$('#saveAlerts'), test=$('#testPush')
 note.textContent=feedback
 function dirty(){
  note.textContent='Unsaved changes'
  test.disabled=true
 }
 root.oninput=e=>{if(e.target!==scope&&!e.target.closest('#privacyPanel, #accountPanel'))dirty()}
 test.disabled=demo||!data.stored.user||!data.stored.token
 save.disabled=demo
 test.onclick=async()=>{
  test.disabled=true
  note.textContent='Contacting Pushover…'
  try{note.textContent=(await fleetRequest('/notifications/test')).message}
  catch(e){note.textContent=e.message}
  finally{test.disabled=false}
 }
 save.onclick=async()=>{
  const settings={}
  for(const [k,v] of Object.entries(cfg)){
   const input=el(k)
   settings[k]=typeof v==='boolean'?input.checked:typeof v==='number'?Number(input.value):input.value.trim()
  }
  save.disabled=true
  try{
   const result=await fleetRequest('/notifications',{settings,preferences:prefs,overrides,
     revision:data.revision,token:el('token').value.trim(),user:el('user').value.trim(),clear:$('#clearKeys').checked})
   if(save.isConnected){
    if(root.classList.contains('tourSetup'))finishAlerts()
    else settingsView(result,'Settings saved')
   }
  }catch(e){note.textContent=e.message;save.disabled=false}
 }
}
