// 只接受表现层坐标、资源与时间，不持有战斗对象。
const StarFX = (() => {
  const {Renderer, Container, Texture, Sprite, Graphics, Filter, BLEND_MODES, Emitter, gsap}=YilaVendor
  const rgb=color=>[1,3,5].map(i=>parseInt(color.slice(i,i+2),16)/255)
  const list=(a,b)=>({list:[{time:0,value:a},{time:1,value:b}]})
  const adapters=new Map()
  let serial=0
  class Stage {
    constructor(surface,width=1280,height=720){
      this.surface=surface
      this.renderer=new Renderer({width,height,antialias:true,backgroundAlpha:0})
      surface.append(this.renderer.view)
      this.root=new Container()
      this.spark=new Graphics().beginFill(0xffffff).drawPolygon([-10,0,-1,-1.7,4,0,-1,1.7]).endFill()
      this.texture=this.renderer.generateTexture(this.spark)
    }
    clear(){
      this.timeline?.kill()
      this.cleanup?.forEach(fn=>fn())
      this.cleanup=[]
      this.root.removeChildren().forEach(obj=>obj.destroy({children:true}))
      gsap.set(this.surface,{x:0,y:0})
      this.renderer.render(this.root)
    }
    destroy(){
      this.clear()
      this.texture.destroy(true)
      this.spark.destroy()
      this.root.destroy()
      this.renderer.destroy(true)
    }
    play(build,options={},onComplete){
      this.clear()
      this.options={tint:'#ffc660',density:1,shake:1,speed:1,light:1,...options}
      this.renderer.view.style.opacity=Math.min(1,this.options.light)
      this.renderer.view.style.filter=this.options.light>1?'brightness('+this.options.light+')':''
      const tl=this.timeline=gsap.timeline({paused:true,onUpdate:()=>this.renderer.render(this.root),onComplete})
      build(this)
      tl.timeScale(this.options.speed).play(0)
      return tl
    }
    add(obj,x,y){
      obj.position.set(x,y)
      obj.blendMode=BLEND_MODES.ADD
      this.root.addChild(obj)
      return obj
    }
    halo(kind,x,y,size,at,duration,{color=this.options.tint,aspect=1,start=.1,power=1,monochrome=false}={}){
      const sprite=this.add(new Sprite(Texture.WHITE),x,y)
      sprite.anchor.set(.5)
      const mode=['circle','wave','flare'].indexOf(kind)
      const filter=new Filter(undefined,kind==='aurora'?StarShaders.aurora:StarShaders.halo,{phase:0,kind:mode,monochrome:Number(monochrome),tone:rgb(color),intensity:0})
      filter.autoFit=false
      filter.blendMode=BLEND_MODES.ADD
      sprite.filters=[filter]
      this.cleanup.push(()=>filter.destroy())
      const u=filter.uniforms
      sprite.visible=false
      this.timeline.set(sprite,{visible:true},at)
        .fromTo(sprite,{width:size*start,height:size*start*aspect},{width:size,height:size*aspect,duration,ease:'power3.out',immediateRender:true},at)
        .to(u,{phase:1,duration,ease:'none'},at)
        .to(u,{intensity:power,duration:duration*.13},at)
        .to(u,{intensity:0,duration:duration*.54,ease:'power2.in'},at+duration*.46)
        .set(sprite,{visible:false},at+duration)
      return sprite
    }
    summon(x,y,diagonal,at=0,duration=1.32){
      this.halo('aurora',x,y,diagonal*2.13,at,duration,{start:.49,power:1.13})
      this.halo('flare',x,y,diagonal*2.6,at+.12*duration,.67*duration,{start:.4,power:1.08,color:'#beeaff'})
      this.burst(x,y,at+.24*duration,{count:85,radius:diagonal*.53,life:duration*.75,speed:diagonal*1.21/duration})
    }
    burst(x,y,at,{count=90,speed=600,life=.75,color=this.options.tint,radius=4,config}={}){
      const n=Math.round(count*this.options.density)
      if(!n)return
      const particles=this.add(new Container(),x,y)
      const emitter=new Emitter(particles,config?{...config,emit:false,autoUpdate:false}:{
        emit:false,autoUpdate:false,frequency:1,lifetime:{min:life*.45,max:life},
        maxParticles:n,particlesPerWave:n,pos:{x:0,y:0},
        behaviors:[
          {type:'alpha',config:{alpha:list(1,0)}},
          {type:'scale',config:{scale:list(1.35,.12),minMult:.3}},
          {type:'color',config:{color:list('ffffff',color.slice(1))}},
          {type:'moveSpeed',config:{speed:list(speed,24),minMult:.22}},
          {type:'rotationStatic',config:{min:0,max:360}},
          {type:'spawnShape',config:{type:'torus',data:{x:0,y:0,radius}}},
          {type:'textureSingle',config:{texture:this.texture}},
          {type:'blendMode',config:{blendMode:'add'}}
        ]
      })
      const clock={time:0}
      let last=0
      this.timeline.call(()=>emitter.emitNow(),[],at)
        .to(clock,{time:life,duration:life,ease:'none',onUpdate:()=>{
          emitter.update(Math.max(0,clock.time-last))
          last=clock.time
        }},at)
      this.cleanup.push(()=>emitter.destroy())
    }
    shake(at,amount=9){
      const strength=amount*this.options.shake
      ;[[-1,.3],[.75,-.6],[-.35,.45],[.2,-.18],[0,0]].forEach(([x,y],i)=>{
        this.timeline.to(this.surface,{x:x*strength,y:y*strength,duration:.044,ease:'sine.inOut'},at+i*.044)
      })
    }
    explode(x,y,at,size=1){
      this.halo('wave',x,y,620*size,at,.52)
      this.halo('wave',x,y,420*size,at+.08,.45,{color:'#ffffff',power:.58})
      this.halo('flare',x,y,760*size,at,.51,{power:2.6})
      this.burst(x,y,at,{speed:980*size,count:150})
      this.shake(at,11*size)
    }
    bolt(from,to,at,duration,bend=120){
      const [x,y]=from, dx=to[0]-x,dy=to[1]-y
      const point=t=>[x+dx*t,y+dy*t-bend*4*t*(1-t)]
      const path=this.add(new Graphics(),0,0)
      const head=this.halo('flare',x,y,340,at,duration,{start:1,power:2.6})
      const clock={t:0}
      const tint=parseInt(this.options.tint.slice(1),16)
      this.timeline.to(clock,{t:1,duration,ease:'power1.in',onUpdate:()=>{
        path.clear()
        head.position.set(...point(clock.t))
        for(let i=0;i<32;i++){
          const t=clock.t-i*.014
          if(t<=0)break
          const a=1-i/32
          for(const [w,c,o] of [[32,tint,.16],[12,tint,.7],[4,0xffffff,1]]){
            path.lineStyle(w*a,c,o*a).moveTo(...point(t)).lineTo(...point(Math.max(0,t-.015)))
          }
        }
      }},at).to(path,{alpha:0,duration:.17},at+duration)
    }
    dissolve(node,at,duration){
      const id='burn'+(++serial)
      const holder=document.createElement('div')
      holder.innerHTML=StarShaders.ash(id,this.options.tint)
      this.surface.append(holder)
      const [core,rim]=holder.querySelectorAll('feFuncA')
      const previous=node.style.filter
      this.timeline.set(node,{filter:'url(#'+id+')'},at)
        .to(core,{attr:{intercept:-48},duration,ease:'sine.inOut'},at)
        .to(rim,{attr:{intercept:-45},duration,ease:'sine.inOut'},at)
        .set(node,{opacity:0},at+duration)
      this.cleanup.push(()=>{holder.remove();node.style.filter=previous})
    }
    resource(type,spec,at=0){
      const mount=adapters.get(type)
      if(!mount)throw Error('未注册资源类型 '+type)
      const release=mount(this,spec,at)
      if(release)this.cleanup.push(release)
    }
  }
  function register(type,mount){adapters.set(type,mount)}
  register('particles',(fx,s,at)=>{fx.burst(s.x,s.y,at,s)})
  register('frames',(fx,{textures,x,y,fps=24,scale=1},at)=>{
    if(!textures.length || !(fps>0))throw Error('序列帧为空或帧率无效')
    const node=fx.add(new Sprite(textures[0]),x,y)
    node.anchor.set(.5)
    node.scale.set(scale)
    node.visible=false
    textures.forEach((tex,i)=>fx.timeline.call(()=>{node.texture=tex;node.visible=true},[],at+i/fps))
    fx.timeline.set(node,{visible:false},at+textures.length/fps)
  })
  register('video',(fx,{video,x=0,y=0,width=1280,duration},at)=>{
    // 使用调用方预加载的透明视频，跟随试映时间轴，暂停时不继续播放。
    const node=video.cloneNode()
    node.muted=true
    node.autoplay=false
    node.style.cssText='position:absolute;pointer-events:none;left:'+x+'px;top:'+y+'px;width:'+width+'px;visibility:hidden'
    fx.surface.append(node)
    const time={t:0}
    fx.timeline.set(node,{visibility:'visible'},at)
      .to(time,{t:duration,duration,ease:'none',onUpdate:()=>{
        if(node.readyState>=1&&!node.seeking)node.currentTime=time.t
      }},at).set(node,{visibility:'hidden'},at+duration)
    return ()=>{node.pause();node.remove()}
  })
  return {Stage,register}
})()
