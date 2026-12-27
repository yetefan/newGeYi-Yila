// Pixi Filter 的实际纹理可能大于绘制区域，先换算成局部坐标。
const StarShaders = {
  // 星云围绕局部原点旋转。细丝与星芒按输出尺寸抗锯齿。
  aurora: `
    precision highp float;
    varying vec2 vTextureCoord;
    uniform highp vec4 inputSize,outputFrame;
    uniform float phase,intensity,monochrome;
    uniform vec3 tone;
    float glint(vec2 d,float width){
      vec2 q=abs(d)/width;
      return exp(-length(q)*5.)+exp(-q.x*42.-q.y*2.7)+exp(-q.y*42.-q.x*4.);
    }
    void main(){
      vec2 p=2.*vTextureCoord*inputSize.xy/outputFrame.zw-1.;
      float t=phase;
      float r=length(p);
      float a=atan(p.y,p.x);
      float px=1.5/outputFrame.x;
      float twist=a+2.6*r-3.1*t;
      vec3 ice=vec3(.19,.62,1.);
      vec3 pearl=mix(tone,vec3(1.),.47);
      vec3 col=vec3(.12,.21,.65)*exp(-9.*abs(r-.47));
      // 数层不同曲率的流光，亮度集中在两端，留出深色空隙。
      for(int i=0;i<5;i++){
        float k=float(i);
        float b=twist+.55*k;
        float crest=.49+.052*k+.085*sin(2.*b)+.025*sin(5.*b+3.*t);
        float d=r-crest;
        float w=pow(.5+.5*cos(2.*b+.8*k),2.);
        float silk=exp(-19.*abs(d))*(.44+.22*sin(135.*d+3.*a+5.*t));
        float thread=exp(-abs(d)/(px+.0013));
        vec3 hue=mix(ice,tone,smoothstep(.15,.95,.5+.5*sin(b+1.3*k)));
        col+=hue*(silk+.8*thread)*w;
      }
      // 弧形星轨与沿轨移动的星芒
      for(int i=0;i<3;i++){
        float k=float(i);
        float angle=1.57+2.0944*k-1.6*t+.26*sin(t*4.+k);
        float radius=.63+.088*k;
        vec2 d=p-radius*vec2(cos(angle),sin(angle));
        float trail=pow(max(0.,cos(a-angle-.36)),4.);
        col+=pearl*trail*(.65*exp(-abs(r-radius)/px)+.17*exp(-abs(r-radius)*46.));
        col+=mix(pearl,vec3(.77,.94,1.),k*.45)*glint(d,.19)*1.8;
      }
      float rays=pow(.5+.5*sin(37.*a+sin(11.*a)*3.+t*4.),8.);
      col+=pearl*rays*exp(-14.*abs(r-.5))*.44;
      col=mix(col,tone*max(col.r,max(col.g,col.b)),monochrome);
      col*=intensity*(1.-smoothstep(.85,1.,r));
      gl_FragColor=vec4(min(col,vec3(1.)),min(1.,max(col.r,max(col.g,col.b))));
    }`,
  halo: `
    varying vec2 vTextureCoord;
    uniform highp vec4 inputSize,outputFrame;
    uniform float phase,kind,intensity;
    uniform vec3 tone;
    const float tau=6.2831853;
    float line(float d,float w){return w/(abs(d)+w);}
    float circle(float r,float at){return line(r-at,0.002);}
    float fold(float a,float n){return mod(a+tau*.5/n,tau/n)-tau*.5/n;}
    void main(){
      vec2 p=2.*vTextureCoord*inputSize.xy/outputFrame.zw-1.;
      float r=length(p);
      float a=atan(p.y,p.x);
      float f=0.;
      if(kind<.5){
        float t=phase*1.6;
        float b=fold(a+t,12.);
        float c=fold(a-t*.7,6.);
        f=circle(r,.87)+.45*circle(r,.84)+.75*circle(r,.68)+.6*circle(r,.48);
        f+=line(fold(a-t*.32,120.),.002)*smoothstep(.75,.77,r)*(1.-smoothstep(.81,.83,r));
        f+=line(r*cos(c)-.59,.002)+line(r*cos(fold(a-t*.7+.523599,6.))-.59,.002);
        vec2 q=vec2(r*cos(b)-.76,r*sin(b));
        f+=line(abs(q.x)+abs(q.y)-.068,.003);
        f+=.9*exp(-length(q)*46.);
        f+=line(r*cos(fold(a+t,3.))-.24,.0016)+line(r*cos(fold(a+t+1.047198,3.))-.24,.0016);
        f+=.14*exp(-abs(r-.76)*9.);
        f+=pow(max(0.,cos(3.*a-phase*17.)),12.)*exp(-abs(r-.87)*32.)*1.8;
      }else if(kind<1.5){
        float d=r-.81+.009*sin(13.*a+phase*6.)+.006*sin(27.*a-phase*5.);
        f=line(d,.008)+.6*line(d+.036,.002)+.5*exp(-abs(d)*13.);
        f*=.76+.24*cos(a*7.+phase*9.);
      }else{
        float ray=pow(max(0.,cos(6.*a+phase)),34.);
        f=(.34+ray)*exp(-r*4.)+1.3*exp(-r*12.);
        f+=.6*exp(-abs(p.y)*140.)*exp(-abs(p.x)*2.5);
      }
      f*=intensity*(1.-smoothstep(.92,1.,r));
      vec3 rgb=tone*f+vec3(max(0.,f-.78)*.65);
      gl_FragColor=vec4(min(rgb,vec3(1.)),clamp(max(rgb.r,max(rgb.g,rgb.b)),0.,1.));
    }`,
  // 本地 file 协议下立绘不能上传到 WebGL 纹理。用 SVG 滤镜处理 DOM 原画的透明度与灼边。
  ash(id,color){
    return `<svg width="0" height="0" style="position:absolute"><defs>
    <filter id="${id}" x="-5%" y="-5%" width="110%" height="110%" color-interpolation-filters="sRGB">
      <feTurbulence type="fractalNoise" baseFrequency=".025 .045" numOctaves="4" seed="23" result="cloud"/>
      <feColorMatrix in="cloud" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  1 0 0 0 0"/>
      <feComponentTransfer result="mask"><feFuncA type="linear" slope="48" intercept="1"/></feComponentTransfer>
      <feComponentTransfer in="cloud" result="edgeNoise"><feFuncR type="identity"/></feComponentTransfer>
      <feColorMatrix in="edgeNoise" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  1 0 0 0 0"/>
      <feComponentTransfer result="edge"><feFuncA type="linear" slope="48" intercept="4"/></feComponentTransfer>
      <feFlood flood-color="${color}" result="fire"/>
      <feComposite in="fire" in2="edge" operator="in" result="rim"/>
      <feComposite in="SourceGraphic" in2="mask" operator="in" result="core"/>
      <feComposite in="core" in2="rim" operator="over" result="burn"/>
      <feComposite in="burn" in2="SourceAlpha" operator="in"/>
    </filter></defs></svg>`
  }
}
