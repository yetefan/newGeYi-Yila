# 星轨试映室

直接用支持 WebGL 的浏览器打开 index.html。首屏自动播放，点击四个标题切换，取消循环可单次观察。速度、粒子数量、辉光、震动和主色在修改后重播，还原按钮恢复当前样例预设。偏好减少动态效果的设备首次加载时关闭循环及震动。参数仅在当前页面使用。

## 接入边界

- vendor/runtime.js 暴露 YilaVendor。依次加载 shaders.js 和 effects.js 获得 StarFX。samples.js 只定义样例与临时卡面，preview.js 只负责界面。公共层不引用 demo.js、网络、账号、胜负或战斗状态。
- new StarFX.Stage(surface,1280,720) 在专用 HTML 容器追加透明画布。容器应定位并由调用方按比例缩放。stage.play(build,options,onComplete) 接受同步编排函数，返回 GSAP 时间轴，单位秒。坐标用画布像素，原点在左上角。重复播放会清理前一段。切换页面可调用 stage.destroy()。一个 Stage 同时播放一段，重叠效果写入同一编排。
- build(fx) 内使用 fx.halo('circle'|'wave'|'flare',x,y,size,at,duration,options)、fx.burst(x,y,at,options)、fx.bolt([x,y],[x,y],at,duration,bend)、fx.explode(x,y,at,size)、fx.shake(at,amount)、fx.dissolve(domNode,at,duration)。溶解节点应为表现副本，结尾透明。参考 samples.js 中的时间点。瞬时粒子从头重播时重新采样，不支持回拖复现。
- 将来仅允许上层把已获授权的可见事件转换为表现参数。特效结束、跳过、失败均不应改变服务端判定或计时。试映用卡面不替代正式出牌展示。

## 替换资源

事先在调用层加载可信素材，再在 build 内调用下列适配器。贴图由调用方持有并负责最终卸载。外部纹理建议走同源资源服务或本地文件选择器创建的 Blob URL。

~~~js
fx.resource('frames', {textures, x:640, y:360, fps:24, scale:1}, 0)
fx.resource('video', {video, x:0, y:0, width:1280, duration:1.2}, 0)
fx.resource('particles', {config, x:640, y:360, life:1.5}, 0)
~~~

- textures 为有序 Pixi Texture 数组。video 为含有效 src 的 HTMLVideoElement。透明度取决于浏览器与编码，当前使用时间轴定位视频帧，适合短素材，需拿实际导出文件测拖影与解码。config 为 @pixi/particle-emitter V3 配置，使用单次发射，life 要覆盖最大粒子寿命。
- StarFX.register(type,(fx,spec,at)=>dispose) 注册或替换资源适配器，返回清理函数。可从 Effekseer 或 Niagara 导出帧序列或透明视频，原生工程文件需要另做适配。没有引入游戏引擎运行时。

## 离线依赖

PixiJS 7.4.3 和 @pixi/particle-emitter 5.0.10 的许可证位于 vendor。GSAP 3.13.0 使用 [GSAP Standard License](https://gsap.com/standard-license)。构建工具 esbuild 0.25.12 不随页面加载。在隔离构建目录安装以上固定版本并复制 vendor/entry.js 后，用 esbuild entry.js --bundle --minify --global-name=YilaVendor --legal-comments=inline --outfile=runtime.js 重建，再只替换 vendor/runtime.js。无需在正式插件目录安装依赖。
