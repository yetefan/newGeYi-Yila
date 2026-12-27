'use strict'
const el=id=>document.getElementById(id)
let info,selected='',ids=[],revision,dirty=false,room='',poll,sequence=0
const show=text=>el('message').textContent=text
const button=(text,fn)=>{
  const b=document.createElement('button')
  b.textContent=text
  b.onclick=fn
  return b
}
async function call(op,body={}){
  const res=await portal.request({op,...body})
  if(res.problem){
    if(res.problem==='请重新登录'){
      delete portal.store.session
      login()
    }
    throw Error(res.problem)
  }
  return res
}
window.onunhandledrejection=e=>show(e.reason.message||'连接失败')
async function copy(value){
  try{
    await navigator.clipboard.writeText(value)
  }catch{
    window.prompt('请长按或全选复制',value)
    return
  }
  show('已复制')
}
function login(){
  clearTimeout(poll)
  el('book').close()
  el('login').hidden=false
  el('hall').hidden=el('archive').hidden=el('logout').hidden=true
  el('account').textContent=''
  if(portal.trial&&!portal.live){
    el('loginHelp').textContent='本机隔离体验 · 模拟私聊已填入验证码，5 分钟内有效。'+(document.documentElement.hasAttribute('data-persistent')?'本机保留试验账号与已结束的战斗档案。':'关闭启动窗口后清空本次试验。')
    el('code').value=portal.trial
  }
  if(document.documentElement.hasAttribute('data-paired')){
    el('loginHelp').textContent='同网双人试战 · 仅限本次临时账号。'+(portal.trial?'验证码已填入，5 分钟内有效。':'请使用房主给出的临时验证码。')
  }
}
document.querySelector('form').onsubmit=async e=>{
  e.preventDefault()
  const res=await call('login',{code:el('code').value})
  if(portal.live)portal.store.session='active'
  else portal.store.session=res.token
  if(portal.live||document.documentElement.hasAttribute('data-paired')){
    history.replaceState(null,'','/'+(portal.invite?'#join='+encodeURIComponent(portal.invite):''))
    location.reload()
    return
  }
  portal.trial=null
  el('code').value=''
  show('')
  await load()
}
el('logout').onclick=async()=>{
  await call('logout')
  delete portal.store.session
  delete sessionStorage.room
  delete sessionStorage.matchId
  location.replace('/')
}
async function load(prefer){
  info=await call('profile')
  if(document.documentElement.hasAttribute('data-balance'))el('search').placeholder='卡名、系列、类型或编号'
  if(info.paired){
    el('friends').querySelector('.hint').textContent=info.host?'创建房间后，点「邀请另一台设备」。只把邀请交给同一可信网络内的对手。':'选择卡组后加入房间。断线保留 180 秒，计时继续。'
  }
  el('account').textContent=info.label+' · '+info.server+(sessionStorage.trial?' · 隔离试验':'')
  el('login').hidden=true
  el('hall').hidden=el('archive').hidden=el('logout').hidden=false
  const decks=el('decks')
  decks.replaceChildren()
  for(const [id,d] of Object.entries(info.decks))decks.add(new Option(d.name,id))
  decks.add(new Option('新草稿',''))
  choose(prefer||Object.keys(info.decks)[0]||'')
  catalog()
  room=info.room
  el('choose').hidden=!!room
  el('waiting').hidden=!room
  if(room){
    el('number').textContent=room
    el('leave').hidden=el('again').hidden=el('link').hidden=true
    el('resume').hidden=false
    el('status').textContent='你已有房间'
    if(!sessionStorage.blocked)await resume()
    delete sessionStorage.blocked
  }
}
// 浏览器的原生懒加载会越过多行、提前请求大量原画。把预取范围限制在收藏视口附近。
const visibleArt=typeof IntersectionObserver==='undefined'?null:new IntersectionObserver(entries=>{
  for(const entry of entries){
    const img=entry.target
    if(!entry.isIntersecting||!img.isConnected)continue
    visibleArt.unobserve(img)
    img.src=img.dataset.url
  }
},{rootMargin:'60px'})
function catalog(){
  visibleArt?.disconnect()
  el('cards').replaceChildren()
  const entries=Object.entries(info.cards)
  const balance=document.documentElement.hasAttribute('data-balance')
  if(balance)entries.sort(([,a],[,b])=>a.number.localeCompare(b.number))
  const query=el('search').value.trim()
  for(const [id,c] of entries){
    const keywords=balance?[...c.series,c.number,...(c.definition.tags||[])]:[]
    if(c.token||![c.name,c.type,...keywords].some(v=>v.includes(query)))continue
    const b=button('',()=>change(id,1))
    const d=c.definition
    b.title=d.text||c.type
    const stats=document.createElement('span')
    stats.textContent=d.type==='场地'?'初始生命 30':d.cost+' 费'+(d.atk==null?'':'　'+d.atk+' / '+d.hp+(d.guard?' · 守护':''))
    const img=document.createElement('img'),label=document.createElement('b')
    img.loading="lazy"
    img.alt=c.name
    const url=art[c.name]||'/preview/board/astral.png'
    if(visibleArt&&el('cards').childElementCount){
      img.dataset.url=url
      visibleArt.observe(img)
    }else img.src=url
    label.textContent=(balance?c.number+' · '+c.series.join('/')+' · ':'')+c.star+'★ · '+c.type+' · '+(c.count?'持有 '+c.count:'未收藏')
    b.append(img,c.name,stats,label)
    el('cards').append(b)
  }
}
function choose(id){
  selected=id
  const deck=info.decks[id]
  revision=deck?.revision
  el('decks').value=id
  ids=[...(deck?.ids||[])]
  el('name').value=deck?.name||''
  el('share').value=deck?.code||''
  dirty=false
  render()
}
function change(id,delta){
  if(delta===1){
    if(ids.length>=40)return show('已达 40 张上限')
    ids.push(id)
  }else ids.splice(ids.indexOf(id),1)
  dirty=true
  el('share').value=''
  render()
}
async function render(){
  const ticket=++sequence
  el('stack').replaceChildren()
  for(const id of new Set(ids)){
    const row=document.createElement('div'),label=document.createElement('span')
    const c=info.cards[id]
    label.textContent=c?c.name:'已停用'
    const plus=button('+',()=>change(id,1))
    plus.disabled=!c
    row.append(label,button('−',()=>change(id,-1)),String(ids.filter(v=>v===id).length),plus)
    el('stack').append(row)
  }
  el('create').disabled=el('join').disabled=true
  el('stats').textContent=ids.length+' 张'
  const r=await call('check',{ids})
  if(ticket!==sequence)return
  el('stats').textContent=ids.length+' 张　星级 '+r.stars+'/'+ids.length*3+'　主阵营 '+r.main+'/15'
  el('issues').textContent=r.errors.join(' · ')
  el('join').disabled=dirty||!selected
  el('create').disabled=dirty||!selected||el('kind').value!=='custom'&&!!r.errors.length
}
el('new').onclick=()=>choose('')
el('decks').onchange=e=>choose(e.target.value)
el('name').oninput=()=>{dirty=true;el('create').disabled=el('join').disabled=true}
el('search').oninput=catalog
el('save').onclick=async()=>{
  el('save').disabled=true
  try{
    const r=await call('save',{name:el('name').value,ids,revision,deck:selected})
    await load(r.deck)
    show(r.errors.length?'已保存草稿，请修正后再出战':'卡组已保存')
  }finally{el('save').disabled=false}
}
el('copy').onclick=()=>el('share').value?copy(el('share').value):show('请先保存卡组')
el('import').onclick=async()=>{
  const r=await call('import',{code:el('share').value.trim()})
  choose('')
  ids=r.ids
  dirty=true
  el('name').value='导入卡组'
  render()
}
function enter(){
  sessionStorage.room=room
  location.assign('/preview/board/')
}
function waitForRoom(r,automatic){
  clearTimeout(poll)
  room=r.room
  if(r.started&&!r.finished){
    sessionStorage.matchId=r.matchId
    return enter()
  }
  el('choose').hidden=true
  el('waiting').hidden=false
  el('number').textContent=room
  el('resume').hidden=true
  el('leave').hidden=false
  el('link').hidden=r.kind==='queue'||r.finished||!!info.paired&&!info.host
  if(info.paired&&info.host)el('link').textContent='邀请另一台设备'
  el('again').hidden=!r.finished||r.agreed
  if(r.kind==='queue')el('number').textContent='搜索中…'
  el('status').textContent=r.kind==='queue'?'正在匹配实力相近的对手':r.finished?(r.agreed?'等待对方同意再战':'本局已结束'):'等待好友加入'
  if(automatic||r.finished)poll=setTimeout(async()=>{
    try{waitForRoom(await call('watch',{room}),true)}
    catch(e){
      if(e.message==='房间已关闭'){
        room=''
        delete sessionStorage.room
        delete sessionStorage.matchId
        el('choose').hidden=false
        el('waiting').hidden=true
      }else el('resume').hidden=false
      show(e.message)
    }
  },1600)
}
async function resume(){
  try{waitForRoom(await call('resume',{room}),true)}
  catch(e){show(e.message);el('resume').hidden=false}
}
el('kind').onchange=()=>{
  const mode=el('kind').value
  el('conditions').hidden=mode!=='custom'
  el('create').textContent=({ai:'开始练习',queue:'开始匹配'})[mode]||'创建房间'
  el('modeHelp').textContent=({ai:'每局从五名高难对手中等概率抽取一名，各有独立卡组。再战重新抽取，战绩单独记录，不发正式奖励。',queue:'优先匹配实力相近的玩家，等待时逐渐扩大范围。',custom:'不计正式战绩与奖励。换牌仍限 60 秒，仍需拥有卡牌。'})[mode]||'使用已保存的当前卡组。'
  render()
}
el('create').onclick=async()=>{
  const kind=el('kind').value
  const rules=kind==='custom'?Object.fromEntries(['health','mana','timed','budget','faction','limits'].map(k=>[k,el(k).type==='number'?el(k).valueAsNumber:el(k).checked])):undefined
  waitForRoom(await call('create',{deck:selected,revision,kind,rules}),true)
}
const roomNumber=()=>el('room').value.trim().split('#join=').pop().split('&')[0]
el('spectate').onclick=async()=>{
  const code=roomNumber()
  await call('spectate',{code})
  location.assign('/preview/board/#watch='+encodeURIComponent(code))
}
el('join').onclick=async()=>{
  const code=roomNumber()
  const {rules}=await call('inspect',{code})
  if(rules){
    const labels={timed:'计时',budget:'星级预算',faction:'阵营限制',limits:'禁限名单'}
    const note=Object.entries(labels).map(([k,v])=>v+' '+(rules[k]?'开':'关')).join('　')
    if(!confirm('自定义房间 · 不计正式战绩与奖励\n初始生命 '+rules.health+'　初始费用 '+rules.mana+'\n'+note+'\n确认加入？'))return
  }
  waitForRoom(await call('join',{deck:selected,revision,code,rules}),true)
}
el('again').onclick=async()=>waitForRoom(await call('rematch',{room}),true)
el('resume').onclick=resume
el('link').onclick=async()=>{
  if(!info.paired)return copy(location.origin+'/#join='+room)
  const dlg=el('pair')
  if(dlg.dataset.room!==room||Date.now()>=Number(dlg.dataset.expiry)){
    const pair=await call('pair',{room})
    dlg.dataset.room=room
    dlg.dataset.expiry=Date.now()+295000
    el('pairAddress').textContent=location.origin
    el('pairCode').textContent=pair.code
    el('pairRoom').textContent=room
    el('pairCopy').onclick=()=>copy(location.origin+'/#join='+room+'&trial='+pair.code)
  }
  dlg.showModal()
}
el('leave').onclick=async()=>{
  await call('leave',{room})
  clearTimeout(poll)
  delete sessionStorage.room
  delete sessionStorage.matchId
  location.replace('/')
}
el('room').value=portal.invite||''
if(sessionStorage.lobbyMessage){
  show(sessionStorage.lobbyMessage)
  delete sessionStorage.lobbyMessage
  sessionStorage.blocked='1'
}
if(portal.store.session&&!portal.trial)load()
else login()
