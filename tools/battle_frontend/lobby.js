'use strict'
const el=id=>document.getElementById(id)
let info,selected='',ids=[],revision,dirty=false,room='',poll,sequence=0
let finishedRoom=null,rematchBusy=false,watchVersion=0,checked=null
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
if(portal.live&&document.documentElement.hasAttribute('data-group-login')){
  let countdown,checkTimer,generation=0
  function reset(){
    generation++
    clearInterval(countdown)
    clearTimeout(checkTimer)
    el('groupCommand').textContent=''
    el('groupWait').hidden=true
    el('groupForm').hidden=el('loginMode').hidden=false
    show('')
  }
  function switchLogin(group){
    el('privateLogin').hidden=group
    el('groupLogin').hidden=!group
    el('loginMode').textContent=group?'使用私聊验证码':'使用群聊登录'
    el('loginMode').hidden=false
  }
  switchLogin(true)
  el('loginMode').onclick=()=>switchLogin(el('groupLogin').hidden)
  el('groupReset').onclick=reset
  el('copyCommand').onclick=()=>copy(el('groupCommand').textContent)
  el('groupForm').onsubmit=async e=>{
    e.preventDefault()
    const qq=el('loginQQ').value
    const start=Date.now(),id=++generation
    el('loginMode').hidden=true
    el('groupForm').querySelector('button').disabled=true
    show('')
    let response
    try{
      response=await call('groupBegin',{qq})
    }catch(err){
      reset()
      show(err.message)
      return
    }finally{
      el('groupForm').querySelector('button').disabled=false
    }
    const {code,expiresIn}=response,until=start+expiresIn*1000
    el('qqTail').textContent=qq.slice(-4)
    el('groupForm').hidden=true
    el('groupWait').hidden=false
    el('groupCommand').textContent='伊菈登录 '+code
    function tick(){
      const left=Math.max(0,Math.ceil((until-Date.now())/1000))
      el('groupTime').textContent=Math.floor(left/60)+':'+String(left%60).padStart(2,'0')
      if(!left){
        reset()
        show('登录指令已过期，请重新生成')
      }
    }
    async function check(){
      if(id!==generation)return
      let result
      try{
        result=await portal.request({op:'groupPoll',code})
      }catch{
        if(id===generation)checkTimer=setTimeout(check,2500)
        return
      }
      if(id!==generation)return
      if(result.pending)checkTimer=setTimeout(check,2000)
      else{
        reset()
        if(result.ok)await enterLobby(result)
        else show(result.problem||'请重新生成登录指令')
      }
    }
    countdown=setInterval(tick,500)
    checkTimer=setTimeout(check,1500)
    tick()
  }
}
el('privateLogin').querySelector('form').onsubmit=async e=>{
  e.preventDefault()
  await enterLobby(await call('login',{code:el('code').value}))
}
async function enterLobby(res){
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
  clearTimeout(poll)
  watchVersion++
  setFinishedRoom(null)
  info=await call('profile')
  updateModeHelp()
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
  el('rematchDeck').replaceChildren(...Array.from(decks.options,o=>o.cloneNode(true)))
  choose(prefer||(info.decks[info.roomDeck]&&info.roomDeck)||Object.keys(info.decks)[0]||'')
  setupFilters()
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
const rarity=['','起点','黑化','白化','黄化','红化','奇点']
const units=['常规','突击','远程','狙击']
const filters=['seriesFilter','typeFilter','starFilter']
function setupFilters(){
  const cards=Object.values(info.cards).filter(c=>!c.token)
  function populate(id,values,label=v=>v){
    const select=el(id),previous=select.value
    select.length=1
    for(const value of values)select.add(new Option(label(value),value))
    if(values.some(v=>String(v)===previous))select.value=previous
  }
  populate('seriesFilter',[...new Set(cards.flatMap(c=>c.series))].sort((a,b)=>a.localeCompare(b,'zh-CN')))
  populate('typeFilter',['随从',...units,'事件','场地','反制'],v=>v==='随从'?'全部随从':v)
  populate('starFilter',[1,2,3,4,5,6],v=>v+'★ · '+rarity[v])
}
function catalog(){
  visibleArt?.disconnect()
  el('cards').replaceChildren()
  el('cards').scrollTop=0
  const entries=Object.entries(info.cards)
  const balance=document.documentElement.hasAttribute('data-balance')
  if(balance)entries.sort(([,a],[,b])=>a.number.localeCompare(b.number))
  const query=el('search').value.trim().toLowerCase()
  const [series,type,star]=filters.map(id=>{
    const select=el(id)
    select.classList.toggle('active',!!select.value)
    return select.value
  })
  el('resetFilters').disabled=!(query||series||type||star)
  for(const [id,c] of entries){
    if(c.token||series&&!c.series.includes(series)||star&&c.star!==Number(star))continue
    if(type && !(type==='随从' ? units.includes(c.type) : type===c.type))continue
    const keywords=[c.name,c.type,...c.series,c.number,rarity[c.star],...(c.definition.tags||[])]
    if(query&&!keywords.some(v=>String(v??'').toLowerCase().includes(query)))continue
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
  const count=el('cards').childElementCount
  el('matches').textContent=count+' 张卡'
  if(!count){
    const empty=document.createElement('p')
    empty.className='empty'
    empty.textContent='没有符合条件的卡牌，试试清空筛选。'
    el('cards').append(empty)
  }
}
function choose(id){
  selected=id
  const deck=info.decks[id]
  revision=deck?.revision
  el('decks').value=el('rematchDeck').value=id
  ids=[...(deck?.ids||[])]
  el('name').value=deck?.name||''
  el('share').value=deck?.code||''
  dirty=false
  render()
}
function change(id,delta){
  if(delta===1){
    if(ids.length>=40){
      el('saveNote').textContent='卡组已有 40 张，请先移除一张再添加「'+info.cards[id].name+'」'
      return
    }
    ids.push(id)
  }else ids.splice(ids.indexOf(id),1)
  dirty=true
  el('share').value=''
  render()
}
function deckRules(){
  if(finishedRoom)return finishedRoom.rules||undefined
  if(el('kind').value==='custom')return Object.fromEntries(['budget','faction','limits'].map(k=>[k,el(k).checked]))
}
function describeIssues(errors,rules){
  const issues=el('issues')
  issues.replaceChildren()
  if(!errors.length)return
  const heading=document.createElement('strong'),list=document.createElement('ul')
  heading.textContent=(rules?'自定义对战':'普通对战')+' · 还需调整 '+errors.length+' 项'
  for(const reason of errors){
    const item=document.createElement('li')
    item.textContent=reason
    list.append(item)
  }
  issues.append(heading,list)
  issues.scrollTop=0
}
function updateDeckActions(){
  const saveFirst=dirty||!selected
  const first=checked?.errors[0]
  const reason=!checked?'正在检查卡组…':first?'暂不可出战 · '+first:''
  const hints=[saveFirst?'请先保存当前卡组':null,reason].filter(Boolean)
  el('createHint').textContent=hints.join('。')
  el('create').disabled=saveFirst||!!reason
  // The host may have relaxed rules. Joining checks the actual room on the server.
  el('join').disabled=saveFirst||!checked
  updateRematch()
}
async function render(){
  const ticket=++sequence
  checked=null
  el('saveNote').textContent=''
  el('issues').replaceChildren()
  updateDeckActions()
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
  el('stats').textContent=ids.length+' 张'
  const rules=deckRules()
  let r
  try{
    r=await call('check',{ids,rules})
  }catch(e){
    if(ticket!==sequence)return
    checked={errors:[e.message||'校验失败，请刷新后重试']}
    describeIssues(checked.errors,rules)
    updateDeckActions()
    el('join').disabled=true
    return
  }
  if(ticket!==sequence)return
  checked=r
  el('stats').textContent=ids.length+' 张　星级 '+r.stars+(rules?.budget===false?'':'/'+ids.length*3)
    +'　主阵营 '+r.main+(rules?.faction===false?'':'/15')
  describeIssues(r.errors,rules)
  updateDeckActions()
}
el('new').onclick=()=>choose('')
el('decks').onchange=el('rematchDeck').onchange=e=>{
  if(dirty&&!confirm('切换会放弃未保存的修改，继续吗？')){
    e.target.value=selected
    return
  }
  choose(e.target.value)
}
el('name').oninput=()=>{dirty=true;el('saveNote').textContent='';updateDeckActions()}
el('search').oninput=catalog
for(const id of filters)el(id).onchange=catalog
el('resetFilters').onclick=()=>{
  for(const id of [...filters,'search'])el(id).value=''
  catalog()
}
el('save').onclick=async()=>{
  el('save').disabled=true
  const ticket=sequence
  try{
    const r=await call('save',{name:el('name').value,ids,revision,deck:selected})
    await load(r.deck)
    el('saveNote').textContent=r.errors.length
      ? '草稿已保存'+(deckRules()?'。普通对战还需调整，'+r.errors[0]:'')
      : '卡组已保存，可用于普通对战'
  }catch(e){
    if(ticket===sequence)el('saveNote').textContent='保存失败 · '+e.message
    if(el('hall').hidden)show(e.message)
  }finally{el('save').disabled=false}
}
el('copy').onclick=()=>el('share').value?copy(el('share').value):show('请先保存卡组')
el('import').onclick=async()=>{
  let r
  try{r=await call('import',{code:el('share').value.trim()})}
  catch(e){el('saveNote').textContent='导入失败 · '+e.message;return}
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
function setFinishedRoom(r){
  const before=JSON.stringify(deckRules())
  finishedRoom=r
  el('nextDeck').hidden=!r
  el('cancelAgain').hidden=!r?.agreed
  el('again').hidden=!r||r.agreed
  updateRematch()
  if(before!==JSON.stringify(deckRules()))render()
}
function updateRematch(){
  const locked=rematchBusy||!!finishedRoom?.agreed
  el('editor').inert=el('collection').inert=el('rematchDeck').disabled=locked
  el('cancelAgain').disabled=el('leave').disabled=rematchBusy
  if(!finishedRoom)return
  const hint=dirty||!selected?'请先在「我的卡组」保存修改':!checked?'正在检查卡组':
    checked.errors.length?'暂不能再战 · '+checked.errors[0]:''
  el('deckHint').textContent=finishedRoom.agreed?'已准备，取消后可以换卡组':hint||'换卡组后可直接再战'
  el('again').disabled=locked||!!hint
}
function waitForRoom(r,automatic){
  clearTimeout(poll)
  const version=++watchVersion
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
  setFinishedRoom(r.finished?r:null)
  if(r.kind==='queue')el('number').textContent='搜索中…'
  el('status').textContent=r.kind==='queue'?'正在匹配实力相近的对手':r.finished?(r.agreed?'等待对方同意再战':'本局已结束'):'等待好友加入'
  if(automatic||r.finished)poll=setTimeout(async()=>{
    try{
      const state=await call('watch',{room})
      if(version===watchVersion)waitForRoom(state,true)
    }
    catch(e){
      if(version!==watchVersion)return
      if(e.message==='房间已关闭'){
        setFinishedRoom(null)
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
function updateModeHelp(){
  const practice=!portal.live&&info?.trialOpponent
    ? '本机指定对手 · '+info.trialOpponent+'。再战仍与该对手练习，记录仅保存在本次隔离试战中。'
    : '每局从'+(info?.botCount?' '+info.botCount+' 名':'全部')+'高难对手中等概率抽取一名，各有独立卡组。再战重新抽取，战绩单独记录，不发正式奖励。'
  el('modeHelp').textContent=({ai:practice,queue:'优先匹配实力相近的玩家，等待时逐渐扩大范围。',custom:'不计正式战绩与奖励。换牌仍限 60 秒，仍需拥有卡牌。'})[el('kind').value]||'使用已保存的当前卡组。'
}
el('kind').onchange=()=>{
  const mode=el('kind').value
  el('conditions').hidden=mode!=='custom'
  el('create').textContent=({ai:'开始练习',queue:'开始匹配'})[mode]||'创建房间'
  updateModeHelp()
  render()
}
for(const id of ['budget','faction','limits'])el(id).onchange=render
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
async function prepareAgain(op){
  if(rematchBusy||!finishedRoom)return
  rematchBusy=true
  clearTimeout(poll)
  watchVersion++
  updateRematch()
  try{
    const r=await call(op,{room,matchId:finishedRoom.matchId,deck:selected,revision})
    waitForRoom(r,true)
  }catch(e){
    show(e.message)
    await resume()
  }finally{
    rematchBusy=false
    updateRematch()
  }
}
el('again').onclick=()=>prepareAgain('rematch')
el('cancelAgain').onclick=()=>prepareAgain('cancelRematch')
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
  watchVersion++
  room=''
  setFinishedRoom(null)
  delete sessionStorage.room
  delete sessionStorage.matchId
  el('waiting').hidden=true
  el('choose').hidden=false
  show('已离开房间')
}
el('room').value=portal.invite||''
if(sessionStorage.lobbyMessage){
  show(sessionStorage.lobbyMessage)
  delete sessionStorage.lobbyMessage
  sessionStorage.blocked='1'
}
if(portal.store.session&&!portal.trial)load()
else login()
