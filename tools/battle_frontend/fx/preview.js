const el=id=>document.getElementById(id)
function report(message){
  el('error').hidden=false
  el('error').textContent='试映中断，请在支持 WebGL 的浏览器中打开。'+message
}
window.addEventListener('error',e=>report(e.message))
const prefs=['speed','density','light','shake','tint']
let index=0,stage,timer
function resize(){
  YilaVendor.gsap.set(el('world'),{scale:el('frame').clientWidth/1280})
}
function replay(){
  clearTimeout(timer)
  const options=Object.fromEntries(prefs.map(k=>[k,k==='tint'?el(k).value:Number(el(k).value)]))
  el('pause').textContent='暂停'
  stage.play(StarSamples[index].build,options,()=>{
    if(el('loop').checked)timer=setTimeout(replay,650)
    el('pause').textContent='已播完'
  })
}
function select(i){
  index=i
  const scene=StarSamples[i]
  el('tint').value=scene.color
  el('name').textContent=scene.name
  el('code').textContent='FX  /  0'+(i+1)
  el('info').textContent=scene.detail+'　调参后自动重播，演示不产生战斗结果。'
  Array.from(el('list').children).forEach((btn,n)=>btn.classList.toggle('active',n===i))
  replay()
}
async function start(){
  if(matchMedia('(prefers-reduced-motion: reduce)').matches){
    el('loop').checked=false
    el('shake').value=0
  }
  stage=new StarFX.Stage(el('world'))
  new ResizeObserver(resize).observe(el('frame'))
  resize()
  const images=['圣光龙神','伊尔达青蛙','附魔蚂蚁','鸽子信使','捕猎之时','告解钟声'].map(name=>{
    const img=new Image()
    img.src='../'+art[name]
    return img
  })
  await Promise.all(images.map(img=>img.decode()))
  StarSamples.forEach((s,i)=>{
    const button=document.createElement('button')
    button.textContent='0'+(i+1)+'　'+s.name
    button.onclick=()=>select(i)
    el('list').append(button)
  })
  el('play').onclick=replay
  el('pause').onclick=()=>{
    const tl=stage.timeline
    if(tl.progress()===1)return replay()
    tl.paused(!tl.paused())
    el('pause').textContent=tl.paused()?'继续':'暂停'
  }
  el('loop').onchange=()=>{
    clearTimeout(timer)
    if(el('loop').checked&&stage.timeline.progress()===1)replay()
  }
  prefs.forEach(k=>el(k).onchange=replay)
  el('restore').onclick=()=>{
    for(const k of prefs)el(k).value=k==='tint'?StarSamples[index].color:1
    replay()
  }
  select(0)
}
start().catch(e=>report(e.message))
