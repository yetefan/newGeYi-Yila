import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from PIL import Image, ImageDraw

from newGeYi.press.catalog import NAMES
from newGeYi.press.layout import render, VERSIONS
from newGeYi.press.school_text import units
from newGeYi.press.service import Press
from newGeYi.press.writing import word_count, validate_length
from newGeYi.storage.database import SQLiteStore
from newGeYi.tests.test_press import message


@pytest.mark.parametrize('text,expected',[
    ('biǎo白', ['biǎo','白']),('diànyǐngyuàn',['diàn','yǐng','yuàn']),
    ('xué xiào',['xué','xiào']),('nǚhái',['nǚ','hái']),
    ('péngyou',['péng','you']),('lia'+'\u0300n',['liàn']),
    ('chuāng户！！',['chuāng','户','！','！']),
])
def test_syllable_units(text,expected):
    assert [t for t,_ in units(text)]==expected
    assert validate_length('儿童文学',text)==len(expected)
    for g in NAMES:
        if g!='儿童文学':
            assert word_count(text,g)==word_count(text)


def test_one_syllable_at_line_end(monkeypatch):
    original=ImageDraw.ImageDraw.text
    calls={}
    def capture(self,xy,text,*args,**kwargs):
        calls[text]=xy
        return original(self,xy,text,*args,**kwargs)
    monkeypatch.setattr(ImageDraw.ImageDraw,'text',capture)
    image=next(iter(render('跑步','我'*17+'biǎoxuéxiào','儿童文学',1,'2026.12.20')))
    assert calls['biǎo'][0]>1300
    assert calls['xué'][1]>calls['biǎo'][1]
    assert 52<calls['xiào'][0]-calls['xué'][0]<76
    image.close()


@pytest.mark.parametrize('entry',['儿童文学','自由创作'])
def test_preserve_school_archive(tmp_path,entry):
    path=tmp_path/'school.db'
    body='土然我看见一只niǎo，，然后然后！！\n我以经回jiā了，li'+ 'a\u0300n习本呢'
    obj=dict(decision='publish',title='我的  liàn习本',body=body,layout='儿童文学')
    r=SimpleNamespace(store=SQLiteStore(path),config={},gateway=Mock(),reply=Mock())
    r.gateway.chat.return_value=SimpleNamespace(ok=True,text=json.dumps(obj))
    p=Press(r)
    with patch('newGeYi.config.get_state_dir',return_value=tmp_path),patch.object(p,'show') as show:
        p.create(message('伊菈写篇'+entry),entry,'')
        show.assert_called_once()
    r.gateway.chat.assert_called_once()
    r.store.close()
    r.store=SQLiteStore(path)
    title,saved,words,pages,version=p.db.execute('SELECT title,body,words,pages,version FROM publications').fetchone()
    assert title==obj['title'] and saved==body
    assert words==len(body.replace('niǎo','鸟').replace('jiā','家').replace('lia\u0300n','练').replace('\n',''))
    assert version==VERSIONS['儿童文学']
    for file in json.loads(pages):
        with Image.open(tmp_path/'publications'/file) as im:
            im.verify()
    r.store.close()
