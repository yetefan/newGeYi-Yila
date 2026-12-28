// 197 本地交互样例。所有数值与脚本仅供试演。
const liveTable=document.currentScript.hasAttribute("data-match")
let matchView=null
const $ = s => document.querySelector(s)
const lanes = [...document.querySelectorAll('.lane')]
let alternate = false
function sky(){
  const c=$('canvas'), g=c.getContext('2d'), w=c.width=innerWidth,h=c.height=innerHeight
  c.classList.toggle('astral',!alternate)
  if(!alternate)return
  const glow=(x,y,r,color)=>{
    const gradient=g.createRadialGradient(x,y,0,x,y,r)
    gradient.addColorStop(0,color)
    gradient.addColorStop(1,'transparent')
    g.fillStyle=gradient
    g.fillRect(x-r,y-r,2*r,2*r)
  }
  let seed=762
  const rand=()=> (seed=seed*16807%2147483647)/2147483647
  g.globalCompositeOperation='lighter'
  for(let i=0;i<220;i++){
    const x=rand()*w
    glow(x,h*(.92-.85*x/w+(rand()-.5)*.47),h*(.04+rand()*.28),
      i%2?'#25489417':'#7239981a')
  }
  for(let i=0;i<w*2;i++){
    const x=rand()*w,y=rand()*h,r=rand()**5*1.6+.3
    g.fillStyle='rgba(195,222,255,'+rand()*.7+')'
    g.fillRect(x,y,r,r)
    if(i%65===0){
      glow(x,y,12,'#8dcfff88')
      g.fillRect(x-4,y,9,1)
      g.fillRect(x,y-6,1,13)
    }
  }
  g.translate(w/2,h*.42)
  g.strokeStyle='#e3cb8b42'
  for(const size of [.23,.34,.35,.37]){
    g.beginPath()
    g.arc(0,0,size*h,0,Math.PI*2)
    g.stroke()
  }
  for(let i=0;i<120;i++){
    g.rotate(Math.PI/60)
    g.beginPath()
    g.moveTo(0,h*.35)
    g.lineTo(0,h*(i%5?.355:.37))
    g.stroke()
  }
}
onresize=sky
$('#skin').onclick=()=>{alternate=!alternate;sky()}
sky()

const field='场地',eventType='事件',counter='反制'
const unit=(name,type,cost,atk,hp,guard=false)=>({name,type,cost,atk,hp,guard})
let rows, hand, historyRows, discard, mana, turn, capacity, busy, drag, finished, delay=750
const all=()=>rows.flat().concat(hand)
const line=c=>rows.findIndex(row=>row.includes(c))
const enemy=c=>liveTable ? c?.owner===1-matchView?.seat : line(c)===0
const mobile=c=>line(c)===2 && c.type!==field && !c.used && !c.fresh
const canAct=c=>liveTable ? line(c)>0 && !!matchView.options[c.id] : line(c)>0 && c.type!==field && !c.fresh && (!c.used || (c.used==='移动' && c.type==='突击'))
function reset(){
  if(busy)return
  rows=[
    [unit('附魔蚂蚁','常规',1,2,2),unit('那破旧的绞型架',field,null,null,30),unit('圣光龙神','远程',5,4,5,true)],
    [],
    [unit('跳舞的「水」','突击',2,3,4),unit('静谧之森',field,null,null,30),unit('鸽子信使','狙击',2,2,3)]
  ]
  hand=[unit('一盆橘猫','常规',2,2,4,true),unit('捕猎之时',eventType,2),
    unit('伊尔达青蛙','远程',3,4,3),unit('告解钟声',counter,1),unit('回血之喵','常规',1,1,3)]
  turn=capacity=6
  mana=6
  historyRows=[]
  discard=[[],[]]
  finished=false
  render()
  tip('拖动手牌出牌\n按住随从拉出箭头')
}
function state(c){
  if(c.armed)return '已激活'
  if(c.statuses?.眩晕)return '眩晕'
  if(c.bonuses?.免疫伤害次数)return '免伤 ×'+c.bonuses.免疫伤害次数
  if(c.skill)return c.casts>=c.skill.perTurn||(c.skill.limit&&c.total_casts>=c.skill.limit)?'已施放':'主动 · '+c.skill.cost
  if(c.shield)return '盾 '+c.shield
  if(c.guard)return '守护'
  if(c.bonuses?.禁攻)return '禁攻'
  if(c.fresh&&!c.bonuses?.登场行动)return '新登场'
  if(c.used && !canAct(c))return '已行动'
  return ''
}
function safeText(value){
  const n=document.createElement('span')
  n.textContent=String(value)
  return n.innerHTML.replaceAll('"','&quot;')
}
function card(c){
  return `<div data-id="${all().indexOf(c)}" class="card ${c.star===6?'six':''} ${enemy(c)?'foe':''} ${c.type===field?'field':''} ${canAct(c)?'ready':''} ${c.armed?'armed':''}">
    <img draggable="false" alt="${safeText(c.name)}" src="${art[c.name]}">
    <b>${safeText(c.name)}</b><span>${c.type}</span>
    ${c.cost!=null?'<em>'+c.cost+'</em>':''}
    ${c.atk!=null?'<i class="'+(c.bonuses?.持续光环>0?'empowered':c.bonuses?.持续光环<0?'weakened':'')+'">'+c.atk+'</i>':''}
    ${c.hp!=null?'<u>'+c.hp+'</u>':''}
    ${state(c)?'<mark>'+state(c)+'</mark>':''}</div>`
}
const rules={
  场地:'不能移动或主动攻击。生命降至 0 时，该方落败。',
  常规:'仅能攻击相邻战线。',
  突击:'只能攻击相邻战线。移动后还可攻击一次，先攻击则不能再移动。',
  狙击:'可以跨线攻击，无视守护，不受反击。',
  远程:'可以跨线攻击，仍受守护和反击限制。',
  守护:'保护左右相邻的友方场地和非守护随从。狙击可无视守护。',
  行动:'登场回合不能移动或攻击。之后每个己方回合，移动和攻击共用一次行动。',
  事件:'对指定敌方随从造成 2 点伤害。',
  反制:'下一敌方回合自动取消敌方打出的第一张事件。'
}
function full(c,withNotes=true){
  const special=c.type===eventType||c.type===counter
  const keywords=c.guard?[c.type,'守护']:[c.type]
  const skill=c.text||(special?rules[c.type]:'')
  const stats=[c.skill?'主动 '+c.skill.cost+' 费':'',c.cost!=null?c.cost+' 费':'',c.atk!=null?'攻击 '+c.atk:'',
    c.hp!=null?'生命 '+c.hp:''].filter(Boolean).join('　')
  const face=`<div class="large"><img src="${art[c.name]}"><h2>${safeText(c.name)}</h2>
    <div class="values">${stats}</div>
    <div class="traits">${keywords.map(k=>'<span>'+k+'</span>').join('')}</div>
    ${skill?'<p>'+safeText(skill)+'</p>':''}</div>`
  if(!withNotes)return face
  const notes=special?[]:keywords.map(k=>[k,rules[k]])
  if(c.strategy)notes.push(['攻击策略',c.strategy==='攻击己方玩家'?'本次攻击只能指向自己的场地。':c.strategy==='随机随从'?'可用箭头发起攻击，实际目标从合法敌军中随机选择。':c.strategy==='直接攻击'?'可跨线直攻敌方场地。':'优先选择'+c.strategy+'的合法敌军。'])
  if(!special&&c.type!==field&&!c.bonuses?.登场行动&&!c.skills?.some(line=>line.includes('登场行动'))){
    notes.push(c.type==='突击'?['登场','登场回合不能移动或攻击。']:['行动',rules.行动])
  }
  if(c.type===field)notes.push(['生命上限',c.maximum??99])
  if(c.front_deploy)notes.push(['前线部署','可以从手牌直接部署至中立或己方前线，仍受登场限制。'])
  if(c.bonuses?.场地反击)notes.push(['场地反击','已获得反击能力'])
  if(c.shield)notes.push(['护盾',c.shield])
  if(c.quest)notes.push(['场地任务',c.quest.metric+' '+c.quest.progress+'/'+c.quest.threshold+(c.quest.done?' · 完成':'')])
  if(c.skill)notes.push(['场地技能',c.skill.cost+' 费 · 本回合 '+c.casts+'/'+c.skill.perTurn+(c.skill.limit?' · 本场 '+c.total_casts+'/'+c.skill.limit:'')])
  const modifiers=c.bonuses||{}
  const details=[]
  for(const key of ['持续光环','攻击变化','额外攻击']){
    const n=modifiers[key]
    if(modifiers.冻结攻变&&key!=='额外攻击')continue
    if(n)details.push(key+' '+(n>0?'+':'')+n)
  }
  for(const key of ['移动后攻击','攻击后移动','登场行动','禁攻','冻结攻变','免疫伤害','免疫消灭','免疫','状态免疫','伤害转移']){
    if(modifiers[key])details.push(key)
  }
  if(c.reduce||modifiers.减伤)details.push('减伤 '+((c.reduce||0)+(modifiers.减伤||0)))
  if(details.length)notes.push(['当前效果',details.join(' · ')])
  if(Object.keys(c.statuses||{}).length)notes.push(['状态',Object.entries(c.statuses).map(([k,n])=>k+' × '+n).join(' · ')])
  if(c.silent)notes.push(['沉默','技能已失效'])
  if(c.immune)notes.push(['免疫伤害','不受普通伤害'])
  if(c.indestructible)notes.push(['免疫消灭','无法直接消灭'])
  if(c.armed)notes.push(['已激活','拖回手牌区可撤销激活。'])
  if(line(c)>0&&!enemy(c)&&c.type!==field){
    const legal=matchView?.options?.[c.id]
    const status=liveTable&&legal?[legal.move?'可移动':'',legal.attack?.length?'可攻击':''].filter(Boolean).join(' · '):c.fresh?'新登场':canAct(c)?c.used?'仍可攻击':'可行动':c.used?'已行动':'当前不可行动'
    notes.push(['当前状态',status])
  }
  const help=notes.map(([k,v])=>`<div><dt>${safeText(k)}</dt><dd>${safeText(v)}</dd></div>`).join('')
  return `<div class="reading">${face}${help?'<dl>'+help+'</dl>':''}</div>`
}
function gauge(limit,lit){
  return '<div class="gauge" aria-hidden="true">'+Array.from({length:limit},(_,j)=>'<i class="'+(j<lit?'lit':'')+'"></i>').join('')+'</div>'
}
function render(){
  lanes.forEach((lane,i)=>lane.innerHTML=rows[i].map(card).join(''))
  $('#hand').innerHTML=hand.map(card).join('')
  const enemyCap=matchView?.enemyCap??capacity
  $('#backs').innerHTML='<div class="back">✧</div>'.repeat(matchView?.handCount??5)
  for(const [i,id] of ['#enemy','#self'].entries()){
    const side=i?'我方':'对方'
    const pile=`<button aria-label="${side}弃牌堆 ${discard[i].length}" title="${side}弃牌堆"><svg aria-hidden="true"><use href="#pile"/></svg>${discard[i].length}</button>`
    $(id).innerHTML=i?`<span class="count"><svg aria-hidden="true"><use href="#cards"/></svg>手牌 <b>${hand.length}</b></span>${pile}`
      :`<div class="stat">对方费用上限<b>${enemyCap}</b></div>${gauge(enemyCap,enemyCap)}`
    if(!i)$('#enemyPile').innerHTML=pile
    $(i?'#self button':'#enemyPile button').onclick=()=>panel(side+'弃牌堆',discard[i].map(c=>full(c)).join('')||'暂无弃牌')
  }
  $('#power').innerHTML=`<div class="stat">可用费用<b>${mana}<span> / ${capacity}</span></b></div>${gauge(capacity,mana)}`
  $('#round').innerHTML=finished?'试演结束':`我的回合 <b>${String(turn).padStart(2,'0')}</b>`
  $('#end').disabled=finished||busy
  $('#detail').innerHTML=''
}
let tipTimer
function tip(msg){
  clearTimeout(tipTimer)
  $('#tip').textContent=msg
  tipTimer=setTimeout(()=>$('#tip').textContent='',2900)
}
function protectedByGuard(c){
  return !c.guard && rows[0].some((x,i)=>x.guard && Math.abs(rows[0].indexOf(c)-i)===1)
}
function reason(c,target){
  if(liveTable)return tableReason(c,target)
  if(hand.includes(c)){
    if(c.armed)return target==='refund'?'':'拖回手牌区撤销'
    if(c.cost>mana)return '费用不足'
    if(c.type===counter)return target==='arm'?'':'向上拖出手牌区即可激活'
    if(c.type===eventType)return enemy(target)&&target.type!==field?'':'请指定敌方随从'
    if(target!==2)return '只能部署到己方后线'
    return rows[2].length>=5?'后线已满':''
  }
  if(c.fresh)return '登场回合无法行动'
  if(!canAct(c))return '已行动'
  if(target===1 && mobile(c))return rows[1].length>=5?'前线已满':''
  if(!enemy(target))return '无法移动或攻击此处'
  if(line(c)===2&&!['远程','狙击'].includes(c.type))return '不在攻击范围内'
  return c.type!=='狙击' && protectedByGuard(target)?'目标受到守护':''
}
function record(text,c,action,foe=false,target='',damage=0,back=0){
  if(!liveTable)window.YilaAudio?.cue(action==='事件'?'伤害':action)
  historyRows.push({turn,text,action,foe,name:c.name,image:art[c.name],html:full(c),target,damage,back})
  tip(text)
}
// 记录重绘前的节点与坐标。牌离场后 data-id 会变化，不能用新索引查找旧节点。
function placements(){
  const cards=all()
  return new Map([...document.querySelectorAll('.lane .card')].map(node=>[
    cards[Number(node.dataset.id)],{node,point:BoardFX.center(node)}
  ]))
}
async function rearrange(before,kind,card){
  render()
  const after=placements(),shifts=[]
  for(const [c,{node,point}] of after){
    const old=before.get(c)?.point
    if(old&&c!==card&&Math.abs(old[0]-point[0])>1)shifts.push([node,old])
  }
  if(card||shifts.length)await BoardFX.play(kind,{target:after.get(card)?.node,prior:before.get(card)?.point,shifts},delay)
}
// 亮牌只控制展示层。出发点只取己方可见手牌或整叠敌方卡背的中心。
function revealOrigin(c,foe){
  const node=c.type===field&&rows?[...placements()].find(([v])=>v.id===c.id)?.[1].node:foe?$('#backs'):$('#hand').children[hand?.findIndex(v=>v===c||v.id&&v.id===c.id)]
  return node?BoardFX.center(node):[innerWidth/2,innerHeight*(foe ? .04 : .88)]
}
// 让浏览器按战线的实际宽度排一次空框，横竖混排也只为每张牌分配一个位置。
function slotLayout(row,cards){
  const bounds=row.getBoundingClientRect()
  const probe=document.createElement('div')
  probe.className='lane'
  probe.style.cssText=`position:fixed;visibility:hidden;left:${bounds.left}px;top:${bounds.top}px;width:${bounds.width}px;height:${bounds.height}px`
  for(const c of cards){
    const node=document.createElement('div')
    node.className=c.star===6?'card six':'card'
    probe.append(node)
  }
  document.body.append(probe)
  const slots=[...probe.children].map(node=>node.getBoundingClientRect())
  probe.remove()
  return slots
}
function slotCenter(lane,index,cards){
  const r=slotLayout(lanes[lane],cards)[index]
  return [r.left+r.width/2,r.top+r.height/2]
}
function inserted(row,index,c){
  const next=rows[lanes.indexOf(row)].slice()
  next.splice(index,0,c)
  return next
}
function revealExitTime(){
  if(delay===450||matchMedia('(prefers-reduced-motion: reduce)').matches)return 65
  return delay===1300?225:165
}
function showCard(c,text,origin){
  const box=$('#show')
  box.innerHTML='<strong></strong>'+full(c,false)
  $('#show strong').textContent=text
  const face=$('#show .large')
  const [x,y]=BoardFX.center(face)
  const simple=delay===450||matchMedia('(prefers-reduced-motion: reduce)').matches
  const duration=simple?75:delay===1300?330:245
  box.animate([{opacity:0},{opacity:1}],{duration:duration*.8, easing:'ease-out'})
  face.animate(simple?[{opacity:0},{opacity:1}]:[
    {transform:`translate(${origin[0]-x}px,${origin[1]-y}px) scale(.34) rotate(${origin[1]>y?-6:6}deg)`},
    {transform:'translate(0,0) scale(1.025) rotate(0)',offset:.79},
    {transform:'none'}
  ],{duration,easing:'cubic-bezier(.16,.76,.32,1)'})
  const time=revealExitTime()
  return async destination=>{
    if(!simple){
      const [tx,ty]=destination||[x,y]
      face.animate([{transform:'none'},{transform:`translate(${tx-x}px,${ty-y}px) scale(${destination ? .32 : .84})`}],
        {duration:time,easing:'cubic-bezier(.42,0,.68,.94)',fill:'forwards'})
    }
    const fade=box.animate([{opacity:1},{opacity:1,offset:.25},{opacity:0}],{duration:time})
    // 后台标签页不会持续绘制，不能让演出阻断下一次同步。
    await new Promise(done=>setTimeout(done,time))
    fade.cancel()
    if(face.isConnected)box.replaceChildren()
  }
}
async function reveal(c,text,foe=false,destination){
  record(text,c,c.type===counter?'反制':c.type===eventType?'出牌':'部署',foe)
  const dismiss=showCard(c,text,revealOrigin(c,foe))
  const exit=revealExitTime()
  await Promise.all([
    new Promise(resolve=>setTimeout(resolve,delay-exit)).then(()=>dismiss(destination)),
    c.type===counter?BoardFX.play('反制',{target:$('#show .large')},delay):null
  ])
}
function remove(list,c){list.splice(list.indexOf(c),1)}
async function deaths(){
  const dead=rows.flat().filter(c=>c.type!==field&&c.hp<=0)
  const before=placements()
  if(dead.length)await BoardFX.play('死亡',{nodes:dead.map(c=>before.get(c).node)},delay)
  for(const row of rows){
    for(const c of [...row]){
      if(c.hp>0)continue
      if(c.type===field){c.hp=0;finished=true;record(c.name+' 生命耗尽 · 试演结束',c,'败北',enemy(c),'场地生命耗尽');continue}
      const foe=enemy(c)
      discard[foe?0:1].push(c)
      remove(row,c)
      record(c.name+' 已阵亡',c,'阵亡',foe)
    }
  }
  if(dead.length)await rearrange(before,'补位')
}
async function act(c,target,index){
  if(busy||finished||reason(c,target))return
  busy=true
  const before=placements()
  if(target==='refund'){
    mana=Math.min(12,mana+c.armed)
    delete c.armed
    tip('已撤销激活')
  }else if(target==='arm'){
    mana-=c.cost
    c.armed=c.cost
    tip('已激活 · 拖回手牌区可撤销')
  }else if(hand.includes(c)){
    await reveal(c,'我方打出 · '+c.name,false,target===2?slotCenter(2,index,inserted(lanes[2],index,c)):null)
    mana-=c.cost
    remove(hand,c)
    if(target===2){
      c.fresh=true
      rows[2].splice(index,0,c)
      await rearrange(before,'部署',c)
    }else{
      target.hp-=2
      discard[1].push(c)
      record(c.name+' → '+target.name+' 受到 2 点伤害',c,'事件',false,target.name,2)
      await BoardFX.play('事件',{target:before.get(target).node,amount:2},delay)
    }
  }else if(target===1){
    remove(rows[2],c)
    rows[1].splice(index,0,c)
    c.used='移动'
    record(c.name+' 进入前线',c,'移动',false,'共享前线')
    await rearrange(before,'移动',c)
  }else{
    c.used='攻击'
    target.hp-=c.atk
    const back=c.type==='狙击'?0:target.atk||0
    c.hp-=back
    record(c.name+' 攻击 '+target.name+' · 造成 '+c.atk+' 点伤害'+(back?' · 受到反击 '+back:''),c,'攻击',false,target.name,c.atk,back)
    await BoardFX.play(c.type,{source:before.get(c).node,target:before.get(target).node,amount:c.atk,back},delay)
  }
  await deaths()
  busy=false
  render()
}

// 对手是固定出牌演示，外部没有对局连接。
$('#end').onclick=async()=>{
  if(busy||finished||drag)return
  busy=true
  mana=0
  render()
  $('#round').textContent='对方回合'
  const spell={...unit('猫进歌伊被窝',eventType,1),text:'对敌方场地造成 1 点伤害。'}
  await reveal(spell,'对方打出 · '+spell.name,true)
  const response=hand.find(c=>c.armed)
  if(response){
    delete response.armed
    await reveal(response,'反制触发 · '+response.name)
    remove(hand,response)
    discard[1].push(response)
    record('告解钟声取消了敌方事件',response,'取消',false,spell.name)
  }else{
    const home=rows[2].find(c=>c.type===field)
    home.hp--
    record('敌方事件 → 静谧之森受到 1 点伤害',spell,'事件',true,home.name,1)
    await BoardFX.play('事件',{target:placements().get(home).node,amount:1},delay)
  }
  discard[0].push(spell)
  await deaths()
  for(const c of all()){delete c.used;delete c.fresh}
  if(!finished)mana=capacity=Math.min(8,++turn)
  busy=false
  render()
}
function panel(title,content){
  $('article').innerHTML='<h2>'+title+'</h2>'+content
  $('dialog').showModal()
}
$('#toolMenu').addEventListener('click',e=>{
  if(e.target.closest('button'))$('#toolMenu').hidePopover()
})
$('#tryFx').onclick=()=>{
  if(busy||drag)return
  const types=['常规','突击','远程','狙击','治疗','护盾']
  panel('特效试播','<p>取当前场上的卡作画面示范。不会扣费、行动、改变生命或记入日志。</p><div id="choices">'+
    types.map(t=>'<button>'+t+'</button>').join('')+'<a href="fx/index.html">打开独立试映室　↗</a></div>')
  $('#choices').onclick=async e=>{
    if(e.target.tagName!=='BUTTON'||busy)return
    $('dialog').close()
    const type=e.target.textContent
    const friends=rows[1].concat(rows[2])
    const source=friends.find(c=>c.type===type)||friends.find(c=>c.type!==field)||friends[0]
    const target=['治疗','护盾'].includes(type)?source:rows[0][0]
    const nodes=placements()
    busy=true
    tip('试播 · '+type)
    try{
      window.YilaAudio?.cue(['护盾','治疗','狙击'].includes(type)?type:'攻击')
    const played=await BoardFX.play(type,{source:nodes.get(source).node,target:nodes.get(target).node,preview:true},1300)
      if(!played)tip('试播不可用，请检查 WebGL')
    }finally{busy=false}
  }
}
$('#close').onclick=()=>$('dialog').close()
$('#guide').onclick=()=>panel('试演说明',`
<p>本地固定场景，数值和技能仅用于操作体验。重置可恢复初始局面。敌方回合按脚本打出同一事件，未接入账号、牌库、计时及联机。</p>
<p>悬停或长按查看详情。将随从手牌拖到己方后线，松开时按留白插入。按住场上随从拉出箭头，指向共享前线移动，指向敌方目标攻击。事件拖至敌方随从。</p>
<p>反制牌向上拖出手牌区，在战场松开即可激活。撤销时将已激活的卡拖到手牌区内另一位置。结束回合可观看公开出牌演出。</p>
<p>金色为攻击，红色为生命，蓝色为费用。卡面亮边表示可行动。简洁档保留公开亮牌并跳过附加特效。特效试播可单独体验四种攻击、治疗和护盾。</p>`)
function logEntry(row){
  const destination=row.target?`<span class="direction">→</span><strong>${safeText(row.target)}</strong>`:''
  const result=row.amount!=null?'<div>'+row.action+' +'+row.amount+'</div>':row.damage||row.back?`<div class="loss">伤害 <b>${row.damage}</b>${row.back?`<span>反击 <b>${row.back}</b></span>`:''}</div>`:''
  return `<details class="entry ${row.foe?'opponent':'ally'}">
    <summary><img src="${row.image}" alt=""><span class="who">${row.foe?'对方':'我方'}</span>
    <span class="action">${safeText(row.action)}</span><div class="path"><strong>${safeText(row.name)}</strong>${destination}</div>
    ${result}<span class="expand" aria-hidden="true">⌄</span></summary>${row.html}</details>`
}
$('#log').onclick=()=>{
  const rounds=new Map()
  for(const row of historyRows){
    if(!rounds.has(row.turn))rounds.set(row.turn,[])
    rounds.get(row.turn).push(row)
  }
  const groups=[...rounds].reverse().map(([n,entries])=>
    `<h3>第 ${n} 回合</h3>${entries.map(logEntry).join('')}`).join('')
  panel('战斗日志',`<div class="journal">${groups?
    '<p>最新回合在上，回合内按行动顺序排列。点开记录可看卡面。</p>'+groups:
    '<p>还没有公开行动。出牌、移动和交战后，记录会显示在这里。</p>'}</div>`)
  $('dialog').scrollTop=0
}
$('#speed').onclick=e=>{
  delay=delay===750?1300:delay===1300?450:750
  e.target.textContent=({750:'标准',1300:'完整',450:'简洁'})[delay]+'演出'
}
$('#reset').onclick=()=>{if(!drag)reset()}
const fromNode=node=>node?all()[Number(node.dataset.id)]:null
function inspect(node){
  if(!node.isConnected||!fromNode(node))return
  const box=node.getBoundingClientRect(),detail=$('#detail')
  const left=box.left>innerWidth-box.right
  detail.classList.toggle('left',left)
  detail.innerHTML=full(fromNode(node))
  const {width,height}=detail.getBoundingClientRect()
  const clamp=(n,max)=>Math.max(8,Math.min(n,max-8))
  detail.style.left=clamp(left?box.left-width-12:box.right+12,innerWidth-width)+'px'
  detail.style.top=clamp(box.top+(box.height-height)/2,innerHeight-height)+'px'
}
let hover
document.onpointerover=e=>{
  const node=e.target.closest('.card')
  clearTimeout(hover)
  if(node&&!drag&&!busy&&e.pointerType==='mouse')hover=setTimeout(()=>inspect(node),300)
}
document.onpointerout=()=>{clearTimeout(hover);if(!drag)$('#detail').innerHTML=''}
function centers(lane){
  const left=lane.getBoundingClientRect().left
  return [...lane.children].map(n=>left+n.offsetLeft+n.offsetWidth/2)
}
function highlight(c){
  for(const node of document.querySelectorAll('.card')){
    if(!reason(c,fromNode(node)))node.classList.add('valid')
  }
  if(!reason(c,'refund'))$('#hand').classList.add('valid')
  lanes.forEach((lane,i)=>{
    if(!reason(c,i))lane.classList.add('available')
  })
}
// 以原始卡位计算插入顺序，避免让位动画导致落点跳动。
function space(lane,index){
  if(drag.preview===lane&&drag.slot===index)return
  drag.preview=lane
  drag.slot=index
  const slots=lane?slotLayout(lane,inserted(lane,index,drag.c)):null
  const left=lane?.getBoundingClientRect().left
  lanes.forEach(row=>[...row.children].forEach((node,k)=>{
    if(row!==lane){
      node.style.translate=node.style.scale=''
      return
    }
    const r=slots[k<index?k:k+1]
    const shift=r.left+r.width/2-left-node.offsetLeft-node.offsetWidth/2
    node.style.translate=shift+'px 0'
    node.style.scale=String(r.width/node.offsetWidth)
  }))
}
function aim(x,y,invalid){
  const r=drag.node.getBoundingClientRect()
  const a=r.left+r.width/2,b=r.top+r.height/2
  const dx=x-a,dy=y-b
  const cx=a+dx*.5-dy*.16,cy=b+dy*.5+dx*.16
  const theta=Math.atan2(y-cy,x-cx)
  const scale=Math.min(1.35,Math.max(.65,innerHeight/800),Math.hypot(dx,dy)/50)
  $('#aim').style.color=invalid?'#ff8b89':'#8dfff2'
  $('#curve').setAttribute('d',`M${a} ${b} Q${cx} ${cy} ${x-18*scale*Math.cos(theta)} ${y-18*scale*Math.sin(theta)}`)
  $('#head').setAttribute('transform',`translate(${x} ${y}) rotate(${theta*180/Math.PI}) scale(${scale})`)
}
function hit(x,y){
  document.querySelectorAll('.bad,.focus').forEach(n=>n.classList.remove('bad','focus'))
  const here=document.elementFromPoint(x,y)
  const node=here?.closest('.card')
  const lane=here?.closest('.lane')
  let target,index,mark=node
  if(drag.c.type===counter && !drag.c.armed && here &&
    y<$('footer').getBoundingClientRect().top && y>=$('header').getBoundingClientRect().bottom &&
    !here.closest('button')){
    target='arm'
    mark=null
  }
  else if(here?.closest('#hand')&&drag.c.armed){target='refund';mark=$('#hand')}
  else if(liveTable && (drag.c.type===eventType||drag.c.type===field)){
    target=matchView.options[drag.c.id]?.targets.length?fromNode(node):lane?'cast':null
  }
  else if(liveTable && matchView.options[drag.c.id]?.attack?.includes(fromNode(node)?.id))target=fromNode(node)
  else if(liveTable && lane===lanes[1] && enemy(fromNode(node)))target=fromNode(node)
  else if(lane && lane!==lanes[0]){
    target=lanes.indexOf(lane)
    index=centers(lane).filter(cx=>cx<x).length
    mark=null
  }else target=fromNode(node)
  const error=reason(drag.c,target)
  space(!error && typeof target==='number'?lane:null,index)
  if(drag.arrow)aim(x,y,!!error)
  if(drag.c.type===counter)drag.ghost.classList.toggle('armed',!error && target==='arm')
  mark?.classList.add(error?'bad':'focus')
  tip(error?'⊘ '+error:typeof target==='number'?'插入第 '+(index+1)+' 位':target==='arm'?'松开激活反制':target==='refund'?'松开撤销':'松开执行')
  return {target,index,error}
}
document.onpointerdown=e=>{
  if(drag||busy||e.button!==0)return
  const node=e.target.closest('.card')
  if(!node)return
  clearTimeout(hover)
  $('#detail').innerHTML=''
  const c=fromNode(node)
  node.setPointerCapture(e.pointerId)
  drag={node,c,x:e.clientX,y:e.clientY,id:e.pointerId,timer:setTimeout(()=>inspect(node),420)}
}
document.onpointermove=e=>{
  if(!drag||drag.id!==e.pointerId)return
  const {node,c,x,y}=drag
  if(!drag.ghost&&!drag.arrow){
    if(Math.hypot(x-e.clientX,y-e.clientY)<8)return
    clearTimeout(drag.timer)
    $('#detail').innerHTML=''
    if(enemy(c)||(c.type===field&&(!liveTable||!c.skill))||finished||(liveTable&&!myAction()))return
    highlight(c)
    if(hand.includes(c)){
      drag.ghost=node.cloneNode(true)
      drag.ghost.className='card ghost'
      document.body.append(drag.ghost)
    }else{
      drag.arrow=true
      $('#aim').classList.add('active')
      node.classList.add('source')
    }
  }
  if(drag.ghost){
    drag.ghost.style.left=e.clientX+'px'
    drag.ghost.style.top=e.clientY+'px'
  }
  hit(e.clientX,e.clientY)
}
function release(e){
  if(!drag||(e.pointerId!=null&&drag.id!==e.pointerId))return
  const {c,timer,ghost}=drag
  clearTimeout(timer)
  $('#detail').innerHTML=''
  const dest=(ghost||drag.arrow)&&e.type==='pointerup'?hit(e.clientX,e.clientY):null
  ghost?.remove()
  space(null)
  $('#aim').classList.remove('active')
  drag.node.classList.remove('source')
  lanes.forEach(lane=>lane.classList.remove('available'))
  document.querySelectorAll('.valid,.bad,.focus').forEach(n=>n.classList.remove('valid','bad','focus'))
  drag=null
  if(dest&&!dest.error){
    if(liveTable)tableAct(c,dest.target,dest.index)
    else act(c,dest.target,dest.index)
  }
}
document.onpointerup=document.onpointercancel=window.onblur=release
document.oncontextmenu=e=>{if(e.target.closest('.card'))e.preventDefault()}
if(!liveTable)reset()
