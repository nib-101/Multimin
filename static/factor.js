// Keep the verification field unambiguous for password managers.
function setupCodeField(form,required=true){
 const slot=form.querySelector('.codeField')
 if(!slot)return
 function render(recovery){
  slot.innerHTML=`<label>${recovery?'Recovery code':'Verification code'}
   <input name="code" type="text" ${required||recovery?'required':''} autocapitalize="none" spellcheck="false"
    ${recovery?'autocomplete="off" placeholder="One unused recovery code"':
    'autocomplete="one-time-code" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" placeholder="'+(required?'Six-digit authenticator code':'Only if two-factor is enabled')+'"'}></label>
   <button class="codeSwitch" type="button">${recovery?'Use an authenticator code':'Use a recovery code instead'}</button>`
  const remember=form.elements.remember
  if(remember){
   remember.disabled=recovery
   if(recovery)remember.checked=false
  }
  slot.querySelector('button').onclick=()=>{
   render(!recovery)
   form.elements.code.focus()
  }
 }
 render(false)
}
