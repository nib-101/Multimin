const root=document.documentElement,form=document.querySelector('#signIn')
const palette=Number(localStorage.palette||0)
root.classList.toggle('light',localStorage.light==='yes')
root.dataset.theme=['Violet','Lagoon','Rose','Amber'][palette]

async function deviceRequest(op){
 const response=await fetch('/account/'+op,{method:'POST',headers:{'X-Multimin':'1'}})
 if(!response.ok)throw Error('Could not check this device.')
 return response.json()
}
async function restoreLogin(){
 const button=document.querySelector('#resumeDevice')
 const locked=location.search==='?locked'
 if(locked)history.replaceState(null,'','/')
 try{
  const options=await deviceRequest('options')
  if(options.active){location.replace('/');return}
  if(options.days && location.protocol==='https:'){
   document.querySelector('#rememberLabel').textContent='Remember this device for '+options.days+(options.days===1?' day':' days')
   document.querySelector('#rememberRow').hidden=false
  }
  if(!options.known)return
  button.hidden=false
  button.onclick=async()=>{
   button.disabled=true
   try{
    if((await deviceRequest('resume')).ok){location.replace('/');return}
    button.hidden=true
   }catch{button.disabled=false}
   document.querySelector('#result').textContent='Please sign in again.'
  }
  if(!locked&&!document.hidden)await button.onclick()
 }catch{ /* Password sign-in remains available. */ }
}
setupCodeField(form,false)
restoreLogin()

form.onsubmit=async e=>{
 e.preventDefault()
 const note=document.querySelector('#result'),button=form.querySelector('.primary')
 button.disabled=true
 note.textContent='Signing in…'
 try{
  const response=await fetch('/account/login',{method:'POST',headers:{'Content-Type':'application/json','X-Multimin':'1'},
   body:JSON.stringify({...Object.fromEntries(new FormData(form)),remember:form.elements.remember.checked&&form.elements.code.value.trim().length===6})})
  if(response.ok){location.replace('/');return}
  form.elements.code.value=''
  note.textContent=response.status===429?'Too many attempts. Try again in '+response.headers.get('Retry-After')+' seconds.':
   'Check your username, password and code. If you just used a code, wait for the next one.'
 }catch{note.textContent='Could not reach Multimin. Try again.'}
 finally{button.disabled=false}
}
if(location.protocol==='http:')document.querySelector('#result').textContent='Local HTTP connection. Use only on this device or through an SSH tunnel.'
