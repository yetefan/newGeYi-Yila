// 双人试战视图。客户端只提交意图，卡面、费用和行动许可均来自当前席位快照。
const credential=window.portal?'':location.hash.slice(1)||sessionStorage.getItem('seat')
if(credential)sessionStorage.setItem('seat',credential)
const replayId=window.portal?.replay
const observing=window.portal?.watch
let observedMatch
if(!replayId&&!observing)history.replaceState(null,'',location.pathname)
if(window.portal)$('#skin').hidden=true
const chosen=new Set()
let dismissCard=null
let cursor=0, polling=false, pending=null, nextPoll, clockBase=0, announced=-1
const myAction=()=>!observing&&!replayId&&matchView?.phase==='play' && matchView.active===matchView.seat
const seatName=n=>n===0?'甲':'乙'
const ours=n=>n===matchView.seat?'我方':'对方'
$('#tryFx').remove()
$('#reset').textContent='投降'
$('#reset').disabled=true
historyRows=[]
$('#round').insertAdjacentHTML('afterend','<div id="clock"></div>')
document.body.insertAdjacentHTML('beforeend','<div id="opening"></div><div id="deckUs"></div><div id="deckThem"></div>')
$('#opening').textContent='正在连接战场…'
$('#guide').onclick=()=>panel('操作说明',`
<p>60 秒内点选任意起手牌再确认，未确认则保留原手牌。</p>
<p>拖动随从到己方后线部署。具有前线部署能力的随从也可直接拖到中立或己方前线。按住场上随从拉箭头，指向空前线或己方前线移动，指向敌方单位攻击。守护覆盖相邻非守护单位和场地。</p>
<p>每回合 60 秒，剩余 20 秒时显示倒计时，连续三个己方回合无操作超时判负。双方场地初始生命 30。牌库空后抽牌直接扣除递增的疲劳伤害。</p>
<p>从带有「主动」标记的己方场地拉箭头至高亮目标施法。无需指定目标时拉向战线。悬停或长按查看光环、状态和技能次数。</p>
<p>指定事件拖到高亮目标，其他事件拖向战场。反制向上拖出激活，手牌区内拖动撤销。反制触发后，双方可由已激活的牌自动连锁响应。</p>
<p>自定义规则以房主设置为准。人机与自定义战斗独立记录。</p>`)
$('#end').onclick=()=>{if(myAction()&&!drag&&!busy)send({op:'end'})}
$('#reset').onclick=()=>{
  if(!matchView||finished||pending||drag)return
  if(confirm('确认投降？本局将立即结束。'))send({op:'resign',confirm:true})
}
function tableReason(c,target){
  if(!myAction())return '当前不能行动'
  const legal=matchView.options[c.id]
  if(hand.includes(c)){
    if(matchView.locked)return '本回合不能打出手牌'
    if(c.armed)return legal?.refund&&target==='refund'?'':'拖回手牌区撤销'
    if(c.cost>mana)return '费用不足'
    if(c.type===counter)return legal?.arm&&target==='arm'?'':'向上拖动激活'
    if(c.type===eventType){
      if(!legal?.play)return '没有合法目标'
      if(!legal.targets.length)return target==='cast'?'':'拖至战场使用'
      return legal.targets.includes(target?.id)?'':'请选择高亮目标'
    }
    if(target===1&&c.front_deploy)return legal?.frontDeploy?'':'前线已满或由对方占领'
    if(!legal?.deploy)return '后线已满'
    return target===2?'':'只能部署到己方后线'
  }
  if(c.type===field){
    if(!c.skill)return '场地没有主动技能'
    if(c.skill.cost>mana)return '费用不足'
    if(c.casts>=c.skill.perTurn||c.skill.limit&&c.total_casts>=c.skill.limit)return '技能次数已用完'
    if(!legal?.skill)return '当前没有合法目标'
    if(!legal.targets.length)return target==='cast'?'':'拉向战场施放技能'
    return legal.targets.includes(target?.id)?'':'请选择高亮目标'
  }
  if(c.fresh&&!c.bonuses?.登场行动)return '登场回合无法行动'
  if(c.used && !legal)return '已行动'
  if(target===1){
    if(legal?.move)return ''
    if(line(c)===1)return '不能横向换位'
    if(enemy(rows[1][0]))return '对方占领前线'
    return '前线已满或已行动'
  }
  if(c.bonuses?.禁攻)return '当前无法攻击'
  if(legal?.attack?.includes(target?.id))return ''
  if(matchView.locked)return '本回合不能主动攻击'
  if(c.strategy==='攻击己方玩家')return '攻击方向已改变，请指向己方场地'
  if(!enemy(target))return '请选择合法敌方目标'
  const row=rows[line(target)]
  if(!target.guard && c.type!=='狙击' && row.some((v,i)=>v.guard&&Math.abs(i-row.indexOf(target))===1))return '目标受到守护'
  return '不在攻击范围内'
}
function tableAct(c,target,index){
  if(!myAction()||busy)return
  const op=c.type===field?'skill':c.type===counter?target:c.type===eventType?'play':hand.includes(c)?'deploy':target===1?'move':'attack'
  send({op,source:c.id,index,target:target?.id,front:op==='deploy'&&target===1||undefined})
}
function send(intent){
  if(observing||replayId||pending||!matchView)return
  pending={...intent,version:matchView.version,request:window.portal?portal.requestId():crypto.randomUUID()}
  busy=true
  clearTimeout(nextPoll)
  sync()
}
function updateClock(){
  if(replayId||observing||!matchView||finished)return
  if(matchView.timed===false&&matchView.phase!=='mulligan'){$('#clock').textContent='';return}
  const paused=['reveal','animation'].includes(matchView.phase)
  const seconds=Math.max(0,Math.ceil(matchView.seconds-(paused?0:(performance.now()-clockBase)/1000)))
  const value=seconds<=20?seconds+' 秒':''
  const clock=$('#clock')
  clock.textContent=matchView.phase==='play'?value:''
  clock.classList.toggle('urgent',seconds<=10)
  const node=$('#mullTime')
  if(node){
    node.textContent=value
    node.classList.toggle('urgent',seconds<=10)
  }
}
setInterval(updateClock,200)

function opening(s){
  const box=$('#opening')
  if(replayId||s.phase!=='mulligan'){box.replaceChildren();return}
  const label=seatName(s.seat)+'席 · '+(s.first===s.seat?'先手':'后手')
  box.innerHTML=`<h2>${label}　换牌 <span id="mullTime"></span></h2>
  <div id="selection">${hand.map(c=>'<button aria-pressed="'+chosen.has(c.id)+'">'+card(c)+'</button>').join('')}</div>
  <p>${s.ready?'已确认，等待对方选择':'点选要换掉的手牌，超时保留原手牌'}</p>
  <button id="keep" ${s.ready?'disabled':''}>确认换牌</button>`
  function labelButton(){
    $('#keep').textContent=s.ready?'已确认':chosen.size?'换掉 '+chosen.size+' 张':'保留全部'
  }
  labelButton()
  for(const [i,node] of [...box.querySelectorAll('#selection button')].entries()){
    node.disabled=s.ready
    node.onclick=()=>{
      if(s.ready||pending)return
      const id=hand[i].id
      if(chosen.has(id))chosen.delete(id)
      else chosen.add(id)
      node.setAttribute('aria-pressed',chosen.has(id))
      labelButton()
    }
  }
  $('#keep').onclick=()=>send({op:'mulligan',ids:[...chosen]})
}
function showState(s){
  render()
  $('#end').disabled=busy||!myAction()
  $('#reset').disabled=!replayId&&finished
  $('#round').textContent=finished?'已结束':s.phase==='mulligan'?'换牌中':ours(s.active)+' · 第 '+s.turn+' 回合'
  if(s.look){
    document.body.dataset.desk=s.look.desk
    document.body.dataset.back=s.look.them.back
  }
  for(const [i,id] of ['#deckUs','#deckThem'].entries()){
    const style=i?s.look?.them:s.look?.us
    const box=$(id)
    box.textContent=(i?'对方':'我方')+'牌库  '+s.counts[i]
    if(style){
      const badge=document.createElement('span')
      badge.textContent=style.avatar+'  '+style.title
      box.prepend(badge)
    }
  }
  $('#hand').style.setProperty('--overlap',Math.min(0,(innerWidth*.69-hand.length*Math.min(innerWidth*.11,innerHeight*.14))/Math.max(1,hand.length-1)-innerWidth*.01)+'px')
  document.title=seatName(s.seat)+'席 · '+$('#round').textContent+' | 伊菈'
  $('header small').textContent=seatName(s.seat)+'席 · '+(s.seat===s.first?'先手':'后手')
  if(observing){
    $('#end').hidden=true
    $('#reset').disabled=false
    $('#power').innerHTML='<div class="stat">甲席费用上限<b>'+s.cap+'</b></div>'+gauge(s.cap,s.cap)
    $('#self .count b').textContent=s.ownCount
    $('#round').textContent=finished?'已结束':seatName(s.active)+'席 · 第 '+s.turn+' 回合'
    $('header small').textContent='延迟观战 · 下方甲席'
  }
  if(replayId){
    $('#clock').textContent=''
    $('header small').textContent='录像 · '+(s.seat===s.first?'先手':'后手')
    busy=false
  }
  opening(s)
  updateClock()
  if(finished){
    const title=s.result.winner===null?'平局':ours(s.result.winner)+'获胜'
    $('#clock').classList.remove('urgent')
    $('#clock').textContent=title
    if(!observing&&!replayId&&announced!==s.version){
      announced=s.version
      if($('dialog').open)$('dialog').close()
      panel(title,'<p>'+s.result.reason+' · 第 '+s.turn+' 回合</p><p>关闭后可查阅战斗日志。</p>')
    }
  }
}
function journal(events,seat){
  for(const e of events){
    const c=e.card
    historyRows.push({...e,name:c.name,foe:c.owner!==seat,image:art[c.name],html:full(c)})
  }
}
async function present(s){
  window.YilaAudio?.battle(s,matchView,!!(replayId||observing))
  const before=matchView?placements():new Map()
  const byId=new Map([...before].map(([c,v])=>[c.id,v]))
  const origin=s.reveal?revealOrigin(s.reveal,s.reveal.owner!==s.seat):null
  function landing(card){
    const lane=s.rows[1].some(c=>c.id===card.id)?1:card.owner===s.seat?2:0
    const index=s.rows[lane].findIndex(c=>c.id===card.id)
    return index<0?null:slotCenter(lane,index,s.rows[lane].length)
  }
  if(dismissCard && matchView.reveal?.id!==s.reveal?.id){
    await dismissCard(landing(matchView.reveal))
    dismissCard=null
  }
  // 只补看两个快照之间错过的公开手牌。
  if(matchView){
    for(const e of s.events.filter(e=>['出牌','反制','场地技能'].includes(e.action)&&e.card.id!==matchView.reveal?.id&&e.card.id!==s.reveal?.id)){
      const dismiss=showCard(e.card,ours(e.card.owner)+e.action,revealOrigin(e.card,e.card.owner!==s.seat))
      await new Promise(done=>setTimeout(done,Math.min(delay,600)))
      await dismiss(landing(e.card))
    }
  }
  const move=s.events.find(e=>['部署','移动'].includes(e.action))
  const dead=s.events.filter(e=>e.action==='阵亡')
  if(matchView){
    for(const e of s.events){
      const target=byId.get(e.targetId)?.node
      if(!target)continue
      const source=byId.get(e.card.id)?.node
      if(e.action==='攻击'&&source){
        await BoardFX.play(e.card.type,{source,target,amount:e.damage,back:e.back},delay)
      }else if(['伤害','治疗','护盾'].includes(e.action)){
        await BoardFX.play(e.action==='伤害'?'事件':e.action,{target,amount:e.damage},delay)
      }
    }
  }
  const nodes=dead.map(e=>byId.get(e.card.id)?.node).filter(Boolean)
  if(nodes.length)await BoardFX.play('死亡',{nodes},delay)
  matchView=s
  rows=s.rows
  hand=s.hand
  discard=s.discard
  mana=s.mana
  capacity=s.cap
  turn=s.turn
  finished=!!s.result
  journal(s.events,s.seat)
  cursor=s.cursor
  if(s.reveal&&!dismissCard){
    const response=s.reveal.type===counter
    dismissCard=showCard(s.reveal,ours(s.reveal.owner)+(response?'反制':s.reveal.type===field?'场地技能':'出牌'),origin)
    if(response)BoardFX.play('反制',{target:$('#show .large')},delay)
  }
  busy=!!pending||s.phase==='mulligan'||s.phase==='animation'||s.phase==='reveal'
  showState(s)
  if(before.size&&(move||dead.length)){
    const after=placements(),shifts=[]
    let node,prior
    for(const [c,pos] of after){
      const old=byId.get(c.id)?.point
      if(move?.card.id===c.id){node=pos.node;prior=old}
      else if(old&&Math.abs(old[0]-pos.point[0])>1)shifts.push([pos.node,old])
    }
    if(node&&(prior||move.action==='部署'))await BoardFX.play(move.action,{target:node,prior,shifts},delay)
    else if(shifts.length)await BoardFX.play('补位',{shifts},delay)
  }
  if(s.phase==='play'&&s.locked)tip('本回合不能打出手牌或主动攻击')
  if(s.phase==='play'&&s.events.some(e=>e.action==='超时'))tip('回合超时')
}
async function sync(){
  if(polling)return
  polling=true
  const command=pending
  let wait=140
  try{
    const response=window.portal?null:await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Seat':credential},
      body:JSON.stringify({since:cursor,command:command||undefined}),signal:AbortSignal.timeout(4000)})
    if(response&&!response.ok)throw Error('连接失败')
    const s=response?await response.json():observing?await portal.request({op:'spectate',code:observing,since:cursor,matchId:observedMatch}):await portal.request({room:sessionStorage.room,matchId:sessionStorage.matchId,since:cursor,known:matchView?.version,command:command||undefined})
    if(s.problem){
      wait=0
      sessionStorage.lobbyMessage=s.problem
      location.replace('/')
      return
    }
    if(observing){
      observedMatch=s.matchId
      wait=850
      if(s.waiting){
        $('#opening').innerHTML='<h2>等待公开战况</h2><p>观战延迟一个完整回合，双方手牌始终保密。</p><button id="leaveWatch">返回大厅</button>'
        $('#leaveWatch').onclick=()=>location.assign('/')
        return
      }
    }
    if(s.phase==='waiting'){
      $('#opening').textContent=seatName(s.seat)+'席已连接，等待另一席打开…'
      return
    }
    if(command)pending=null
    if(!command&&pending)return
    clockBase=performance.now()
    if(s.unchanged){
      matchView.seconds=s.seconds
      updateClock()
      $('header small').textContent=s.offline?'对方断线 · 等待重连':seatName(matchView.seat)+'席 · '+(matchView.seat===matchView.first?'先手':'后手')
      return
    }
    if(matchView?.version!==s.version||s.error){
      if(drag)release({type:'cancel'})
      clearTimeout(hover)
      busy=true
      await present(s)
    }else{
      matchView.seconds=s.seconds
      if(command)busy=s.phase!=='play'
    }
    updateClock()
    if(s.error)tip(s.error)
    if(window.portal&&!observing){
      $('header small').textContent=s.offline?'对方断线 · 等待重连':seatName(s.seat)+'席 · '+(s.seat===s.first?'先手':'后手')
      if(s.result){
        $('#reset').textContent='返回大厅'
        $('#reset').disabled=false
        $('#reset').onclick=()=>location.assign('/')
      }
    }
    if(s.result)wait=0
  }catch(err){
    console.warn("试战同步异常",err.name)
    wait=900
    tip('连接中断，正在重试')
    if(!matchView)$('#opening').textContent='连接中断，正在重连…'
  }finally{
    polling=false
    if(wait)nextPoll=setTimeout(sync,pending&&!command?0:wait)
  }
}

async function playback(){
  $('#reset').textContent='返回大厅'
  $('#reset').disabled=false
  $('#reset').onclick=()=>location.assign('/')
  $('#opening').textContent='正在读取本席录像…'
  document.body.classList.add('playback')
  try{
    const tape=await portal.request({op:'replay',id:replayId,scope:sessionStorage.replayScope})
    if(tape.problem||tape.format!==1)throw Error(tape.problem||'录像版本暂不兼容')
    const {cards,frames,events,look}=tape
    let index=-1,playing=false,timer,running=false,queued=null
    const last=frames.length-1
    $('nav').insertAdjacentHTML('beforeend',`<div id="transport">
      <small id="position"></small><input type="range" min="0" max="${last}" value="0" aria-label="回放进度">
      <div><button id="prev" aria-label="上一步">◀</button><button id="play">播放</button><button id="nextFrame" aria-label="下一步">▶</button></div>
    </div>`)
    const slider=$('#transport input')
    function controls(){
      $('#position').textContent=(index+1)+' / '+frames.length+(finished?' · '+matchView.result.reason:'')
      slider.value=index
      $('#prev').disabled=index<=0
      $('#nextFrame').disabled=index===last
      $('#play').textContent=playing?'暂停':index===last?'重播':'播放'
    }
    function pause(){
      playing=false
      clearTimeout(timer)
      controls()
    }
    function schedule(){
      clearTimeout(timer)
      if(!playing||running)return
      if(index===last)return pause()
      timer=setTimeout(()=>frame(index+1,true),matchView.reveal?delay:Math.max(500,delay*1.3))
    }
    const row=ids=>ids.map(id=>cards[id])
    async function frame(n,animate=false){
      if(running){queued=n;return}
      running=true
      try{
        const f=frames[n]
        if(!animate){
          dismissCard=null
          $('#show').replaceChildren()
          matchView=null
          historyRows=[]
          cursor=0
        }
        if(drag)release({type:'cancel'})
        await present({...f,look,options:{},seconds:0,hand:row(f.hand),rows:f.rows.map(row),
          discard:f.discard.map(row),events:events.slice(cursor,f.cursor)})
        index=n
        controls()
      }finally{running=false}
      if(queued!==null){
        const next=queued
        queued=null
        return frame(next)
      }
      schedule()
    }
    $('#play').onclick=()=>{
      if(playing)return pause()
      playing=true
      controls()
      if(!running)frame(index===last?0:index+1,index!==last)
    }
    $('#prev').onclick=()=>{pause();frame(Math.max(0,index-1))}
    $('#nextFrame').onclick=()=>{pause();frame(Math.min(last,index+1),true)}
    slider.oninput=()=>{const n=Number(slider.value);pause();frame(n)}
    $('dialog').addEventListener('beforetoggle',e=>{if(e.newState==='open')pause()})
    $('#guide').onclick=()=>panel('本席录像','<p>拖动进度条跳转，左右按钮逐步查看。战斗日志随画面更新。回放只显示当时本席可见的信息。</p>')
    await frame(0)
  }catch(e){
    $('#opening').textContent=e.message||'读取录像失败'
  }
}
if(observing){
  $('#reset').textContent='返回大厅'
  $('#reset').disabled=false
  $('#reset').onclick=()=>location.assign('/')
}
if(replayId)playback()
else sync()
