'use strict'
;(()=>{
  const base=new URL('.',document.currentScript.src)
  const lobby=!!document.getElementById('hall')
  const names=['静音','主菜单','收藏','卡组编辑','匹配等待','普通对战','激烈对战','胜利','失败']
  const levels={music:30,battle:38,ui:20}, buses={}, cache=new Map()
  function save(key,value){try{localStorage.setItem('yila.sound.'+key,value)}catch{}}
  function saved(key){try{return localStorage.getItem('yila.sound.'+key)}catch{return null}}
  for(const key in levels){
    const value=saved(key)
    if(value!==null&&Number.isInteger(+value)&&+value>=0&&+value<=100)levels[key]=+value
  }
  let ctx,noise,playing,request=0,scene=lobby?1:5,custom='',paused=saved('pause')==='1'
  let battleEnded=false,endingPlayed=false,warning='',audition=false
  function unlock(e){
    if(e?.isTrusted){try{sessionStorage.setItem("yila.audioUnlocked","1")}catch{}}
    try{
      if(!ctx){
        const AudioEngine=window.AudioContext||window.webkitAudioContext
        if(!AudioEngine)return
        ctx=new AudioEngine()
        for(const key in levels){
          const bus=buses[key]=ctx.createGain()
          bus.gain.value=levels[key]/100
          bus.connect(ctx.destination)
        }
        noise=ctx.createBuffer(1,ctx.sampleRate,ctx.sampleRate)
        const channel=noise.getChannelData(0)
        for(let i=0;i<channel.length;i++)channel[i]=Math.random()*2-1
        refresh()
      }
      if(ctx.state==='suspended')ctx.resume().catch(()=>{})
    }catch{}
  }
  for(const name of ['pointerdown','touchend','keydown','click'])document.addEventListener(name,unlock,true)
  const target=()=>!scene||paused||!levels.music?null:custom&&!audition&&scene<=6?custom:
    new URL('music/BGM_00'+scene+'_v0'+(scene===5?3:1)+'.mp3',base).href
  function stop(){
    if(!playing)return
    const {src,volume}=playing
    playing=null
    const t=ctx.currentTime
    volume.gain.cancelScheduledValues(t)
    volume.gain.setTargetAtTime(0,t,.065)
    if(src.stop)src.stop(t+.32)
    else setTimeout(()=>src.mediaElement.pause(),330)
  }
  async function refresh(){
    const id=++request,url=target()
    if(!ctx||playing?.url===url&&url)return
    stop()
    if(!url||scene>=7&&endingPlayed&&!audition)return
    const loop=scene<=6
    try{
      let src
      if(url.startsWith('file:')||url.startsWith('blob:')){
        const el=new Audio(url)
        el.loop=loop
        src=ctx.createMediaElementSource(el)
      }else{
        if(!cache.has(url)){
          if(cache.size>=3)cache.delete(cache.keys().next().value)
          cache.set(url,fetch(url).then(r=>{
            if(!r.ok)throw Error()
            return r.arrayBuffer()
          }).then(data=>ctx.decodeAudioData(data)))
        }
        const buffer=await cache.get(url)
        if(id!==request)return
        src=ctx.createBufferSource()
        src.buffer=buffer
        src.loop=loop
      }
      if(id!==request)return
      const volume=ctx.createGain()
      volume.gain.value=0
      volume.gain.linearRampToValueAtTime(1,ctx.currentTime+(loop?.54:.12))
      src.connect(volume).connect(buses.music)
      playing={url,src,volume}
      if(src.start)src.start()
      else await src.mediaElement.play()
      if(id===request){
        if(!loop&&!audition)endingPlayed=true
        warning=''
        status()
      }
    }catch{
      cache.delete(url)
      if(id===request){playing=null;warning='音乐未能加载，其他声音仍可使用';status()}
    }
  }
  function change(n){
    if(n===scene)return
    scene=n
    warning=''
    status()
    refresh()
  }
  // 以公开的已结算生命切换。回升到 15 后才退出紧张段。
  function battle(s,prior,viewer){
    if(s.result){
      if(!battleEnded){
        battleEnded=true
        change(viewer||s.result.winner===null?0:s.result.winner===s.seat?7:8)
      }
    }else{
      battleEnded=false
      const hp=Math.min(...s.rows.flat().filter(c=>c.type==='场地').map(c=>c.hp))
      change(hp<=10||scene===6&&hp<15?6:5)
    }
    if(!prior)return
    if(s.turn!==prior.turn||s.active!==prior.active)cue('换回合')
    const played=new Set()
    for(const e of s.events){
      const k=e.action==='攻击'&&e.card.type==='狙击'?'狙击':e.action
      if(!played.has(k)&&clips[k]&&played.size<4){
        cue(k,played.size*.075)
        played.add(k)
      }
    }
  }
  // 各短声由若干噪声带与衰减泛音组成。频率、时长、强度、起点及波形均可独立替换。
  const clips={
    点击:[[2600,900,.06,.36],[970,850,.065,.09,0,'sine']],
    加入:[[3200,850,.12,.43],[880,1050,.16,.085,.03,'sine']],
    出牌:[[950,3900,.16,.32],[4200,1600,.14,.24,.07]],
    抽牌:[[3700,1800,.13,.22]],
    部署:[[1500,250,.25,.44],[172,68,.23,.23,.04,'sine'],[1280,1280,.43,.045,.08,'sine']],
    移动:[[380,2100,.21,.38],[2200,270,.27,.25,.09]],
    攻击:[[1500,230,.16,.5],[154,54,.22,.33,.06,'sine'],[3900,890,.09,.19,.07]],
    狙击:[[3100,450,.14,.5],[920,280,.22,.095,0,'triangle'],[128,50,.16,.23,.08,'sine']],
    伤害:[[790,170,.19,.5],[105,51,.18,.18,0,'sine']],
    护盾:[[599,594,.58,.135,0,'sine'],[1586,1583,.49,.065,.049,'sine'],[2800,4700,.4,.12]],
    治疗:[[525,534,.56,.11,0,'sine'],[1050,1064,.52,.06,.08,'sine'],[1200,3250,.37,.11]],
    反制:[[2700,420,.31,.4],[852,364,.4,.12,.02,'triangle'],[220,168,.38,.16,0,'sine']],
    阵亡:[[970,90,.63,.36],[182,42,.53,.17,0,'sine'],[4800,790,.45,.12,.1]],
    换回合:[[350,352,.52,.095,0,'sine'],[1052,1054,.31,.047,.03,'sine'],[1600,3700,.19,.12]],
    场地技能:[[430,1290,.34,.083,0,'sine'],[600,3650,.44,.28]],
    疲劳:[[141,58,.38,.2,0,'sine'],[680,140,.44,.27]]
  }
  function cue(key,delay=0){
    const group=key==='点击'||key==='加入'?'ui':'battle'
    if(!ctx||ctx.state!=='running'||!levels[group])return
    try{
      for(const [a,b,len,level,offset=0,wave] of clips[key]||[]){
        const t=ctx.currentTime+delay+offset
        const src=wave?ctx.createOscillator():ctx.createBufferSource(), gain=ctx.createGain()
        const filter=wave?src:ctx.createBiquadFilter()
        if(wave)src.type=wave
        else{src.buffer=noise;filter.type='bandpass';filter.Q.value=1.35;src.connect(filter)}
        filter.frequency.setValueAtTime(a,t)
        filter.frequency.exponentialRampToValueAtTime(b,t+len)
        gain.gain.setValueAtTime(0,t)
        gain.gain.linearRampToValueAtTime(level,t+Math.min(.018,len*.09))
        gain.gain.exponentialRampToValueAtTime(.0001,t+len)
        filter.connect(gain).connect(buses[group])
        src.start(t)
        src.stop(t+len)
      }
    }catch{}
  }
  window.YilaAudio={battle,cue,get scene(){return scene}}
  document.addEventListener('click',e=>{
    if(e.target.closest('.auditions'))return
    if(e.target.closest('button'))cue(e.target.closest('#cards,#stack')?'加入':'点击')
  },true)
  if(lobby){
    const waiting=document.getElementById('waiting')
    const update=e=>{
      if(audition)return
      if(!waiting.hidden&&!document.getElementById('hall').hidden)return change(4)
      if(!e)return change(1)
      if(e.target.closest('#soundPanel,#mix'))return
      change(e.target.closest('#collection')?2:e.target.closest('#editor')?3:1)
    }
    document.getElementById('soundPanel').addEventListener('close',()=>{
      if(audition){audition=false;update();refresh()}
    })
    new MutationObserver(()=>update()).observe(waiting,{attributes:true,attributeFilter:['hidden']})
    for(const event of ['pointerdown','focusin','wheel'])document.addEventListener(event,update,{passive:true})
  }
  function status(){
    const line=document.getElementById('soundStatus')
    if(line)line.textContent=warning||'当前 · '+(custom&&!audition&&scene>0&&scene<=6?'本机音乐':names[scene])+(paused?'（暂停）':'')
  }
  document.getElementById('mix').onclick=()=>{
    if(lobby)document.getElementById('soundPanel').showModal()
    else panel('声音设置','<div id="mixing"></div>')
    const box=document.getElementById('mixing')
    box.replaceChildren()
    for(const [key,name] of Object.entries({music:'背景音乐',battle:'战斗音效',ui:'界面音效'})){
      const label=document.createElement('label')
      label.innerHTML=name+'<input type="range" min="0" max="100" value="'+levels[key]+'"><output>'+levels[key]+'</output>'
      const input=label.querySelector('input')
      input.oninput=()=>{
        const wasOff=!levels[key]
        levels[key]=+input.value
        label.querySelector('output').value=input.value
        if(buses[key])buses[key].gain.value=levels[key]/100
        if(key==='music'&&(wasOff||!levels[key]))refresh()
        save(key,input.value)
      }
      input.onchange=()=>{if(key!=='music')cue(key==='ui'?'点击':'部署')}
      box.append(label)
    }
    const pick=document.createElement('input'),toggle=document.createElement('button'),reset=document.createElement('button'),msg=document.createElement('p')
    msg.id='soundStatus'
    pick.type='file'
    pick.accept='audio/*'
    pick.title='可选本机音乐，仅在当前页面播放，不上传'
    toggle.textContent=paused?'播放':'暂停'
    toggle.onclick=()=>{
      paused=!paused
      save('pause',paused?'1':'0')
      toggle.textContent=paused?'播放':'暂停'
      status()
      refresh()
    }
    function select(file){
      if(audition){audition=false;scene=lobby&&document.getElementById('waiting').hidden?1:4}
      if(custom)URL.revokeObjectURL(custom)
      custom=file?URL.createObjectURL(file):''
      if(!file)pick.value=''
      if(paused)toggle.click()
      else refresh()
      status()
    }
    reset.textContent='恢复场景音乐'
    reset.onclick=()=>select(null)
    pick.onchange=()=>{if(pick.files.length)select(pick.files[0])}
    const local=document.createElement('button')
    local.textContent='本机音乐'
    local.title=pick.title
    local.onclick=()=>pick.click()
    pick.hidden=true
    box.append(msg,pick,toggle,local,reset)
    if(lobby){
      const samples=document.createElement('div')
      samples.className='auditions'
      for(const [title,items] of [['音乐',names.slice(1)],['音效',Object.keys(clips)]]){
        const list=document.createElement('select'),play=document.createElement('button')
        list.setAttribute('aria-label',title+'试听曲目')
        for(const name of items)list.add(new Option(name,name))
        play.textContent='试听'+title
        play.onclick=()=>{
          if(title==='音效'){cue(list.value);return}
          audition=true
          scene=names.indexOf(list.value)
          stop()
          if(paused)toggle.click()
          else refresh()
          status()
        }
        samples.append(list,play)
      }
      box.append(samples)
    }
    status()
  }
  window.addEventListener('pagehide',()=>{if(ctx)ctx.suspend().catch(()=>{})})
  window.addEventListener('pageshow',e=>{if(e.persisted&&ctx)unlock()})
  try{if(navigator.userActivation?.hasBeenActive||sessionStorage.getItem('yila.audioUnlocked'))unlock()}catch{}
})()
