# -*- encoding: utf-8 -*-
"""伊菈固定钟点：北京UTC+8，当地始终比北京慢8小时，不切夏令时。

只用于角色处境、种子和画面光线；用户免打扰和额度日界不由这里控制。
"""
from datetime import datetime, timedelta, timezone

_BEIJING = timezone(timedelta(hours=8))
_CHARACTER = timezone.utc


def beijing_datetime(timestamp: float) -> datetime:
    """从绝对时间得到北京时间，不依赖服务器的本地时区或DST。"""
    return datetime.fromtimestamp(float(timestamp), timezone.utc).astimezone(_BEIJING)


def character_datetime(timestamp: float) -> datetime:
    """伊菈当地日期与钟点，全年固定北京时间-8小时。"""
    return datetime.fromtimestamp(float(timestamp), _CHARACTER)
