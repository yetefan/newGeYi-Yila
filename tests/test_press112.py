import json
from unittest.mock import Mock
import pytest
from newGeYi.press.catalog import FREE, INDEX, GROUPS, NORMAL
from newGeYi.press.writing import assignment, compose, rules_for, FACTION
from newGeYi.press.expansion import ENTRIES, PROFILES
from newGeYi.press.new_editions import DESIGNS


def test_expanded_catalog():
    assert set(ENTRIES)==set(PROFILES)==set(DESIGNS)==set(range(70,113))
    assert len(set(DESIGNS.values()))==43
    assert len(GROUPS['阵营文学'])==22
    assert len(GROUPS['游戏与幻想文学'])==16
    for i,(category,nick,g,length) in ENTRIES.items():
        assert INDEX[g]==i and g in NORMAL
        prompt,grammar,aliases=PROFILES[i]
        rules=rules_for(g)
        assert all(s in rules for s in (prompt,grammar,length))
        assert (FACTION in rules)==(category=='阵营文学')
        for label in [nick.rstrip('！？!'),*aliases.split()]:
            assert assignment('写篇'+label+'：雨夜')==(g,'雨夜')


@pytest.mark.parametrize('entry',[FREE,'恋爱党争文学'])
@pytest.mark.parametrize('headline',[None,'学姐成为正宫','她最终牵起了青梅的手','那枚只戴在学妹无名指上的戒指'])
def test_neutral_front_matter(entry,headline):
    r=Mock(config={})
    body='放学后，她们一起来到天台。\n【讨论串】\n七点过后，青梅终于收到了回信。'
    obj=dict(layout='恋爱党争文学',decision='publish',body=body)
    if headline:
        obj.update(title=headline,body=['【标题】'+headline,'副标题：青梅输掉了一切','【摘要】','最后是学姐。',body])
    r.gateway.chat.return_value=Mock(ok=True,text=json.dumps(obj))
    assert compose(r,Mock(),entry,'天台','')==('恋爱连载讨论区',body,obj['layout'])
    r.gateway.chat.assert_called_once()
    request=r.gateway.chat.call_args.args[0]
    assert request.single_attempt and request.total_timeout_seconds==300
