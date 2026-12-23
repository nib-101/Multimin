const token=location.hash.slice(1)
history.replaceState(null,'','/')
const form=document.querySelector('#createAdmin'),note=document.querySelector('#result')
const button=form.querySelector('button')
if(/^[\w-]{43}$/.test(token)){
 button.disabled=false
 note.textContent=''
}
form.onsubmit=async e=>{
 e.preventDefault()
 const body=Object.fromEntries(new FormData(form))
 if(body.password!==body.repeat){note.textContent='The passwords don’t match.';return}
 button.disabled=true
 try{
  const r=await fetch('/setup',{method:'POST',headers:{'Content-Type':'application/json','X-Setup':token},body:JSON.stringify(body)})
  if(!r.ok){
   note.textContent=r.status===400?'Use matching passwords of 15 to 256 characters.':'Setup unavailable. Check the terminal for the current link or an existing installation.'
   button.disabled=r.status!==400
   return
  }
 }catch{note.textContent='Check the terminal for setup status before trying again.';return}
 form.reset()
 sessionStorage.setItem('welcome','yes')
 form.innerHTML='<h2>Account created</h2><p role="status">Starting Multimin… Sign in as admin with your new password to continue.</p>'
 for(let attempt=0;attempt<60;attempt++){
  await new Promise(resolve=>setTimeout(resolve,1500))
  try{if((await fetch('/healthz',{cache:'no-store'})).ok){location.replace('/');return}}catch{}
 }
 form.innerHTML='<p>Check the terminal. Once Multimin starts, <a href="/">sign in</a>. You don’t need to run setup again.</p>'
}
