"""版本编译与事务切换。调用方负责授权、备份及防止并发发布。"""
from .manual import require
from .manual_balance import check_cards
from .manual_editions import encode, fingerprint, verify


def ensure_schema(db):
    db.execute("""create table if not exists manual_editions(s text, version text, body text not null,
                active integer default 0, primary key(s,version))""")
    db.execute("create unique index if not exists manual_current on manual_editions(s) where active=1")



def current(db):
    row = db.execute("select version from manual_editions where s='共享' and active=1").fetchone()
    return row[0] if row else None


def switch(db, version, expected):
    require(db.in_transaction, '需要事务')
    require(current(db)==expected, "试战规则版本已变更，请刷新")
    if version is not None:
        row = db.execute("select body from manual_editions where s='共享' and version=?", (version,)).fetchone()
        require(row, "试战规则版本不存在")
        verify(db, "共享", version, row[0])
    db.execute("update manual_editions set active=0 where s='共享' and active=1")
    if version is not None:
        db.execute("update manual_editions set active=1 where s='共享' and version=?", (version,))


def compile_edition(balance, rows):
    require(rows.keys()==balance.rows.keys(), "候选池不完整")
    require(set(balance.bindings)=={k for k,a in rows.items() if not a.get("token")},"原卡绑定缺失")
    check_cards(rows)
    cards = {}
    for k,a in rows.items():
        original = balance.rows[k]
        require(all(a.get(f)==original.get(f) for f in ("name","star","series","token","num","code"))
                and a["definition"]["name"]==a["name"], "候选身份不一致")
        require(a["type"]==a["definition"]["type"] and type(a["star"]) is int and 1<=a["star"]<=6 and
                type(a["limit"]) is int and a["limit"] in (0,1,2,4) and type(a.get("disabled",False)) is bool,
                "候选属性或禁限值无效")
        if not a.get("disabled"):
            cards[k] = dict(name=a["name"], star=a["star"], series=a["series"], type=a["definition"]["type"],
                            token=bool(a.get("token")), limit=a["limit"], definition=a["definition"])
    body = encode(dict(cards=cards, bindings=balance.bindings, images=balance.images))
    version = fingerprint(body)
    return version, body


def install(db, version, body, expected):
    require(db.in_transaction and fingerprint(body)==version, "战斗规则版本校验失败")
    ensure_schema(db)
    db.execute("insert or ignore into manual_editions(s,version,body) values('共享',?,?)", (version,body))
    switch(db, version, expected)
    return version


