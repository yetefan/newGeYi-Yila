'use strict'
;(()=>{
  const book=el('book'), leaf=el('leaf')
  const labels={desk:'桌面',back:'卡背',avatar:'头像',title:'称号'}
  const tabs={'战斗记录':'history','装扮':'wardrobe','成就':'wardrobe','个人统计':'stats','全服统计':'stats','排行榜':'stats'}
  let current,ticket=0,kind='desk',metric='阵营',rank='wins',version
  const node=(tag,text='',cls='')=>{
    const n=document.createElement(tag)
    n.textContent=text
    n.className=cls
    return n
  }
  function options(keys,value,select){
    const row=node('div','','filters')
    for(const [key,name] of Object.entries(keys)){
      const b=button(name,()=>select(key))
      b.setAttribute('aria-pressed',String(key===value))
      row.append(b)
    }
    return row
  }
  const empty=()=>leaf.append(node('p','还没有对战记录。与好友完成一场约战后，回到这里查看。','vacant'))
  function historyPage(data,page){
    if(!data.records.length)return empty()
    for(const r of data.records){
      const line=node('div','','record')
      const detail=node('div')
      const time=new Date(r.ended*1000).toLocaleString('zh-CN',{hour12:false})
      detail.append(node('b',r.name+'　·　'+r.field),node('p',r.order+'　'+r.turns+' 回合　'+r.reason),
        node('small',time+'　'+r.balance))
      const play=button('▶  回放',()=>{
        if(dirty&&!confirm('进入回放会离开大厅，未保存的卡组草稿将丢失。继续吗？'))return
        sessionStorage.replayScope=el('recordsMode').value
        location.assign('/preview/board/#replay='+encodeURIComponent(r.id))
      })
      line.append(node('strong',r.outcome,'outcome '+r.outcome),detail,play)
      leaf.append(line)
    }
    if(page>0)leaf.append(button('上一页',()=>open(current,{page:page-1})))
    if(data.more)leaf.append(button('下一页',()=>open(current,{page:page+1})))
  }
  function wardrobe(data){
    const {style,items}=data
    function equip(args){open(current,args,'equip')}
    const banner=node('div','','dressing')
    const sky=node('div','','sampleDesk'),back=node('div','✧','back')
    const identity=node('div','','identity'),caption=node('p')
    function preview(name){
      const s={...style,[kind]:name}
      sky.dataset.desk=s.desk
      back.dataset.back=s.back
      identity.replaceChildren(node('span',s.avatar),node('b',s.title))
      caption.textContent=s.desk+'桌面　·　'+s.back+'卡背'
    }
    preview(style[kind])
    banner.append(sky,back,identity,caption)
    leaf.append(banner,options(labels,kind,k=>{kind=k;leaf.replaceChildren();wardrobe(data)}))
    const strip=node('div','','filters')
    for(const item of items.filter(x=>x.kind===kind)){
      const b=button(item.name+(item.owned?'':' · 预览'),()=>{
        preview(item.name)
        if(item.owned)equip({kind,value:item.name})
      })
      b.dataset.item=item.name
      b.onmouseenter=()=>preview(item.name)
      b.onmouseleave=()=>preview(style[kind])
      b.setAttribute('aria-pressed',String(style[kind]===item.name))
      strip.append(b)
    }
    strip.append(button('随机装备',()=>equip({kind,shuffle:true})))
    leaf.append(strip)
    if(kind==='desk'){
      const mode=options({own:'独立显示',random:'随机桌面'},style.random?'random':'own',
        key=>equip({kind:'random',value:key==='random'}))
      leaf.append(mode,node('p','独立显示使用自己的桌面。随机模式在双方装备中抽取一次，双方都选随机时共享结果。'))
    }
    leaf.append(node('small','悬停预览，点击已解锁项直接装备，下局生效。装扮无属性加成。'))
  }
  function achievements(data){
    leaf.append(node('p',portal.live?(data.goals.length?'隐藏成就达成后显示。':'当前没有公开成就。'):'试验成就仅解锁样例装扮，隐藏成就达成后显示。'))
    for(const g of data.goals){
      const row=node('div','','record')
      const desc=node('div'),bar=node('progress')
      bar.max=g.target
      bar.value=Math.min(g.now,g.target)
      desc.append(node('b',g.name),node('p',g.caption),bar)
      row.append(node('strong',g.done?'✦':'✧','outcome'),desc,node('b',g.done?'已解锁':g.now+' / '+g.target))
      leaf.append(row)
    }
  }
  const rate=(n,d)=>d?(100*n/d).toFixed(1)+'%':'—'
  function table(header,rows){
    const t=node('table')
    for(const [i,cells] of [header,...rows].entries()){
      const tr=t.insertRow()
      for(const v of cells)tr.append(node(i?'td':'th',v))
    }
    leaf.append(t)
  }
  function stats(data){
    if(!data.versions.length)return empty()
    const select=node('select')
    select.setAttribute('aria-label','平衡版本')
    for(const v of data.versions)select.add(new Option(v,v))
    select.value=version=data.balance
    select.onchange=()=>{version=select.value;open(current)}
    leaf.append(select)
    function rerender(){leaf.replaceChildren();stats(data)}
    if(current==='排行榜'){
      leaf.append(options({wins:'胜场',rate:'胜率',best:'最高连胜'},rank,k=>{rank=k;rerender()}))
      const rows=data.ranks[rank]||[]
      if(rank==='rate')leaf.append(node('p','当前版本满 20 场方可上榜。试验榜与正式榜分开。'))
      if(!rows.length)return leaf.append(node('p','还没有符合条件的旅者。'))
      return table(['名次','旅者','胜场','胜率','最高连胜'],rows.map((r,i)=>
        [i+1,r.label+(r.label===data.alias?'（我）':''),r.wins,rate(r.wins,r.games),r.best]))
    }
    const mine=current==='个人统计',s=mine?data.mine:data.public
    if(!s.games)return empty()
    const summary=node('div','','totals')
    for(const [label,value] of Object.entries({[mine?'场次':'对局']:mine||data.mode==='人机'?s.games:s.games/2,胜场:s.wins,负场:s.losses,平局:mine||data.mode==='人机'?s.draws:s.draws/2,胜率:rate(s.wins,s.games),连胜:s.streak,最高连胜:s.best})){
      if(value===undefined)continue
      const tile=node('span',label)
      tile.append(node('b',value))
      summary.append(tile)
    }
    leaf.append(summary)
    if(!mine)leaf.append(node('p','按双方出战席位统计，不公开私人卡组和单卡携带明细。'))
    const keys=Object.keys(s.groups)
    if(!keys.includes(metric))metric=keys[0]
    leaf.append(options(Object.fromEntries(keys.map(k=>[k,k])),metric,k=>{metric=k;rerender()}))
    const cards=metric==='卡牌'
    table([metric,'场次',cards?'携带率':'使用率',...(cards?['打出率']:[]),cards?'携带胜率':'胜率'],
      s.groups[metric].sort((a,b)=>b.games-a.games).map(r=>[r.label,r.games,rate(r.games,s.games),
        ...(cards?[rate(r.played,r.games)]:[]),rate(r.wins,r.games)]))
    if(cards)leaf.append(node('small','同名卡每场计一次。打出率按携带该卡的对局中至少打出一次或触发反制的比例计算。'))
  }
  async function open(tab,args={},op=tabs[tab]){
    const id=++ticket
    current=tab
    if(!book.open)book.showModal()
    el('tabs').replaceChildren(options(Object.fromEntries(Object.keys(tabs).map(t=>[t,t])),tab,t=>open(t)))
    el('bookError').textContent=''
    try{
      el('recordsMode').hidden=!['战斗记录','个人统计','全服统计'].includes(tab)
      const scope=el('recordsMode').hidden?'main':el('recordsMode').value
      const data=await call(op,{...args,balance:scope==='main'&&tab==='排行榜'?undefined:version,scope})
      if(id!==ticket)return
      el('scope').textContent=data.mode
      leaf.replaceChildren()
      if(tab==='战斗记录')historyPage(data,args.page||0)
      else if(tab==='装扮')wardrobe(data)
      else if(tab==='成就')achievements(data)
      else stats(data)
      leaf.scrollTop=0
    }catch(e){if(id===ticket)el('bookError').textContent=e.message}
  }
  el('recordsMode').onchange=()=>{version=undefined;open(current)}
  el('archive').onclick=()=>{version=undefined;open('战斗记录')}
  el('shelve').onclick=()=>book.close()
})()
