const root=document.documentElement,form=document.querySelector('#signIn')
const palette=Number(localStorage.palette||0)
root.classList.toggle('light',localStorage.light==='yes')
root.dataset.theme=['Violet','Lagoon','Rose','Amber'][palette]
root.style.setProperty('--h',[255,190,337,28][palette])
form.onsubmit=async e=>{
 e.preventDefault()
 const note=document.querySelector('#result'),button=form.querySelector('button')
 button.disabled=true
 note.textContent='Signing in…'
 try{
  const response=await fetch('/account/login',{method:'POST',headers:{'Content-Type':'application/json','X-Multimin':'1'},
   body:JSON.stringify(Object.fromEntries(new FormData(form)))})
  if(response.ok){location.replace('/');return}
  form.elements.code.value=''
  note.textContent=response.status===429?'Too many attempts. Try again in '+response.headers.get('Retry-After')+' seconds.':
   'Check your username, password and code. If you just used a code, wait for the next one.'
 }catch{note.textContent='Could not reach Multimin. Try again.'}
 finally{button.disabled=false}
}
if(location.protocol==='http:')document.querySelector('#result').textContent='Local HTTP connection. Use only on this device or through an SSH tunnel.'
