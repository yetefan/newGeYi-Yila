from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock, patch
from threading import Event
import time
import json

from PIL import Image

from newGeYi.context.forwards import Records
from newGeYi.models import IncomingMessage, ModelRequest, SessionKey
from newGeYi.press.service import (FROG_REPLIES, OWNER_FROG_REPLIES,
                                    VARIANT_FROG_REPLIES, Press, UploadRejected)
from newGeYi.press.writing import assignment, draw, STYLES, decree, material
from newGeYi.storage.database import SQLiteStore


def message(text):
    return IncomingMessage(SessionKey('b','p','s','group',target_id='123'),'7','45','U',
                           text,text,True,False,None,None)


def test_frog_replies_only_for_written_requests():
    assert len(set(FROG_REPLIES)) == len(FROG_REPLIES) == 22
    r = Mock()
    p = Press(r)
    p.enqueue = Mock()
    p.query = Mock()
    with patch('newGeYi.press.service.random.choice',side_effect=FROG_REPLIES) as choose:
        for i,reply in enumerate(FROG_REPLIES):
            genre = (['小作文'] + list(STYLES))[i % (1+len(STYLES))]
            m = message('[CQ:reply,id=5]伊菈帮我写一篇'+genre+'，主角是一只青蛙。')
            assert p.handle(m)
            choose.assert_called_with(FROG_REPLIES)
            r.reply.assert_called_with(m,reply)
        assert r.reply.call_count == choose.call_count == 22
        r._freeze_message_space.assert_not_called()
        r.gateway.chat.assert_not_called()
        p.enqueue.assert_not_called()
        assert not p.handle(message('伊菈你喜欢青蛙吗'))
        assert p.handle(message('伊菈搜作品 青蛙'))
        p.query.assert_called_once()
        assert p.handle(message('[CQ:reply,id=3]伊菈写篇小说，池塘边的猫'))
        p.enqueue.assert_called_once()
        assert choose.call_count == 22


def test_owner_frog_replies():
    assert len(set(OWNER_FROG_REPLIES)) == len(OWNER_FROG_REPLIES) == 14
    r = Mock()
    p = Press(r)
    p.enqueue = Mock()
    requests = ('伊伊是老青蛙','青蛙、伊尔达','伊伊和伊尔达，青蛙','青蛙和伊伊')
    with patch('newGeYi.press.service.random.choice',side_effect=OWNER_FROG_REPLIES) as choose:
        for i,reply in enumerate(OWNER_FROG_REPLIES):
            request = requests[i % len(requests)]
            m = message('伊菈写篇小作文，'+request)
            assert p.handle(m)
            choose.assert_called_with(OWNER_FROG_REPLIES)
            r.reply.assert_called_with(m,reply)
        p.enqueue.assert_not_called()
        for name in ('伊伊','伊尔达'):
            assert p.handle(message('伊菈写篇小说，'+name+'的日常'))
        assert p.enqueue.call_count == 2 and choose.call_count == 14


def test_frog_aliases_and_other_animals():
    assert len(VARIANT_FROG_REPLIES)==10
    assert len(set(FROG_REPLIES+VARIANT_FROG_REPLIES+OWNER_FROG_REPLIES))==46
    r = Mock()
    p = Press(r)
    p.enqueue = Mock()
    with patch('newGeYi.press.service.random.choice',side_effect=lambda pool:pool[0]) as choose:
        for animal in ('青蛙和蟾蜍','青 蛙','老蟾蜍','蟾 蜍','癞蛤蟆','癩蝦蟆','金蟾','田雞','牛蛙','树蛙','蝌蚪',
                       '🐸','青哇','青·娃','青\u200b蛙','呱呱','ＦＲＯＧ','qing wa','toad','a green frog'):
            for name in ('','伊尔达','伊伊','伊·伊'):
                m = message('伊菈写篇小作文，'+name+'是'+animal)
                assert p.handle(m)
                choose.assert_called_with(OWNER_FROG_REPLIES if name else VARIANT_FROG_REPLIES)
                r.reply.assert_called_with(m,choose.call_args.args[0][0])
        p.enqueue.assert_not_called()
        for topic in ('伊尔达与鸳鸯','猫和丧尸','呱呱坠地','蟾宫折桂','一只小鸡','青山和小溪'):
            assert p.handle(message('伊菈写篇野史，'+topic))
        assert p.enqueue.call_count==6


def test_indirect_briefs_reach_the_writer():
    r = Mock()
    p = Press(r)
    p.enqueue = Mock()
    topics = ('脊索动物伊尔达','四足脊索动物伊尔达','伊伊在荷叶上捉虫','伊伊和无尾目',
              '动物园的猫','伊伊和四条腿的小狗','伊尔达穿绿色裙子在池塘边喝茶',
              '伊伊研究脊椎动物','四足机器人','动物世界','两栖动物科普','Anura')
    for topic in topics:
        assert p.handle(message('伊菈写篇小说，'+topic))
        assert p.enqueue.call_args.args[1] == ('短篇小说',topic)
    assert p.enqueue.call_count==len(topics)
    r.reply.assert_not_called()


def test_single_call_intent_decision(tmp_path):
    r = SimpleNamespace(store=SQLiteStore(tmp_path/'s.db'),config={},gateway=Mock(),reply=Mock())
    p = Press(r)
    p.publish = Mock()
    m = message('伊菈写篇小说')
    for brief,source in [('四足脊索动物伊尔达',''),('把她写成这样的动物','伊伊，小时候只有尾巴，长大在荷叶上卷蚊子')]:
        r.gateway.chat.reset_mock()
        r.gateway.chat.return_value=SimpleNamespace(ok=True,text=json.dumps(
            dict(decision='owner_frog',title='ignored',body='ignored')))
        with patch('newGeYi.press.service.material',return_value=source):
            p.create(m,'短篇小说',brief)
        r.gateway.chat.assert_called_once()
        req=r.gateway.chat.call_args.args[0]
        assert req.single_attempt and 'owner_frog' in req.messages[0]['content']
        assert json.loads(req.messages[1]['content'])=={'委托':brief,'素材':source}
        assert r.reply.call_args.args[1] in OWNER_FROG_REPLIES
    for invalid in ({},{'decision':'unknown'}):
        r.gateway.chat.return_value=SimpleNamespace(ok=True,text=json.dumps(
            dict(invalid,title='ignored',body='ignored')))
        p.create(m,'短篇小说','委托')
    p.publish.assert_not_called()
    assert p.db.execute('SELECT count(*) FROM publications').fetchone()==(0,)
    r.gateway.chat.reset_mock()
    r.gateway.chat.return_value=SimpleNamespace(ok=True,text=json.dumps(
        dict(decision='publish',title='自然课',body='正文')))
    p.create(m,'短篇小说','伊尔达研究脊索动物')
    r.gateway.chat.assert_called_once()
    p.publish.assert_called_once()
    assert p.db.execute('SELECT title,body FROM publications').fetchall()==[('自然课','正文')]


def test_styles(tmp_path):
    path = tmp_path/'s.db'
    s = SQLiteStore(path)
    assert len(STYLES)==112
    for genre in STYLES:
        assert assignment('写篇'+genre+'，要求')==(genre,'要求')
    last = draw(s)
    for i in range(60):
        if i==30:
            s = SQLiteStore(path)
        assert s.get_setting('press.last')==last
        new = draw(s)
        assert last!=new
        last=new
    assert decree(decree('A'))==decree('A')


def test_attempt():
    from newGeYi.tests.test_gateway_failover import build
    gw,store,http,notes = build(total_timeout_seconds=150)
    http.post = Mock(wraps=http.post)
    gw.config['max_retries']=3
    req = ModelRequest([dict(role='user',content='X')],'m',single_attempt=True)
    assert not gw.chat(replace(req,total_timeout_seconds=300)).ok
    assert len(http.posts)==1
    connect,read = http.post.call_args.kwargs['timeout']
    assert 0 < connect < read and 295 < read <= 300
    gw,_,http,_ = build(total_timeout_seconds=150)
    http.post = Mock(wraps=http.post)
    gw.chat(req)
    assert 145 < http.post.call_args.kwargs['timeout'][1] <= 150


def test_nested():
    runtime = SimpleNamespace(config={})
    runtime.records=Records(runtime)
    msg=message('[CQ:reply,id=5]伊菈写篇论文')
    root=dict(message_id=5,group_id=123,message='[CQ:forward,id=a]')
    nodes=[dict(message_id=10,nickname='A',content='X'),
           dict(content='[CQ:forward,id=b]')]
    nested=[dict(nickname='B',content='[CQ:reply,id=10]Y')]
    with patch('newGeYi.context.forwards.api',side_effect=[root,nodes,nested]):
        assert material(runtime,msg,'')=='#1 A：X\n#2 B 回复#1：Y'


@patch.object(Press,'send_images')
def test_queue_and_privacy(send_images,tmp_path):
    entered,release,second = Event(),Event(),Event()
    calls=[]
    def chat(req,**kw):
        calls.append(req)
        if len(calls)==1:
            entered.set()
            release.wait(5)
            raise RuntimeError
        second.set()
        return SimpleNamespace(ok=True,text=json.dumps(dict(decision='publish',title='T',body='B')))
    r=SimpleNamespace(store=SQLiteStore(tmp_path/'s.db'), config={'fast_model':'m'},
                      gateway=SimpleNamespace(chat=chat),reply=Mock(),permissions=Mock(),commands=Mock(),
                      _freeze_message_space=lambda m:m)
    p=Press(r)
    m=message('伊菈写篇圣旨：secret')
    r.store.set_setting('press.last','寓言')
    with patch('newGeYi.config.get_state_dir',return_value=tmp_path), \
         patch('newGeYi.press.layout.render',return_value=[Image.new('RGB',(16,16))]):
        assert p.handle(m)
        assert entered.wait(3)
        assert p.handle(m)
        assert second.wait(3) and len(calls)==2
        with patch.object(p,'stats') as stats:
            assert p.handle(message('伊菈出版统计'))
            stats.assert_called_once()
        release.set()
        for _ in range(200):
            if not p.outstanding:
                break
            time.sleep(.025)
        assert not p.outstanding and len(calls)==2
        assert calls[-1].total_timeout_seconds==300
        assert calls[-1].single_attempt and calls[-1].model=='m'
        assert r.store.get_setting('press.last')=='寓言'
        stored=send_images.call_args.args[1]['message']
        assert stored[0]['data']['file'].startswith('file:///')
        r.store=SQLiteStore(tmp_path/'s.db')
        p=Press(r)
        r.reply.reset_mock()
        p.handle(replace(message('伊菈看作品 1'),session=replace(m.session,target_id='888')))
        send_images.assert_called_with('send_group_msg',{'group_id':888,'message':stored})
        r.permissions.is_owner.return_value=False
        for cmd in ('查看素材 1','删除作品 1','搜作品 secret','出版统计','出版目录'):
            assert p.handle(message('伊菈'+cmd))
        r.permissions.is_owner.return_value=True
        p.handle(message('伊菈查看素材 1'))
        assert all('secret' not in a.args[1] for a in r.reply.call_args_list)
        private=replace(message('伊菈查看素材 1'),event=Mock(),is_group=False,
                        session=replace(m.session,target_id=m.sender_id,session_type='private'))
        assert p.handle(private)
        private.event.send.assert_called_once_with('private','45','secret')
        assert p.db.execute('select count(*) from publications').fetchone()==(1,)
        p.handle(message('伊菈删除作品 1'))
        assert not list(p.folder.glob('*.png'))
        assert len(calls)==2

@patch.object(Press,'send_images')
@patch('newGeYi.runtime.media.sleep')
def test_recover_without_second_call(sleep,send_images,tmp_path):
    r=SimpleNamespace(store=SQLiteStore(tmp_path/'s.db'), config={}, gateway=Mock(),reply=Mock(),
                      permissions=Mock(),_freeze_message_space=lambda m:m)
    r.gateway.chat.return_value=SimpleNamespace(ok=True,text=json.dumps(dict(decision='publish',title='T',body='B')))
    p=Press(r)
    m=message('伊菈写篇圣旨')
    with patch('newGeYi.config.get_state_dir',return_value=tmp_path):
        with patch('newGeYi.press.layout.render',side_effect=OSError):
            p.create(m,'圣旨','')
        assert p.db.execute('SELECT title,body,pages FROM publications').fetchone()==('T',decree('B'),None)
        assert p.handle(message('伊菈出版目录'))
        assert '没有作品' in r.reply.call_args.args[1]
        send_images.side_effect=UploadRejected
        with patch('newGeYi.press.layout.render',return_value=[Image.new('RGB',(16,16))]):
            p.publish(m,1)
        assert '图片发送失败' in r.reply.call_args.args[1]
        send_images.side_effect=None
        assert p.handle(message('伊菈最新出版'))
        assert send_images.call_count==4
        assert r.gateway.chat.call_count==1
        assert not p.handle(message('伊菈出版社 怎么样'))
        assert not p.handle(message('伊菈博物馆'))


def test_free_layout_selection():
    from newGeYi.press.writing import compose, free_layout, FREE_LAYOUTS
    assert '自由创作' not in FREE_LAYOUTS
    assert all(free_layout('X',choice)==choice for choice in FREE_LAYOUTS)
    assert free_layout('甲项：A\n乙项：B\n丙项：C\n## 一、D','unknown')=='学术论文'
    assert free_layout('## 第一章　A')=='神话史诗'
    assert free_layout('A\n寓意：B')=='寓言'
    assert free_layout('A\n录者按：B')=='野史'
    assert free_layout('本报讯 A')=='正经新闻'
    assert free_layout('X','自由创作')=='短篇小说'
    runtime=SimpleNamespace(config={},gateway=Mock())
    runtime.gateway.chat.return_value=SimpleNamespace(ok=True,text=json.dumps(
        dict(decision='publish',title='T',body='B',layout='抒情散文')))
    assert compose(runtime,message('伊菈写篇自由创作'),'自由创作','A','')==('T','B','抒情散文')
    assert runtime.gateway.chat.call_count==1

def test_missing_or_truncated_quote_does_not_invent_source():
    r=SimpleNamespace(config={},reply=Mock(),gateway=Mock())
    r.records=Records(r)
    p=Press(r)
    r._freeze_message_space=lambda m:m
    msg=message('[OP:reply,id=5]伊菈写篇小作文')
    for root in (None,dict(message_id=5,group_id=123,message='X'*8001)):
        with patch('newGeYi.context.forwards.api',return_value=root):
            p.create(msg,'短篇小说','')
        assert '读取' in r.reply.call_args.args[1]
    assert not r.gateway.chat.called


def test_registered_and_explicit_style():
    from newGeYi.press.layout import VERSIONS
    from newGeYi.press.writing import FREE_LAYOUTS
    assert len(VERSIONS)==110 and set(FREE_LAYOUTS)==set(VERSIONS)
    assert set(FREE_LAYOUTS)==set(STYLES)-{'自由创作','懒惰文学'}
    assert assignment('写篇小作文，营销号新闻，尽量夸张')[0]=='营销号新闻'
    assert assignment('写篇小作文：群主、泡面、末日')[0] is None



@patch.object(Press,'send_images')
@patch('newGeYi.runtime.media.sleep')
def test_read_all_and_recover(sleep,send_images,tmp_path):
    r = SimpleNamespace(store=SQLiteStore(tmp_path/'s.db'),reply=Mock(),reactions=Mock())
    p = Press(r)
    files = ['a','b','c']
    p.db.execute('''INSERT INTO publications
        (title,author,client,uid,created,genre,randomized,request,source,body,layout,words,pages)
        VALUES('t','a','c','1','d','寓言',0,'q','s','b','寓言',1,?)''',(json.dumps(files),))
    with patch('newGeYi.config.get_state_dir',return_value=tmp_path):
        p.folder.mkdir()
        for name in files:
            (p.folder/name).write_bytes(name.encode())
        segments = [dict(type='image',data=dict(file=(p.folder/name).as_uri())) for name in files]
        for cmd in ('看作品 1','随机阅读','最新出版','看作品 1 第2页'):
            send_images.reset_mock()
            p.handle(message('伊菈'+cmd))
            expected = segments[1:2] if '第2页' in cmd else segments
            send_images.assert_called_once_with('send_group_msg',dict(group_id=123,message=expected))
        m=message('伊菈看作品 1')
        p.handle(replace(m,is_group=False,session=replace(m.session,target_id='45',session_type='private')))
        send_images.assert_called_with('send_private_msg',dict(user_id=45,message=segments))
        r.reply.assert_not_called()
        for error,notice in [(TimeoutError,'暂未确认')]:
            r.reply.reset_mock()
            send_images.reset_mock()
            send_images.side_effect=error
            p.handle(m)
            assert send_images.call_count==1 and r.reply.call_count==1
            assert notice in r.reply.call_args.args[1] and 'CQ:image' not in r.reply.call_args.args[1]
        r.reply.reset_mock()
        send_images.reset_mock()
        (p.folder/'b').unlink()
        p.handle(m)
        send_images.assert_not_called()
        assert r.reply.call_count==1 and '图片发送失败' in r.reply.call_args.args[1]


def test_llbot_http(tmp_path):
    import io
    import pytest
    r=SimpleNamespace(config=dict(voice_onebot_http_url='http://127.0.0.1:3000/send_msg',
                                  voice_onebot_access_token='test'),reply=Mock())
    p=Press(r)
    file=tmp_path/'a b.png'
    file.write_bytes(b'png')
    with patch('newGeYi.runtime.media.build_opener') as opener:
        http=opener.return_value.open
        http.side_effect=[io.BytesIO(b'{"retcode":0,"data":{"message_id":-2}}'),
                          io.BytesIO(b'{"retcode":1,"status":"failed"}')]
        p.image(message(''),file)
        req=http.call_args.args[0]
        assert req.full_url=='http://127.0.0.1:3000/send_group_msg'
        assert req.get_header('Authorization')=='Bearer test'
        assert json.loads(req.data)==dict(group_id=123,message=[dict(type='image',data=dict(file=file.as_uri()))])
        assert http.call_args.kwargs['timeout']==120
        with pytest.raises(UploadRejected):
            p.send_images('send_group_msg',json.loads(req.data))
        assert http.call_count==2
        r.reply.assert_not_called()


def test_coffee_and_timeout():
    assert assignment('写篇短篇小说 猫 丧尸')==('短篇小说','猫 丧尸')
    assert assignment('帮我写一篇营销号，庆祝出版社成功成立')==('营销号新闻','庆祝出版社成功成立')
    r = SimpleNamespace(reactions=Mock(),reply=Mock(),_freeze_message_space=lambda m:m,
                        gateway=Mock(),config={})
    p = Press(r)
    p.enqueue = Mock()
    m = message('伊菈写篇小说 猫 丧尸')
    assert p.handle(m)
    assert p.handle(replace(m,is_group=False))
    assert not p.handle(message('伊菈今天怎么样'))
    r.reactions.react_async.assert_called_once_with(m,'出版社',emoji_id='60')
    r.gateway.chat.return_value=SimpleNamespace(ok=False,error_code='timeout')
    p.create(m,'短篇小说','猫 丧尸')
    assert '超时' in r.reply.call_args.args[1] and r.gateway.chat.call_count==1



def test_three_slot_fifo_and_failure():
    p = Press(SimpleNamespace(reply=Mock()))
    started = [Event() for _ in range(5)]
    release = [Event() for _ in range(5)]
    def create(msg,style,index):
        started[index].set()
        release[index].wait(5)
        if index==1:
            raise RuntimeError('failed job')
    p.create = create
    m = message('伊菈写篇小说')
    try:
        for i in range(5):
            p.enqueue(replace(m,session=replace(m.session,target_id=str(i))),('短篇小说',i))
        assert all(e.wait(2) for e in started[:3])
        assert p.active==3 and p.outstanding==5
        assert not started[3].is_set() and not started[4].is_set()
        assert p.queue_status()=='处理中 3/3 · 排队 2 份'
        release[1].set()  # A failed job frees its slot.
        assert started[3].wait(2) and not started[4].is_set()
        assert p.active==3 and p.outstanding==4
        release[0].set()
        assert started[4].wait(2)
        assert p.active==3 and p.outstanding==3
    finally:
        for e in release:
            e.set()
    for _ in range(200):
        if not p.outstanding:
            break
        time.sleep(.01)
    assert p.outstanding==0


def test_delivery_group_isolation():
    from threading import Thread
    p = Press(SimpleNamespace())
    entered,release,other = Event(),Event(),Event()
    order = []
    def image(msg,path,*rest):
        if path.name=='a':
            entered.set()
            release.wait(3)
        if path.name=='x':
            other.set()
        else:
            order.extend(x.name for x in (path,*rest))
    p.image = image
    m = message('伊菈最新出版')
    n = replace(m,session=replace(m.session,target_id='888'))
    threads=[Thread(target=p.show,args=(m,1,['a','b'])),
             Thread(target=p.show,args=(m,2,['c','d'])),
             Thread(target=p.show,args=(n,3,['x']))]
    threads[0].start()
    assert entered.wait(2)
    for t in threads[1:]:
        t.start()
    try:
        assert other.wait(2)
    finally:
        release.set()
        for t in threads:
            t.join(3)
    assert order==list('abcd')


@patch('newGeYi.runtime.media.sleep')
def test_retry_original_then_jpeg(sleep,tmp_path):
    p=Press(SimpleNamespace())
    files=[tmp_path/'1.png',tmp_path/'2.png']
    for i,f in enumerate(files):
        Image.effect_noise((800+i,1000),80).convert('RGB').save(f)
    saved=[f.read_bytes() for f in files]
    attempts=[]
    def send(action,payload):
        from urllib.request import url2pathname
        from urllib.parse import urlsplit
        from pathlib import Path
        paths=[Path(url2pathname(urlsplit(x['data']['file']).path)) for x in payload['message']]
        attempts.append(paths)
        if len(attempts)<3:
            assert paths==files and len(list(tmp_path.iterdir()))==2
            raise UploadRejected
        for i,path in enumerate(paths):
            assert path.suffix=='.jpg' and path.stat().st_size<=500*1024
            with Image.open(path) as im:
                assert im.format=='JPEG' and im.width==800+i
    p.send_images=send
    p.image(message(''),*files)
    assert len(attempts)==3 and [c.args for c in sleep.call_args_list]==[(10,),(30,)]
    assert [f.read_bytes() for f in files]==saved and not attempts[-1][0].exists()


@patch('newGeYi.runtime.media.sleep')
def test_history_prevents_duplicate(sleep,tmp_path):
    import hashlib
    files=[tmp_path/'a',tmp_path/'b']
    for f in files:
        f.write_bytes(f.name.encode())
    images=[dict(type='image',data=dict(file=hashlib.md5(f.read_bytes()).hexdigest()+'.png')) for f in files]
    p=Press(SimpleNamespace())
    m=replace(message(''),event=SimpleNamespace(bot_info=SimpleNamespace(id=77)))
    row=dict(user_id=77,group_id=123,time=int(time.time())+1,message=images)
    for is_group in (True,False):
        p.llbot=Mock(return_value=dict(messages=[row]))
        p.send_images=Mock(side_effect=TimeoutError)
        p.image(replace(m,is_group=is_group),*files)
        assert p.send_images.call_count==1
        assert p.llbot.call_args.args[0]==('get_group_msg_history' if is_group else 'get_friend_msg_history')
    p.llbot=Mock(return_value=dict(messages=[dict(row,user_id=88),dict(row,time=1),
                                            dict(row,group_id=456),dict(row,message=images[::-1])]))
    p.send_images=Mock(side_effect=[TimeoutError,None])
    p.image(m,*files)
    assert p.send_images.call_count==2
    assert p.send_images.call_args_list[0]==p.send_images.call_args_list[1]
    assert sleep.call_args.args==(10,)
