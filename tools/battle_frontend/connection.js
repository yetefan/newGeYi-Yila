'use strict'
window.portal=(()=>{
  const tab=sessionStorage
  const hash=new URLSearchParams(location.hash.slice(1))
  const live=document.documentElement.hasAttribute('data-live')
  const trial=live?null:hash.get('trial')
  if(trial){
    tab.trial='1'
    delete tab.session
    delete tab.device
    delete tab.room
  }
  if(document.documentElement.hasAttribute('data-paired'))tab.trial='1'
  const store=live?localStorage:tab.trial?tab:localStorage
  function requestId(){
    return Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')
  }
  if(!tab.device)tab.device=requestId()
  async function request(body){
    const res=await fetch('/api',{method:'POST',
      headers:{'Content-Type':'application/json',...(live?{}:{'X-Seat':store.session||''}),'X-Device':tab.device},
      body:JSON.stringify(body),signal:AbortSignal.timeout(6000)})
    if(!res.ok)throw Error('请求未完成，请重试')
    return res.json()
  }
  const replay=hash.get("replay")
  const watch=hash.get('watch')
  history.replaceState(null,"",location.pathname+(replay?"#replay="+encodeURIComponent(replay):watch?'#watch='+encodeURIComponent(watch):''))
  return {live,watch,request,requestId,store,trial,replay,invite:hash.get('join')}
})()
