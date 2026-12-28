'use strict';
const key = document.body.dataset.branch;
const info = branches[key];
const q = selector => document.querySelector(selector);
function make(tag, label, cls) {
  const node = document.createElement(tag);
  if (label !== undefined) node.textContent = label;
  if (cls) node.className = cls;
  return node;
}
function fold(parent, title, body) {
  const item = make('details');
  const summary = make('summary');
  summary.append(make('span',title));
  item.append(summary,make('p',body));
  parent.append(item);
}
const statusNode = q('.copy-status');
let noticeTimer;
function notifyCopy(text) {
  statusNode.textContent = text;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(()=> { statusNode.textContent = ''; },2700);
}
function commandRow(text, help) {
  const row = make('div', undefined, 'cmd');
  const example = make('code', text);
  const copy = make('button','复制');
  copy.setAttribute('aria-label','复制示例 '+text);
  copy.addEventListener('click',async () => {
    try {
      await navigator.clipboard.writeText(text);
      notifyCopy('示例已复制，发送前请核对内容。');
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(example);
      notifyCopy('已选中示例，请用系统的复制功能。');
    }
  });
  row.append(example,make('p',help),copy);
  return row;
}
q('#start').append(info.start,make('span','GETTING STARTED'));
for(const line of info.overview) q('#overview').append(make('p', line));
for(const [title,cmd,body] of info.steps) {
  const item = make('li');
  item.append(make('h3',title),make('code',cmd),make('p',body));
  q('.steps').append(item);
}
q('#tip').textContent=info.tip;
const search = q('#commands input');
const list = q('.cmd-list');
const buttons = q('.tabs');
let category = Object.keys(info.groups)[0];
function renderCommands(){
  const term=search.value.trim().toLowerCase();
  list.replaceChildren();
  for(const btn of buttons.children) btn.setAttribute('aria-pressed',String(!term && btn.textContent===category));
  for (const [group,commands] of Object.entries(info.groups)) {
    if (!term && group!==category) continue;
    for(const [cmd,help] of commands){
      if (term && !(group+cmd+help).toLowerCase().includes(term)) continue;
      list.append(commandRow(cmd,help));
    }
  }
  if(!list.children.length)list.append(make('p','没有匹配的指令。试试更短的词，或点上方分类查看。','empty'));
}
for(const label of Object.keys(info.groups)) {
  const btn = make('button',label);
  btn.addEventListener('click',()=> {category=label;search.value='';renderCommands()});
  buttons.append(btn);
}
search.addEventListener('input',renderCommands);
renderCommands();
for(const [title,body] of info.faq)fold(q('#faq'),title,body);
function renderJournal(notes) {
  const notices=q('.notices');
  const filters=q('.filters');
  const count=q('.journal-actions span');
  const expand=q('.journal-actions button');
  const rows=notes.map(note=>{
    const row=make('details');
    row.dataset.type=note.category;
    const heading=make('summary');
    const label=make('span',undefined,'notice-label');
    if(note.date){
      const time=make('time',note.date.replaceAll('-','.'));
      time.dateTime=note.date;
      label.append(time);
    }else{
      label.append(make('span','功能回顾','recap'));
    }
    label.append(make('span',note.category,'topic'));
    const brief=make('span',undefined,'brief');
    const [opening,...paragraphs]=note.paragraphs;
    brief.append(make('strong',note.title),make('span',opening));
    heading.append(label,brief);
    const body=make('div',undefined,'notice-body');
    for (const paragraph of paragraphs) body.append(make('p',paragraph));
    if(note.example){
      const hint=Object.values(info.groups).flat().find(([cmd])=>cmd===note.example);
      body.append(commandRow(note.example,hint?.[1]||'在对应的群里使用，发送前请核对内容。'));
    }
    row.append(heading,body);
    notices.append(row);
    return row;
  });
  let visible=rows;
  function sync(){
    expand.textContent=visible.every(row=>row.open)?'全部收起':'全部展开';
  }
  for(const category of ['全部',...new Set(notes.map(note=>note.category))]){
    const button=action(category,()=>{
      for(const b of filters.children) b.setAttribute('aria-pressed',String(b===button));
      visible=rows.filter(row=>category==='全部'||row.dataset.type===category);
      for(const row of rows) row.hidden=!visible.includes(row);
      count.textContent='共 '+visible.length+' 条';
      sync();
    });
    filters.append(button);
  }
  notices.addEventListener('toggle',sync,true);
  expand.addEventListener('click',()=>{
    const open=visible.some(row=>!row.open);
    for(const row of visible) row.open=open;
    sync();
  });
  filters.firstElementChild.click();
}
renderJournal(key==='cards'?updates:info.notes);
const feature=q('#feature');
const bar=q('.bookmarks');
const menuLinks=[...bar.querySelectorAll('a')];
const sections=menuLinks.map(link=>document.getElementById(link.hash.split('/').pop().replace(/^#/,'')));
function markChapter() {
  const edge=bar.offsetHeight+80;
  const bottom=window.scrollY>0 && Math.ceil(window.scrollY+innerHeight)>=document.documentElement.scrollHeight;
  const last=sections.reduce((active,node,i)=>node && node.getBoundingClientRect().top<=edge ? i:active,0);
  const active=bottom ? menuLinks.length-1:last;
  menuLinks.forEach((link,i)=>{
    if(i===active)link.setAttribute('aria-current','location');
    else link.removeAttribute('aria-current');
  });
}
window.addEventListener('scroll',markChapter,{passive:true});
window.addEventListener('resize',markChapter);
window.detachChapterMenu=()=>{
  window.removeEventListener('scroll',markChapter);
  window.removeEventListener('resize',markChapter);
  clearTimeout(noticeTimer);
};
requestAnimationFrame(markChapter);
function paragraphs(title,body) {
  const block=make('article');
  block.append(make('h3',title),make('p',body));
  return block;
}
function examples(items){
  const grid=make('div',undefined,'examples');
  for(const pair of items)grid.append(paragraphs(...pair));
  feature.append(grid);
}
function tip(text){feature.append(make('p',text,'tip'))}
function action(text,fn){
  const b=make('button',text);
  b.addEventListener('click',fn);
  return b;
}
if(key==='chat') {
  tip('不知道第一句说什么？挑一个情境试试。下面是可以发给伊菈的话，她的回答会随聊天内容变化。');
  feature.append(
    commandRow('伊菈，如果你有一间只开到午夜的书店，会把哪本书放在门口？','给她一个具体场景。她选好书之后，接着问问第一个进店的客人是谁。'),
    commandRow('伊菈，你觉得这段话里，谁最想把最后一块蛋糕留到明天？','在 QQ 里先引用一段可以分享的对话，再发问题。语境就在引用里，不用把记录抄一遍。'),
    commandRow('伊菈，钟楼停在了十二点，窗台上多出一封给明天的信。你想先拆信还是去看钟？','适合在剧情模式里开场。给两个选项，再顺着回答往下写。想收尾时可以发「伊菈剧情模式关」。')
  );
  examples([
    ['记下你的称呼','「叫我」改变伊菈对你的称呼。只想让故事里的角色有个名字，可以在情节里介绍角色，保留自己原来的称呼。'],
    ['回到原来的故事','回顾共同经历时，记得回到同一个会话和篇章。私聊可用时，私聊里的「伊菈剧情回顾」还能查已留下小结的故事。']
  ]);
}
if(key==='dice'){
  tip('第一次带团，可以按下面的顺序记录一幕。先征得团员同意，约好谁能看记录，再指定一位记录人发指令。');
  examples([
    ['开场 · 开始记录','发「.log on 第一幕」，然后用「.log info」确认正在记录。开场交代时间、地点和在场人物，回看时更容易找到线索。'],
    ['中途 · 暂停记录','离开剧情讨论私人事务前，发「.log off」并检查状态。继续时用原来的日志名开启记录，再确认状态。'],
    ['散场 · 留在本地','用「.log stop」结束记录，文件保留在运行骰娘的设备上。把后续取阅方式告诉主持人。'],
    ['分享 · 先确认范围','「.log end」「.log temp」「.log upload」可能尝试上传日志。只打算本地保存时，用「.log stop」即可。']
  ]);
  feature.append(make('h3','读懂一条骰式','minor'));
  feature.append(make('p','在 2d6 里，2 是骰子的数量，6 是每枚骰子的面数。两枚分别掷出 2 和 5，合计就是 7。换成 1d100，就是掷一次百面骰。需要让骰娘同时判断技能是否成功时，再用 .ra。'));
}
if(key==='press'){
  tip('按类别翻阅，也可以搜标准名或趣味名。点作品类型会填入一条委托示例，复制后把题材改成自己的即可。');
  const tools=make('div',undefined,'tools genre-tools');
  const select=make('select');
  const input=make('input');
  select.setAttribute('aria-label','文体类别');
  input.type='search';
  input.placeholder='例如 诗词、奉天承运';
  input.setAttribute('aria-label','搜索文体');
  select.add(new Option('全部类别',''));
  for(const name of new Set(genres.map(row=>row[0]))) select.add(new Option(name,name));
  const count=make('span');
  count.setAttribute('aria-live','polite');
  tools.append(select,input,count);
  const sample=make('div');
  const results=make('div',undefined,'genres');
  function choose(name,topic='关于一封寄给明天的信'){
    sample.replaceChildren(commandRow('伊菈写篇'+name+'，'+topic,'当前选中「'+name+'」。可以复制示例，按自己的想法换个题目。'));
    for(const b of results.children)b.setAttribute('aria-pressed',String(b.dataset.name===name));
  }
  function showGenres(){
    results.replaceChildren();
    results.scrollTop=0;
    const term=input.value.trim().toLowerCase();
    const subset=genres.filter(([cat,fun,name])=>(!select.value||select.value===cat)&&(cat+fun+name).toLowerCase().includes(term));
    count.textContent='找到 '+subset.length+' / '+genres.length+' 种';
    for (const [cat,fun,name] of subset){
      const b=action(name,()=>choose(name));
      b.dataset.name=name;
      b.append(make('small',fun));
      b.title=cat+' · '+name;
      results.append(b);
    }
    if(!subset.length){
      sample.replaceChildren(make('p','没有找到这个文体，试试选择「全部类别」或缩短关键词。','empty'));
      return;
    }
    choose(!term && !select.value?'短篇小说':subset[0][2]);
  }
  select.addEventListener('change',showGenres);
  input.addEventListener('input',showGenres);
  feature.append(tools,sample,results);
  showGenres();
  for (const button of document.querySelectorAll('[data-reading]')) {
    button.addEventListener('click',()=>{
      const name=button.dataset.reading;
      select.value='';
      input.value=name;
      showGenres();
      choose(name,'橘猫睡在了截稿单上');
      const link=menuLinks.find(node=>node.hash.endsWith('feature'));
      link.click();
      sample.querySelector('button').focus({preventScroll:true});
    });
  }
}
if(key==='stats'){
  tip('日报在北京时间 17 点 30 分换期，半小时后发送。试着改一改消息的发送时间，看看它会进入哪一天送达的日报。');
  const panel=make('div',undefined,'sample-panel');
  const label=make('label','消息发送时间');
  const clock=make('input');
  clock.type='time';clock.value='17:40';
  const display=make('output');
  display.setAttribute('aria-live','polite');
  function changeTime(){
    const at=clock.value;
    display.textContent=!at?'请选择时间。':at<'17:30'?'今天 18:00 送达。消息在今天 17:30 结算。':'明天 18:00 送达。消息在明天 17:30 结算。';
  }
  label.append(clock);
  const picks=make('div',undefined,'sample-choices');
  for(const t of ['17:29','17:30','17:40'])picks.append(action(t,()=>{clock.value=t;changeTime()}));
  clock.addEventListener('input',changeTime);
  panel.append(label,picks,display);
  feature.append(panel);
  changeTime();
  examples([
    ['消息榜和字数榜','同一句话分成三条发，消息条数和写在一条里的情况就不同。要区分聊得勤和写得多，可以把两张榜放在一起看。'],
    ['斗图榜和闲人榜','斗图榜看图片数。闲人榜按三项各占本期最高值的比例加权，消息占 50%，字数占 30%，图片占 20%。'],
    ['本期、上期和七天','直接报榜名看本期前五，加「昨日」看上期前五。想知道自己哪天最活跃，把前缀换成「我的」。'],
    ['另一个时间点','虾头榜在中午 12 点换期。它按群单独开启，打开日报不会自动开启虾头榜。']
  ]);
}
if(key==='cards'){
  tip('标准网页卡组共 30 到 40 张，含一张单系列场地。场地决定主阵营，总星数上限是总张数的三倍。');
  const panel=make('div',undefined,'sample-panel');
  const label=make('label','卡组张数');
  const size=make('input');
  size.type='range';size.min='30';size.max='40';size.value='30';
  label.append(size);
  const display=make('output');
  display.setAttribute('aria-live','polite');
  function budget(){
    const n=Number(size.value);
    display.textContent=n+' 张最多 '+(3*n)+' 星。场地开局就位，剩下 '+(n-1)+' 张进入牌库。主阵营至少 15 张。';
  }
  size.addEventListener('input',budget);
  panel.append(label,display);
  feature.append(panel);
  budget();
  examples([
    ['主阵营怎样数到 15 张','一张场地、十二张同系列随从、两张含这个系列的双系列事件，正好十五张。重复卡按实际张数算，每张双系列卡只算一次。'],
    ['同名卡能放几份','一星、二星最多各 4 份，三星、四星最多各 3 份，五星最多 2 份，六星最多 1 份。持有一张即可按上限组入，单卡有更严格限制时按更严格的算。'],
    ['开局和费用','先手拿 4 张，后手拿 5 张，各能换一次。首个己方回合也抽一张。通常从 1 费起步，费用上限自然增长到 8，回合结束不保留余费。'],
    ['战线和操作','场地占一个后线位置，还能站四名随从。五格前线同一时间只能由一方占领。部署拖手牌，移动和攻击从随从拉箭头。预付反制直接把手牌往场上拖。']
  ]);
  feature.append(make('h3','四种随从怎么选','minor'));
  for(const [kind,text] of [
    ['常规','攻击相邻战线，移动和攻击通常共用一次行动。'],
    ['突击','攻击相邻战线，移动后还可以攻击一次。'],
    ['远程','能选全场敌方目标，仍受守护限制，主动攻击会受到正常反击。'],
    ['狙击','能选全场敌方目标，主动攻击无视守护，也不会受到反击。']
  ]){
    const row=make('p',undefined,'unit');
    row.append(make('b',kind),text);
    feature.append(row);
  }
  tip('守护保护同排左右紧邻的非守护友方随从和场地。手牌最多 10 张，预付的反制也占位置。牌库空后继续抽牌会使场地逐次失去 1、2、3……点生命。');
  const guide=make('button','打开四步新手指南 ›','guide-link');
  guide.dataset.guide='';
  feature.append(guide);
}

if (key==='comics') {
  const sheets=[...document.querySelectorAll('.paper-pages img')];
  const selectors=[...document.querySelectorAll('.paper-reader button')];
  const captions=[
    ['一封没有地址的信','海面上只有一束灯光。顺着它往上看，那一粒金色的星星，是一只刚刚离岸的小船。'],
    ['请在月牙旁靠岸','原来有这么多船，比它先到了。码头上那盏灯始终没熄，像在等着你写出下一话。']
  ];
  selectors.forEach((b,i)=>b.addEventListener('click',()=>{
    sheets.forEach((p,j)=>{p.hidden=i!==j;selectors[j].setAttribute('aria-pressed',String(i===j));});
    q('#folio').textContent='0'+(i+1)+'　/　02';
    [q('#sheet-title').textContent,q('#sheet-note').textContent]=captions[i];
  }));
  tip('在这里试写第一句话。只在浏览器里整理投稿指令，复制到群里发送后才会提交。');
  const box=make('div',undefined,'sample-panel script-desk');
  const modes=make('div',undefined,'sample-choices');
  let style='脑洞';
  const page=make('label','正文页数');
  const pages=make('input');
  pages.type='range';pages.min=1;pages.max=20;pages.value=2;
  const count=make('output');
  page.append(pages,count);
  const title=make('label','故事开头','story-label');
  const idea=make('input');
  idea.maxLength=160;
  idea.value='灯塔寄出一艘发光的纸船，月亮变成了港口';
  title.append(idea);
  const preview=make('div',undefined,'script-result');
  function update(){
    [...modes.children].forEach(b=>b.setAttribute('aria-pressed',String(b.textContent===style)));
    count.textContent=pages.value+' 页，另加封面';
    const body=idea.value.trim();
    const cmd='伊菈画漫画 '+style+' '+pages.value+'页'+(body?' '+body:'');
    preview.replaceChildren(commandRow(cmd,'可在 QQ 里附参考图，最多五张。'));
  }
  for(const kind of ['日常','写实','脑洞'])modes.append(action(kind,()=>{style=kind;update()}));
  pages.addEventListener('input',update);idea.addEventListener('input',update);
  box.append(modes,page,title,preview);
  feature.append(box);update();
  examples([
    ['想看下一话','在原群找到作品编号，发「续作 001 雨过天晴」。已经有了结局，也可以从第二天清晨接着讲。'],
    ['想重画同一件事','试试「重制 001 改成喜剧」。两本书会留在不同的编号下，可以并排读。']
  ]);
}
if(key==='cards'){
  const section=q('#shards');
  const calc=make('div',undefined,'sample-panel exchange');
  const selection=make('div',undefined,'coins');
  const answer=make('output');
  answer.setAttribute('aria-live','polite');
  const values=[1,2,4,8,20,50,1];
  const inputs=values.map((value,i)=>{
    const label=make('label',i===6?'已有碎片':(i+1)+'★ × '+value+' 碎片');
    const input=make('input'); input.type='number'; input.min=0;input.max=i===6?9:9999;
    input.value=Number(i===1||i===3);
    label.append(input);selection.append(label);
    input.addEventListener('input',render);
    return input;
  });
  function render(){
    if(inputs.some(el=>!el.validity.valid)){answer.textContent='请填非负整数，已有碎片最多填 9。';return}
    const sum=inputs.reduce((acc,el,i)=>acc+Number(el.value)*values[i],0);
    answer.textContent='共 '+sum+' 片，可换 '+Math.floor(sum/10)+' 次永久抽卡，余 '+(sum%10)+' 片。';
  }
  calc.append(selection,answer,action('清空试算',()=>{inputs.forEach(el=>{el.value=0});render()}));
  section.append(calc);render();
}
