from datetime import datetime, timezone, timedelta
from unittest.mock import Mock, patch
import json
import pytest

from newGeYi.press.catalog import ROWS, NORMAL, LAZY, LAZY_LINES, FREE, THURSDAY, GROUPS
from newGeYi.press.menu import Directory, text_menu
from newGeYi.press.writing import assignment, clean, compose, draw, rules_for
from newGeYi.press.service import Press
from newGeYi.storage.database import SQLiteStore


def test_directory_and_aliases():
    cats = [g for row in Directory.rows for g in row]
    assert len(cats)==len(set(cats))==len(GROUPS)==12 and set(cats)==set(GROUPS)
    assert len(ROWS)==112 and len(set(NORMAL))==110
    menu=text_menu('创作队列')
    for _,nick,g,length,_ in ROWS:
        assert nick in menu and g in menu
        for label in (nick,g,nick.replace('！','').replace('，','').replace('、','')):
            assert assignment('写篇'+label+'：雨夜')==(g,'雨夜')
        if g in NORMAL:
            assert length in rules_for(g)
            assert rules_for(g) in rules_for(FREE)
    assert '歌伊' in rules_for('修女检讨书')


def test_thursday_and_random_persist(tmp_path):
    p=tmp_path/'test.db'
    s=SQLiteStore(p)
    midnight=datetime(2026,12,16,16,tzinfo=timezone.utc)
    with patch('newGeYi.press.writing.secrets.choice',return_value=THURSDAY) as choice:
        assert draw(s,midnight-timedelta(seconds=1))==THURSDAY
        assert len(choice.call_args.args[0])==112
        assert draw(s,midnight)==THURSDAY and choice.call_count==1
    s.close()
    s=SQLiteStore(p)
    with patch('newGeYi.press.writing.secrets.choice',return_value=LAZY) as choice:
        assert draw(s,midnight)==LAZY
        assert THURSDAY not in choice.call_args.args[0]
    with patch('newGeYi.press.writing.secrets.choice',return_value=FREE) as choice:
        assert draw(s,midnight)==FREE
        assert LAZY not in choice.call_args.args[0]
        assert draw(s,midnight+timedelta(days=7))==THURSDAY
        choice.assert_called_once()
    s.close()


def test_lazy_does_not_read_or_publish():
    assert len(set(LAZY_LINES))==len(LAZY_LINES)==30
    r=Mock()
    p=Press(r)
    p.say=Mock()
    m=Mock(received_at=0)
    with patch('newGeYi.press.service.material') as material, patch('newGeYi.press.service.draw',return_value=LAZY) as pick:
        p.create(m,LAZY,'')
        pick.assert_not_called()
        p.create(m,None,'')
        pick.assert_called_once()
        material.assert_not_called()
    assert p.say.call_count==2 and all(c.args[1] in LAZY_LINES for c in p.say.call_args_list)
    assert not r.mock_calls


@pytest.mark.parametrize('layout',['剧本',FREE,LAZY,None])
def test_free_selection_single_call(layout):
    r=Mock()
    r.gateway.chat.return_value=Mock(ok=True,text=json.dumps(dict(
        decision='publish',title='雨夜',body='第一幕\n门开了。',layout=layout)))
    if layout=='剧本':
        assert compose(r,Mock(),FREE,'','')[-1]==layout
    else:
        with pytest.raises(ValueError):
            compose(r,Mock(),FREE,'','')
    r.gateway.chat.assert_called_once()


def test_no_meta_disclaimer():
    for line in ['本文纯属虚构。','以上内容仅供娱乐。','本次军事行动并未真实发生。','以上人物、组织及数据均为创作设定。','本报告不代表真实研究成果。','本档案不属于真实医疗诊断文书。']:
        assert clean('样本量有限。'+line+'证据不足。')=='样本量有限。证据不足。'


def test_statistics_snapshot_and_empty(tmp_path):
    from newGeYi.press.stats import snapshot,render_stats
    from PIL import Image
    store=SQLiteStore(tmp_path/'s.db')
    db=store._conn()
    now='2026-12-20T01:00:00+08:00'
    data=snapshot(db,now,'处理中 3/3 · 排队 2 份')
    assert data.total==data.clients==data.words==0
    render_stats(tmp_path/'stats.png',data)
    with Image.open(tmp_path/'stats.png') as im:
        im.verify()
    db.executemany("""INSERT INTO publications
        (title,author,client,uid,created,genre,randomized,request,source,body,layout,words,pages)
        VALUES('t','a','c',?,?,?,0,'private','private','b','圣旨',30,?)""",
        [('1',now,FREE,'[]'),('1','2026-12-14','圣旨','[]'),
         ('2','2026-12-13','圣旨','[]'),('3',now,FREE,None)])
    data=snapshot(db,now,'处理中 3/3 · 排队 2 份')
    assert (data.total,data.clients,data.free,data.words)==(3,2,1,90)
    assert data.counts=={'圣旨':3} and sum(data.days.values())==2
    assert data.days['2026-12-20']==1 and len(data.days)==7
    assert 'private' not in data.text()
    store.close()


def test_all_shortcuts_and_longest_match():
    from newGeYi.press.writing import ALIASES, key
    from newGeYi.press.catalog import SHORT_NAMES
    assert set(SHORT_NAMES)=={g for _,_,g,_,_ in ROWS}
    for genre,labels in SHORT_NAMES.items():
        for label in labels.split():
            assert ALIASES[key(label)]==genre
            selected,brief=assignment('写篇'+label+'：雨夜')
            assert selected==genre and brief.endswith('雨夜'),label
    assert assignment('写篇小说大纲，主角开餐厅')==('小说大纲','主角开餐厅')
    assert assignment('写首绝句，写雨夜')==('古典诗词','按绝句写，写雨夜')


def test_restaurant_aliases_and_topics():
    for phrase in ('写篇67餐厅','来个六七餐厅的小作文','帮我写一篇６７ 餐厅',
                   '用67餐厅的风格写一篇小作文','写个「67餐厅」','请写篇六十七餐厅'):
        assert assignment(phrase+'：ＡＢＣ')==('67餐厅文学','ＡＢＣ')
    for phrase in ('写篇小作文，文体：67餐厅','写篇小作文，写成六七餐厅风格',
                   '写篇小作文，67餐厅，主题是夜班','写篇关于猫的67餐厅'):
        assert assignment(phrase)[0]=='67餐厅文学'
    assert assignment('写篇关于67餐厅的小说')==('短篇小说','关于67餐厅')
    assert assignment('写篇小说，主角在67餐厅上班')[0]=='短篇小说'
    assert assignment('写篇小作文，主角在67餐厅上班')[0] is None
    assert assignment('写篇小作文，不要用67餐厅')[0] is None
    assert assignment('写篇小作文，67字左右')[0] is None
    assert assignment('今晚去67餐厅吗') is None
    assert assignment('写信号处理程序') is None


def test_restaurant_route_no_random():
    from newGeYi.tests.test_press import message
    r=Mock()
    r._freeze_message_space.side_effect=lambda m:m
    p=Press(r)
    p.enqueue=Mock()
    m=message('伊菈帮我写一篇67餐厅，主题是深夜')
    assert p.handle(m)
    p.enqueue.assert_called_once_with(m,('67餐厅文学','主题是深夜'))

