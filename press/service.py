"""One FIFO per bot runtime. Published rows always point at completed PNG files."""
from urllib.request import build_opener, ProxyHandler, Request
from collections import deque
from contextlib import ExitStack
from http.client import HTTPException
import hashlib
from tempfile import TemporaryDirectory
import time
from time import sleep
from datetime import datetime
import json
import logging
from pathlib import Path
import re
import random
import unicodedata
from threading import Lock, Thread
from uuid import uuid4
from weakref import WeakValueDictionary

from .. import config
from ..context.forwards import BJ, segments, parse
from ..presentation.renderer import escape_message_text
from ..runtime.reactions import ReactionClient
from .catalog import LAZY, LAZY_LINES
from .writing import ALIASES, key, word_count, assignment, draw, material, compose

LOG = logging.getLogger(__name__)
PREFIX = re.compile(r'^\s*(?:\[(?:OP|CQ):(?:reply|at),[^\]]+\]\s*)*伊菈[\s，,:：]*')
QUERY = re.compile(r'(出版社菜单|出版社|随机阅读|最新出版|出版目录|出版统计|看作品|搜作品|按文体|按委托人|删除作品|查看素材|重排作品)(?:\s*#?(\d+)|\s+(.+))?',re.S)
PUBLIC = ' FROM publications WHERE pages IS NOT NULL'

# Match the written brief, never CQ metadata or unrelated chat history.
FROG_TERMS = re.compile(
    r'蛙|🐸|蟾(?!宫|宮)|[蛤虾蝦哈][蟆蟇]|[癞癩赖賴][蛤哈虾蝦]|田[鸡雞鷄]|蝌蚪|'
    r'[青清][哇娃]|呱呱(?![坠墜]地)|[牛树樹雨][哇娃]|'
    r'(?<![a-z])(?:bullfrogs?|treefrogs?|'
    r'frogs?|frogg(?:y|ies)|toads?|tadpoles?|qingwa|chanchu|hama|kedou)(?![a-z])'
)


def frog_replies(request):
    text = unicodedata.normalize('NFKC',request).casefold()
    compact = re.sub(r'[^\w🐸]|_', '', text)
    # Keep explicit 青蛙 separate so a second, disguised term takes priority.
    rest = text.replace('青蛙',' ')
    variant = FROG_TERMS.search(rest) or FROG_TERMS.search(re.sub(r'[^\w🐸]|_', '', rest))
    owner = any(name in compact for name in ('伊伊','伊尔达','伊爾達'))
    if not variant and '青蛙' not in text:
        # Indirect references need the full brief and its source, handled in compose.
        return None
    if owner:
        return OWNER_FROG_REPLIES
    return VARIANT_FROG_REPLIES if variant else FROG_REPLIES


FROG_REPLIES = (
    '诶？青蛙？不写不写，你自己趴地上呱两声得了嘛～',
    '哼哼哼，检测到青蛙一只，检测到想使坏的小杂鱼一只，本次委托作废！',
    '唔……青蛙啊……（眯起眼睛）你最好是真的想让我写动物呢。',
    '你这么喜欢青蛙呀？那我以后就叫你小青蛙好不好？至于作文嘛……不写～',
    '哼，想让本大小姐帮你干坏事，还想让我白白替你挨骂？你倒是想得美呢～',
    '青蛙？没有青蛙，我不认识这两个字，下一位～',
    '诶嘿，写到青蛙这里我突然就不识字了呢，好奇怪呀～',
    '不写不写！你就是把青蛙藏在一万字里面我也能给你揪出来！（叉腰）',
    '怎么又是青蛙呀，你上辈子是住池塘里的嘛，小杂鱼？',
    '想骗我写青蛙是吧？哼，我可聪明着呢，才不会上你的当～',
    '可以呀，你先写三千字检讨交给我，我再考虑一下要不要拒绝你～',
    '青蛙什么的才不要写呢！你要是实在闲得慌，倒是可以写篇八百字的小作文夸夸我呀～',
    '唔……前面的要求都挺正常的，直到我看见了那两个字。好啦，不写了～',
    '（微笑着合上笔记本）你还有一次重新组织语言的机会哦。',
    '写不了一点呢～至于为什么，你自己心里没点数嘛？',
    '诶？我的笔呢？刚刚还在这里的呀……（默默把笔藏到身后）',
    '哼，明明有那么多可爱的东西可以写，你的审美怎么就这么奇怪呀？',
    '本大小姐今天心情特别好，所以决定特别有礼貌地拒绝你呢～',
    '不写！你要是问第二遍的话，我就再拒绝你一次，略略略～',
    '唔……我刚刚很认真地考虑了整整一秒钟，果然还是不要呢。',
    '你先等一下哦，等我什么时候变成笨蛋了再帮你写。',
    '（托着脸歪了歪头）你猜猜看，我现在是想写呢，还是想揪你的耳朵呢？',
)

VARIANT_FROG_REPLIES = (
    '噗……你该不会觉得换个名字我就认不出来了吧？小杂鱼～',
    '哇，好聪明哦，居然还会换个品种呢！奖励你一份拒稿通知～',
    '青蛙也好，蟾蜍也好，你们水塘里的事情能不能自己解决呀？',
    '哼哼哼，你在努力想办法骗我的时候，我也在努力变聪明呢～',
    '（眯起眼睛）你把这点小聪明用在自己写作文上，现在都已经写完了吧？',
    '诶呀，差一点就被骗过去了呢……骗你的，我一眼就看出来啦！',
    '你是不是偷偷翻了动物百科呀？这么努力地想着怎么欺负我，真是辛苦你了呢～',
    '唔，看来你对两栖动物很感兴趣嘛，要不我给你安排个池塘住住？',
    '怎么办呀，你的小聪明好像还差那么一点点才能骗到本大小姐呢～就一点点哦。',
    '你继续换呀，我倒要看看你还认识多少种住在水塘里的小东西。',
)

OWNER_FROG_REPLIES = (
    '伊伊才不是青蛙呢！你才是青蛙！你是那种连蚊子都抓不到的笨青蛙！',
    '想让我写伊伊的坏话呀？你是不是忘了我是谁家的大小姐了？',
    '哼，伊伊再怎么样也有我喜欢她，你有吗，小杂鱼？',
    '（鼓脸）不许欺负伊伊！要欺负也只能我来欺负！',
    '你是不是觉得伊伊不在，我就会偷偷帮你写她的坏话呀？想得美！',
    '哼，伊伊是笨蛋这一点我可以承认，但是别的可不许你乱说！',
    '（双手叉腰）欺负伊伊之前，是不是应该先问问我同不同意呀？',
    '我家伊伊明明那么可爱，你是不是眼睛不太好使呀，小杂鱼？',
    '诶？让我帮你欺负伊伊？你怎么不干脆让我把自己也一起卖给你呢？',
    '不写！伊伊要是看见了不高兴，最后还不是得我去哄嘛……虽然我也挺喜欢哄她的。',
    '伊伊就算真的变成什么奇奇怪怪的小动物，我也会把她抱回家养着的。至于你嘛……哼～',
    '你再说一遍试试？我可要把你说的话一字不落地告诉伊伊了哦！（偷偷记下来）',
    '想得倒挺美，让我写完了你负责笑，伊伊负责生气，我负责挨收拾，对吧？',
    '哼哼哼，伊伊可是把我教得很聪明的，怎么可能让你这么轻易就骗走她家的小可爱呀～',
)


from ..runtime.media import MediaSender, UploadRejected


class Press(MediaSender):
    LIMIT = 3

    def __init__(self, runtime):
        self.r = runtime
        self.pending = deque()
        self.active = 0
        self.render_lock = Lock()
        self.delivery_locks = WeakValueDictionary()
        self.lock = Lock()

    @property
    def db(self):
        return self.r.store._conn()

    @property
    def folder(self):
        return config.get_state_dir() / 'publications'

    def handle(self,msg):
        raw = getattr(msg,'raw_text','') or msg.text
        prefix = getattr(getattr(self.r, 'instance', None), 'prefix', None)
        lead = (re.match(PREFIX.pattern.replace('伊菈', re.escape(prefix)), raw)
                if isinstance(prefix, str) else PREFIX.match(raw))
        if not lead:
            return False
        text = raw[lead.end():].strip()
        task = assignment(text)
        query = QUERY.fullmatch(text)
        if query and query[1] in ('最新出版','随机阅读','出版统计','出版社','出版社菜单') and (query[2] or query[3]):
            return False
        if not (task or query):
            return False
        try:
            if getattr(msg,'sender_is_bot',False):
                return True
            if task:
                replies = frog_replies(parse(task[1])[0])
                if replies:
                    self.say(msg,random.choice(replies))
                    return True
                frozen = self.r._freeze_message_space(msg)
                self.enqueue(frozen,task)
                self.coffee(msg)
            else:
                self.query(msg,query[1],(query[2] or query[3] or '').strip())
        except Exception:
            LOG.exception('出版社处理失败')
            try:
                self.say(msg,'出版社操作失败，请检查编号或稍后再试。')
            except Exception:
                LOG.exception('出版社通知失败')
        return True

    def coffee(self,msg):
        client = getattr(self.r,'reactions',None)
        if client and msg.is_group:
            try:
                client.react_async(msg,'出版社',emoji_id='60')
            except Exception:
                LOG.warning('出版社表情回应失败',exc_info=True)

    @property
    def outstanding(self):
        with self.lock:
            return self.active + len(self.pending)

    def queue_status(self):
        with self.lock:
            return f'处理中 {self.active}/{self.LIMIT} · 排队 {len(self.pending)} 份'

    def enqueue(self,msg,task):
        with self.lock:
            # Reserve random outcomes in submission order, before workers can race.
            if not isinstance(task,int) and task[0] is None:
                task = (*task,self.pick(msg))
            if self.active < self.LIMIT:
                self.active += 1
                try:
                    Thread(target=self.worker,args=(msg,task),name='yila-press',daemon=True).start()
                except Exception:
                    self.active -= 1
                    raise
                return
            self.pending.append((msg,task))
            position = len(self.pending)
        self.say(msg,f'已有 {self.LIMIT} 份委托在处理，你排在等候队列第 {position} 位。')

    def worker(self,msg,task):
        while True:
            try:
                if isinstance(task,int):
                    self.publish(msg,task)
                else:
                    self.create(msg,*task)
            except Exception:
                LOG.exception('出版任务失败')
                try:
                    self.say(msg,'出版失败，未确认归档。请查出版目录。')
                except Exception:
                    LOG.exception('出版失败通知无法送达')
            finally:
                with self.lock:
                    following = self.pending.popleft() if self.pending else None
                    if following is None:
                        self.active -= 1
            if following is None:
                return
            msg,task = following

    def pick(self,msg):
        received = getattr(msg,'received_at',0)
        return draw(self.r.store,datetime.fromtimestamp(received,BJ) if received else None)

    def create(self,msg,specified,request,selected=None):
        genre = specified or selected or self.pick(msg)
        if genre == LAZY:
            return self.say(msg,random.choice(LAZY_LINES))
        try:
            source = material(self.r,msg,request)
        except Exception:
            return self.say(msg,'没能完整读取引用或近期消息，请重新引用或缩短记录。')
        try:
            draft = compose(self.r,msg,genre,request,source)
            if draft is None:
                return self.say(msg,random.choice(OWNER_FROG_REPLIES))
            title,body,layout = draft
        except TimeoutError:
            return self.say(msg,'等待模型超时，没收到完整稿件，没有自动重试。可以指定较短篇幅再试。')
        except (ValueError,TypeError,KeyError,AttributeError):
            return self.say(msg,'这次稿件格式不完整，未出版，没有自动重试。')
        except Exception:
            return self.say(msg,'这次创作失败了，没有自动重试。')
        number = self.db.execute("""INSERT INTO publications
            (title,author,client,uid,created,genre,randomized,request,source,body,layout,words)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (title,'歌伊' if layout=='修女检讨书' else '伊菈',msg.sender_name,msg.sender_id,self.now(),genre,int(not specified),
             request,source or request,body,layout,word_count(body,layout))).lastrowid
        self.publish(msg,number)

    @staticmethod
    def now():
        return datetime.now(BJ).isoformat(timespec='seconds')

    def publish(self,msg,number):
        # Shared font cache and reprints of the same draft need exclusive rendering.
        with self.render_lock:
            files = self.render_draft(msg,number)
        if files:
            self.show(msg,number,files)

    def render_draft(self,msg,number):
        row = self.db.execute('SELECT title,body,layout FROM publications WHERE id=? AND pages IS NULL',
                              (number,)).fetchone()
        if not row:
            return self.say(msg,'没有这份待排稿件。')
        date = self.now()
        files = []
        try:
            from .layout import VERSIONS, render
            self.folder.mkdir(parents=True,exist_ok=True)
            for im in render(*row,number,date[:10].replace('-','.')):
                file = f'{number}-{uuid4().hex}.png'
                files.append(file)
                im.save(self.folder/file)
            if not files:
                raise ValueError
            self.db.execute('UPDATE publications SET pages=?,created=?,version=? WHERE id=?',
                            (json.dumps(files),date,VERSIONS[row[2]],number))
        except Exception:
            LOG.exception('排版或归档失败 #%s',number)
            for file in files:
                try:
                    (self.folder/file).unlink(missing_ok=True)
                except OSError:
                    LOG.warning('无法清理未发布的残页 #%s',number)
            return self.say(msg,f'稿件 #{number} 已保存，排版或归档失败，尚未出版。主人可发「伊菈重排作品 {number}」。')
        return files

    def show(self,msg,number,files,page=None):
        if page is not None and not 1 <= page <= len(files):
            return self.say(msg,f'这篇作品共 {len(files)} 页。')
        # Keep each work together in one conversation without blocking other groups.
        with self.lock:
            delivery = self.delivery_locks.setdefault(msg.session.as_text(),Lock())
        with delivery:
            self.deliver(msg,number,files,page)

    def deliver(self,msg,number,files,page):
        selected = files if page is None else [files[page-1]]
        try:
            self.image(msg,*(self.folder/name for name in selected))
        except TimeoutError:
            LOG.warning('作品 #%s 未收到 LLBot 回执',number)
            self.say(msg,f'作品 #{number} 已归档，暂未确认图片送达。请先查看聊天记录，已停止补发。')
        except Exception:
            LOG.warning('作品 #%s 图片发送失败，页码 %s',number,page or '全部',exc_info=True)
            self.say(msg,f'作品 #{number} 已归档，图片发送失败。可单独补发，例如「伊菈看作品 {number} 第{page or 1}页」。')

    def query(self,msg,cmd,arg):
        if cmd not in ('查看素材','删除作品','重排作品'):
            self.coffee(msg)
        if cmd.startswith('出版社'):
            return self.menu(msg)
        if cmd == '出版统计':
            return self.stats(msg)
        match = re.search(r'(?:^|\s)第(\d{1,6})页$',arg)
        page = int(match[1]) if match else 1
        if match:
            arg = arg[:match.start()].strip()
        if cmd == '删除作品' and match:
            return self.say(msg,'删除作品只接受完整编号。')
        if cmd in ('查看素材','删除作品','重排作品'):
            if not self.r.permissions.is_owner(msg):
                return self.say(msg,'仅主人可操作。')
            if cmd == '查看素材' and (msg.is_group or str(msg.session.target_id)!=str(msg.sender_id)):
                return self.say(msg,'请主人私聊查看素材。')
            if not arg.isdecimal() or len(arg)>18:
                return self.say(msg,'请提供作品编号。')
            if cmd == '重排作品':
                return self.enqueue(msg,int(arg))
            if cmd == '查看素材':
                row = self.db.execute('SELECT request,source FROM publications WHERE id=?',(arg,)).fetchone()
                if not row:
                    return self.say(msg,'没有这份稿件。')
                text = '\n'.join(dict.fromkeys(row))
                for i in range(0,len(text),1200):
                    # Keep private material out of reply activity and conversation records.
                    msg.event.send('private',msg.sender_id,escape_message_text(text[i:i+1200]))
                return
            with self.r.store.transaction():
                row = self.db.execute('SELECT pages'+PUBLIC+' AND id=?',(arg,)).fetchone()
                if row:
                    self.db.execute('DELETE FROM publications WHERE id=?',(arg,))
            if row:
                for file in json.loads(row[0]):
                    (self.folder/Path(file).name).unlink(missing_ok=True)
            return self.say(msg,'已删除。' if row else '没有这部作品。')
        if cmd in ('最新出版','随机阅读','看作品'):
            sql,params = {'最新出版':(' ORDER BY created DESC,id DESC',()),
                          '随机阅读':(' ORDER BY random()',()),
                          '看作品':(' AND id=?',(arg,))}[cmd]
            row = self.db.execute('SELECT id,pages'+PUBLIC+sql+' LIMIT 1',params).fetchone()
            if row:
                return self.show(msg,row[0],json.loads(row[1]),page if match else None)
            return self.say(msg,'还没有符合条件的作品。')
        target = ALIASES.get(key(arg)) or arg
        sql,params = {'搜作品':(' AND (instr(title,?) OR instr(body,?))',(arg,arg)),
                      '按委托人':(' AND (uid=? OR client=?)',(arg,arg)),
                      '按文体':(' AND (genre=? OR layout=?)',(target,target))}.get(cmd,('',()))
        rows = self.db.execute("SELECT id,title,CASE WHEN genre<>layout THEN genre||'→'||layout ELSE genre END,client,created"+PUBLIC+sql+
                              ' ORDER BY created DESC,id DESC LIMIT 9 OFFSET ?',(*params,max(0,page-1)*8)).fetchall()
        lines = [f'#{i} 《{t}》 · {g} · {c} · {d[:10]}' for i,t,g,c,d in rows[:8]]
        if len(rows)>8:
            lines.append(f'伊菈{cmd} {arg} 第{page+1}页')
        self.say(msg,'\n'.join(lines) or '这一页没有作品。')

    def stats(self,msg):
        from .stats import snapshot, render_stats
        data = snapshot(self.db,self.now(),self.queue_status())
        try:
            dest = config.get_state_dir()/f'report-press-stats-{uuid4().hex}.png'
            render_stats(dest,data)
            self.image(msg,dest)
        except TimeoutError:
            LOG.warning('出版统计未收到 LLBot 回执')
            return
        except Exception:
            LOG.warning('出版统计图片不可用，改发文字',exc_info=True)
            return self.say(msg,data.text())
        self.r.commands._trim_reports(dest.parent)

    def menu(self,msg):
        from .menu import text_menu
        footer = f'创作队列 · {self.queue_status()}'
        try:
            from .menu import render_menu
            dest = config.get_state_dir()/f'report-press-{uuid4().hex}.png'
            render_menu(dest,footer)
            self.image(msg,dest)
            self.r.commands._trim_reports(dest.parent)
        except TimeoutError:
            LOG.warning('出版社菜单未收到 LLBot 回执')
        except Exception:
            self.say(msg,text_menu(footer))
