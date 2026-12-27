// 战场表现适配器。只接收 DOM 锚点、已发生的伤害和演出档位。
const BoardFX=(()=>{
  const layer=document.getElementById('effects')
  const palette={常规:'#ffb56a',突击:'#ff7273',远程:'#59e8ff',狙击:'#8acaff',治疗:'#36ff43',护盾:'#60cfff',
    部署:'#ffcb71',移动:'#61f5eb',反制:'#cb8aff',死亡:'#ff8148',事件:'#ffb86b'}
  const reduced=matchMedia('(prefers-reduced-motion: reduce)')
  let stage,stop
  function center(node){
    const r=node.getBoundingClientRect()
    return [r.left+r.width/2,r.top+r.height/2]
  }
  function hold(fx,node){
    const original=node.style.cssText
    fx.cleanup.push(()=>{node.style.cssText=original;YilaVendor.gsap.core.getCache(node).uncache=1})
    return node
  }
  function element(fx,cls){
    const n=document.createElement('div')
    n.className=cls
    layer.append(n)
    fx.cleanup.push(()=>n.remove())
    return n
  }
  function beam(fx,a,b,at,width=4,duration=.23){
    const line=fx.add(new YilaVendor.Graphics(),...a)
    const length=Math.hypot(b[0]-a[0],b[1]-a[1])
    line.rotation=Math.atan2(b[1]-a[1],b[0]-a[0])
    const tint=parseInt(fx.options.tint.slice(1),16)
    for(const [w,alpha] of [[6,.08],[3,.25],[1.5,.75],[.7,1]]){
      line.lineStyle(width*w,w<1?0xffffff:tint,alpha).moveTo(0,0).lineTo(length,0)
    }
    fx.timeline.fromTo(line.scale,{x:0,y:.25},{x:1,y:1,duration:duration*.32},at)
      .to(line,{alpha:0,duration:duration*.68},at+duration*.32)
  }
  function hit(fx,node,point,amount,at){
    hold(fx,node)
    fx.timeline.to(node,{filter:'brightness(1.45) sepia(.4) saturate(2)',duration:.045},at)
      .to(node,{filter:'none',duration:.14},at+.045)
    if(!amount)return
    const text=element(fx,'value')
    text.textContent='−'+amount
    text.style.left=point[0]+'px'
    text.style.top=point[1]+'px'
    fx.timeline.fromTo(text,{opacity:0,scale:.6},{opacity:1,scale:1.35,duration:.08},at)
      .to(text,{y:-innerHeight*.074,scale:1,duration:.34},at+.05)
      .to(text,{opacity:0,duration:.12},at+.29)
  }
  function attack(fx,{source,target,amount,back},kind,u){
    const a=source?center(source):[innerWidth/2,innerHeight*.44]
    const b=center(target)
    let at=.22
    if(kind==='远程'||kind==='事件'){
      fx.halo('circle',...a,220*u,0,.32)
      fx.bolt(a,b,.055,.285,Math.min(78*u,Math.abs(b[0]-a[0])*.25))
      at=.34
    }else if(kind==='狙击'){
      beam(fx,a,b,0,.65,.24)
      fx.halo('circle',...b,202*u,0,.27,{start:1.4})
      beam(fx,a,[b[0]+(b[0]-a[0])*.25,b[1]+(b[1]-a[1])*.25],.16,4*u)
    }else{
      const dash=kind==='突击',dx=b[0]-a[0],dy=b[1]-a[1]
      const p=1-Math.min(.45,78*u/Math.hypot(dx,dy))
      hold(fx,source)
      source.style.zIndex=4
      fx.timeline.to(source,{x:-dx*.06,y:-dy*.06,scale:1.06,duration:.09},0)
        .to(source,{x:dx*p,y:dy*p,rotation:dash?7:0,duration:.13,ease:'power3.in'},.09)
        .to(source,{x:0,y:0,rotation:0,scale:1,duration:.19,ease:'power2.out'},at)
      if(dash){
        beam(fx,a,b,.12,7*u)
        for(const k of [-1,1])beam(fx,[b[0]-86*u,b[1]-k*80*u],[b[0]+86*u,b[1]+k*80*u],at+.032*k,5*u)
      }
    }
    fx.halo('wave',...b,285*u,at,.31)
    fx.halo('flare',...b,365*u,at,.29,{power:1.9})
    fx.burst(...b,at,{life:.39,speed:640*u,count:72})
    fx.shake(at,6*u)
    const board=hold(fx,document.querySelector('main'))
    fx.timeline.to(board,{x:4*u*fx.options.shake,y:-3*u*fx.options.shake,duration:.04},at)
      .to(board,{x:0,y:0,duration:.15,ease:'back.out(3)'},at+.04)
    hit(fx,target,b,amount,at)
    if(back){
      fx.halo('wave',...a,210*u,at,.32,{power:.72})
      hit(fx,source,a,back,at)
    }
  }
  function support(fx,kind,x,y,u){
    if(kind==='治疗'){
      fx.halo('aurora',x,y,309*u,0,.94,{start:.66,power:1.15,monochrome:true})
      fx.halo('flare',x,y,236*u,.12,.65,{power:.84})
      for(let i=0;i<13;i++){
        const angle=i*2.4,dx=Math.sin(angle)*77*u,dy=Math.cos(angle)*86*u
        const spark=fx.add(new YilaVendor.Graphics(),x+dx,y+dy)
        const r=(i%3+3)*u
        spark.beginFill(0x8aff65).drawPolygon([-r,0,-r*.2,-r*.25,0,-r*1.6,r*.2,-r*.25,r,0,r*.2,r*.25,0,r*1.6,-r*.2,r*.25]).endFill()
        const t=i*.025
        fx.timeline.fromTo(spark,{alpha:0},{alpha:1,duration:.1},t)
          .to(spark,{x:x+dx*1.27,y:y+dy*1.25-30*u,duration:.65,ease:'sine.out'},t)
          .to(spark,{alpha:0,duration:.24},t+.41)
      }
    }else{
      fx.halo('wave',x,y,260*u,0,.8,{start:.65})
      const shield=fx.add(new YilaVendor.Graphics(),x,y)
      for(let i=-2;i<=2;i++)for(let j=-2;j<=2;j++){
        const cx=31*i,cy=36*j+18*(i%2)
        if(Math.hypot(cx,cy)>83)continue
        const pts=[]
        for(let k=0;k<6;k++)pts.push((cx+20*Math.cos(k*Math.PI/3))*u,(cy+20*Math.sin(k*Math.PI/3))*u)
        shield.lineStyle(1.6*u,0x9bf4ff,.92).beginFill(0x248bff,.21).drawPolygon(pts).endFill()
      }
      fx.timeline.fromTo(shield.scale,{x:.12,y:.12},{x:1,y:1,duration:.28,ease:'back.out(1.5)'},0)
        .to(shield,{alpha:0,duration:.32},.55)
      beam(fx,[x-61*u,y+58*u],[x+61*u,y-58*u],.22,2*u,.38)
    }
  }
  function behindCards(fx){
    document.body.classList.add('back-fx')
    fx.cleanup.push(()=>document.body.classList.remove('back-fx'))
  }
  function summon(fx,target,x,y){
    const r=target.getBoundingClientRect()
    fx.summon(x,y,Math.hypot(r.width,r.height))
    fx.timeline.fromTo(hold(fx,target),{scale:.68,rotationY:42},{scale:1,rotationY:0,duration:.59,ease:'back.out(1.18)'},0)
  }
  function compose(fx,kind,data){
    const u=innerHeight/720
    const {target,prior,shifts=[]}=data
    for(const [node,old] of shifts){
      const [x,y]=center(node)
      fx.timeline.fromTo(hold(fx,node),{x:old[0]-x,y:old[1]-y},{x:0,y:0,duration:.21},0)
    }
    if(kind==='补位')return
    if(kind==='死亡'){
      for(const node of data.nodes){
        const p=center(node)
        hold(fx,node)
        fx.dissolve(node,0,.57)
        fx.burst(...p,.19,{life:.39,radius:52*u,speed:350*u,count:86})
      }
      return
    }
    // 反制卡从手牌飞入时，以最终排版位置对齐星环和锁链。
    const [x,y]=kind==='反制'?[target.offsetLeft+target.offsetWidth/2,target.offsetTop+target.offsetHeight/2]:center(target)
    if(['部署','移动','治疗'].includes(kind))behindCards(fx)
    if(kind==='治疗'||kind==='护盾')return support(fx,kind,x,y,u)
    if(kind==='反制'){
      const shade=element(fx,'veil')
      fx.timeline.fromTo(shade,{opacity:0},{opacity:1,duration:.16},0).to(shade,{opacity:0,duration:.22},.43)
      fx.halo('circle',x,y,850*u,0,.71,{start:1.35,power:.65})
      const width=target.offsetWidth
      for(const sign of [-1,1]){
        const chain=fx.add(new YilaVendor.Graphics(),x+sign*(width/2+40*u),y)
        chain.rotation=sign*.31+Math.PI/2
        for(let i=-17;i<=17;i++){
          const h=(i%2?5:12)*u
          chain.lineStyle(5*u,0xa456ff,.6).drawRoundedRect((i*26-17)*u,-h/2,34*u,h,5*u)
          chain.lineStyle(1.4*u,0xffdfff).drawRoundedRect((i*26-17)*u,-h/2,34*u,h,5*u)
        }
        fx.timeline.fromTo(chain.scale,{x:0},{x:1,duration:.2},.07).to(chain,{alpha:0,duration:.18},.46)
      }
    }else if(kind==='部署'){
      summon(fx,target,x,y)
    }else if(kind==='移动'){
      const dx=prior[0]-x,dy=prior[1]-y
      const glow=fx.halo('aurora',x,y,287*u,0,.66,{start:.68,power:.81})
      const travel={x:dx,y:dy}
      const arrival={x:0,y:0,duration:.43,ease:'power2.inOut'}
      hold(fx,target).style.zIndex=2
      fx.timeline.fromTo(target,travel,arrival,0)
      fx.timeline.fromTo(glow,{x:prior[0],y:prior[1]},{...arrival,x,y},0)
      fx.burst(x,y,.37,{count:32,life:.34,radius:69*u,speed:165*u})
    }else attack(fx,data,kind,u)
  }
  function play(kind,data,delay){
    stop?.()
    if(delay===450||(!data.preview&&reduced.matches))return Promise.resolve()
    if(typeof StarFX==='undefined')return Promise.resolve(false)
    return new Promise(resolve=>{
      let timeout
      function finish(ok=true){
        if(stop!==finish)return
        stop=null
        clearTimeout(timeout)
        try{stage?.clear()}catch{stage=null}
        resolve(ok)
      }
      stop=finish
      try{
        const w=innerWidth,h=innerHeight
        if(!stage)stage=new StarFX.Stage(layer,w,h)
        else if(stage.renderer.width!==w||stage.renderer.height!==h)stage.renderer.resize(w,h)
        const speed=delay===1300?.78:1
        const tl=stage.play(fx=>compose(fx,kind,data),{tint:palette[kind],speed,density:delay===1300?1:.77,shake:reduced.matches?0:.7},finish)
        timeout=setTimeout(finish,tl.duration()*1000/speed+450)
      }catch(err){
        console.warn('已跳过本次特效',err)
        finish(false)
      }
    })
  }
  window.addEventListener('resize',()=>stop?.())
  return {play,center}
})()
