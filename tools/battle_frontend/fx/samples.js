const StarSamples=(()=>{
  const {gsap,Graphics}=YilaVendor
  function actor(fx,name,x=640,y=360){
    const node=document.createElement('div')
    node.className='actor'
    const img=new Image()
    img.src='../'+art[name]
    const title=document.createElement('strong')
    title.textContent=name
    node.append(img,title)
    document.getElementById('actors').append(node)
    gsap.set(node,{left:x-88,top:y-126})
    fx.cleanup.push(()=>node.remove())
    return node
  }
  function eclipse(fx,at,end){
    const sky=document.getElementById('sky')
    fx.timeline.to(sky,{opacity:.22,duration:.32},at).to(sky,{opacity:1,duration:.55},end)
    fx.cleanup.push(()=>sky.style.opacity='')
  }
  return [
    {name:'星门降临',color:'#ffc456',detail:'星云从卡背展开，流光绕过卡缘后渐隐。',build(fx){
      const dragon=actor(fx,'圣光龙神')
      dragon.style.zIndex=1
      eclipse(fx,0,1.15)
      fx.summon(640,360,Math.hypot(dragon.offsetWidth,dragon.offsetHeight),0,2.1)
      fx.timeline.fromTo(dragon,{scale:.42,rotationY:74},{scale:1,rotationY:0,duration:.72,ease:'back.out(1.18)'},0)
    }},
    {name:'彗星贯击',color:'#4ee6ff',detail:'星核蓄力，弧形弹道命中后扩散两层冲击波。',build(fx){
      const source=actor(fx,'伊尔达青蛙',308,494)
      const target=actor(fx,'附魔蚂蚁',964,240)
      fx.halo('circle',350,434,372,0,.72)
      fx.halo('flare',350,434,490,0,.59,{power:2})
      fx.timeline.to(source,{x:-22,y:15,rotation:-5,duration:.33},0)
        .to(source,{x:0,y:0,rotation:0,duration:.18},.33)
      fx.bolt([350,434],[964,240],.34,.49,156)
      fx.explode(964,240,.83)
      fx.timeline.to(target,{x:21,y:-14,rotation:6,filter:'brightness(3)',duration:.08},.83)
        .to(target,{x:0,y:0,rotation:0,filter:'brightness(1)',duration:.31},.91)
    }},
    {name:'星烬消散',color:'#ff7350',detail:'卡面从不规则的灼边开始溶解，余烬向外散开。',build(fx){
      const card=actor(fx,'鸽子信使')
      gsap.set(card,{scale:1.38})
      fx.halo('wave',640,360,560,.18,.6,{power:.7})
      fx.timeline.to(card,{rotation:3,y:-18,duration:.9},.12)
      fx.dissolve(card,.05,1.57)
      fx.burst(640,360,.59,{radius:112,count:190,speed:390,life:1.15})
      fx.burst(640,360,.84,{radius:90,count:120,speed:270,life:1.12})
      fx.halo('flare',640,360,600,.62,.75,{power:.95})
    }},
    {name:'月蚀封印',color:'#c48afe',detail:'全屏星环压暗桌面，反制翻面，交叉封印收束。',build(fx){
      const event=actor(fx,'捕猎之时')
      const seal=actor(fx,'告解钟声',640,360)
      seal.style.zIndex=1
      eclipse(fx,0,1.58)
      fx.timeline.to(event,{scale:.87,x:176,rotation:8,duration:.37},.13)
        .fromTo(seal,{opacity:0,x:-170,rotationY:90},{opacity:1,x:-154,rotationY:0,scale:1.17,duration:.32},.25)
      fx.halo('circle',640,360,1120,0,1.93,{start:1.4,power:.54})
      fx.halo('circle',812,360,478,.39,1.19,{start:1.6})
      for(const sign of [-1,1]){
        const chain=fx.add(new Graphics(),816,360)
        chain.rotation=sign*.63
        const hue=parseInt(fx.options.tint.slice(1),16)
        for(let i=-25;i<=25;i++){
          const h=i%2?7:17
          chain.lineStyle(9,hue,.36).drawRoundedRect(i*35-23,-h/2,46,h,7)
          chain.lineStyle(2,0xffffee,.92).drawRoundedRect(i*35-23,-h/2,46,h,7)
        }
        fx.timeline.fromTo(chain.scale,{x:0,y:0},{x:1,y:1,duration:.21,ease:'power2.out'},.63+sign*.055)
          .to(chain,{alpha:0,duration:.29},1.06)
      }
      fx.shake(.82)
      fx.halo('flare',814,360,710,.76,.53,{power:1.6})
      fx.dissolve(event,.78,.85)
      fx.burst(812,360,1.16,{radius:68,count:128})
      fx.timeline.to(seal,{y:150,opacity:0,duration:.32},1.57)
    }}
  ]
})()
