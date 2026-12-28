// 用 Node 在本目录生成可单独分发的离线网页。源站与图片仍然分开维护。
const fs = require('node:fs');
const path = require('node:path');
const {createHash} = require('node:crypto');
const root = path.join(__dirname,'..','伊菈主页');
const read = file => fs.readFileSync(path.join(root,file),'utf8').replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n');
const digest = value => "'sha256-" + createHash('sha256').update(value).digest('base64') + "'";
const body = html => html.match(/<body[^>]*>([\s\S]*?)<\/body>/i)[1];
const sites = ['chat','dice','press','stats','cards','comics'];
const source = read('index.html');
const sheets = { home:read('portal.css'), branch:read('branch.css'), cards:read('cards/theme.css'), edition:read('edition.css') };
const styles = Object.entries(sheets).map(([name,value]) =>
  '<style id="css-'+name+'" media="'+(['home','edition'].includes(name)?'all':'not all')+'">'+value+'</style>').join('\n');
function routeLinks(html, site=''){
  return html.replace(/href="#([\w-]+)"/g,(_,section)=>'href="#'+(site?site+'/':'')+section+'"')
    .replace(/href="(?:\.\.\/)?(\w+)\/index\.html(?:#([\w-]+))?"/g, (_,id,section)=>{
      if (!sites.includes(id)) throw Error('Unknown site '+id);
      return 'href="#'+id+(section?'/'+section:'')+'"';
    })
    .replace(/href="\.\.\/index\.html#([\w-]+)"/g,'href="#$1"')
    .replaceAll('href="../index.html"','href="#top"');
}
// 首页已内嵌的图片由各分站复用，单独出现的插画放在所属模板内。
const art = new Set();
function inlineArt(html) {
  return html.replace(/src="(?:\.\.\/)?art\/(\w+)\.jpg"/g, (_,key)=>{
    const tag='data-art="'+key+'"';
    if(art.has(key)) return tag;
    art.add(key);
    return tag+' src="data:image/jpeg;base64,'+fs.readFileSync(path.join(root,'art',key+'.jpg')).toString('base64')+'"';
  });
}
const main = inlineArt(routeLinks(body(source)));
const pages = sites.map(site => {
  const html = read(site+'/index.html');
  const title = html.match(/<title>([^<]+)<\/title>/)[1];
  const part = inlineArt(routeLinks(body(html),site));
  return '<template data-key="'+site+'" data-title="'+title+'">'+part+'</template>';
}).join('\n');
const js = `
${read('harbor.js')}
function renderBranch(){
${read('press/genres.js')}
${read('branches.js')}
${read('cards/updates.js')}
${read('branch.js')}
}
function renderCards(){
${read('cards/page.js')}
}
const pages = new Map(Array.from(document.querySelectorAll('template'), node=>[node.dataset.key,node]));
const home = [...document.querySelectorAll('body>header,body>main,body>footer')];
const illustrations = new Map();
for(const parent of [document,...Array.from(pages.values(),t=>t.content)]){
  for(const image of parent.querySelectorAll('img[data-art][src]')) illustrations.set(image.dataset.art,image.src);
}
for(const img of document.querySelectorAll('img[data-art]:not([src])')) img.src = illustrations.get(img.dataset.art);
const homeTitle = document.title;
let current = 'home';
function navigate(){
  const [key,section] = location.hash.slice(1).split('/');
  const site = pages.has(key) ? key : 'home';
  const target = site === 'home' ? key || 'top' : section || 'top';
  if(current !== site){
    if(window.detachChapterMenu) {
      window.detachChapterMenu();
      delete window.detachChapterMenu;
    }
    current = site;
    document.getElementById('css-branch').media = site === 'home' ? 'not all' : 'all';
    document.getElementById('css-cards').media = site === 'cards' ? 'all' : 'not all';
    delete document.body.dataset.branch;
    if(site === 'home'){
      document.title = homeTitle;
      document.body.replaceChildren(...home);
    }else{
      const template = pages.get(site);
      document.title = template.dataset.title;
      const page = template.content.cloneNode(true);
      for(const img of page.querySelectorAll('img[data-art]:not([src])')) img.src = illustrations.get(img.dataset.art);
      document.body.replaceChildren(page);
      document.body.dataset.branch = site;
      renderBranch();
      if(site === 'cards') renderCards();
    }
  }
  const element = document.getElementById(target);
  if(element)element.scrollIntoView({behavior:'instant'});
  else window.scrollTo(0,0);
}
addEventListener('hashchange',navigate);
document.addEventListener('click',event=>{
  const link=event.target.closest('a[href^="#"]');
  if(link && link.hash===location.hash && !event.ctrlKey && !event.metaKey && !event.shiftKey){
    event.preventDefault();
    navigate();
  }
});
navigate();
`;
if (/<\/script/i.test(js)) throw Error('Unexpected script tag');
const csp = "default-src 'none'; img-src data:; style-src "+Object.values(sheets).map(digest).join(' ')+
  "; script-src "+digest(js)+"; base-uri 'none'; form-action 'none'";
const output = source.slice(0,source.indexOf('<body'))
  .replace(/http-equiv="Content-Security-Policy" content="[^"]+"/,'http-equiv="Content-Security-Policy" content="'+csp+'"')
  .replace(/\s*<link rel="stylesheet" href="edition.css">/,'')
  .replace(/\s*<script defer src="harbor.js"><\/script>/,'')
  .replace('<link rel="stylesheet" href="portal.css">',()=>styles)
  +'<body id="top">'+main+pages+'<script>'+js+'</script></body></html>';
if (/(src|href)="(?!#|data:)/.test(output)) throw Error('Standalone page contains an external dependency');
fs.writeFileSync(path.join(__dirname,'伊菈总站-双击打开.html'),output,'utf8');
