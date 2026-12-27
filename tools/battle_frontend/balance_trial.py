"""从候选池建立一次性双人试战，立绘只从核对过的原图键读取。"""
from contextlib import closing
from pathlib import Path

from cards import core
from cards.manual_accounts import Accounts
from cards.manual_balance import presets
from cards.manual import require
from cards import manual_publish as publish
from cards.manual_publish import current, ensure_schema

SCRATCH = Path(__file__).resolve().parents[2]/"_tmp_tests"


def isolated(db):
    target = Path(db.execute("pragma database_list").fetchone()[2]).resolve()
    require(db.in_transaction and target.is_relative_to(SCRATCH.resolve()) and
            target.name == "cards.db" and target.stat().st_nlink == 1, "仅允许在隔离试验库事务内切换")
    return target


def seed(db, balance):
    require(isolated(db) != balance.source, "不可写入候选源库")
    require(not db.execute("select 1 from cards").fetchone(), "仅允许空白试验库")
    db.executemany("insert into cards values('共享',?,?,?)",
                   [(k, balance.rows[k]["num"], core.dump(a)) for k,a in balance.legacy.items()])
    codes = {k:balance.rows[k]["code"] for k in balance.legacy}
    index = dict(cards=codes, series=balance.series_codes)
    db.execute("insert into once values('共享','统一图鉴编号',?)", (core.dump(index),))
    ensure_schema(db)
    return codes


def switch(db, version, expected):
    isolated(db)
    publish.switch(db, version, expected)


def sync(db, balance, rows, expected):
    require(isolated(db) != balance.source, "不可写入候选源库")
    return publish.install(db, *publish.compile_edition(balance,rows), expected)


def prepare(root,balance):
    require(root.resolve().is_relative_to(SCRATCH.resolve()) and not (root/"cards.db").exists(),"需要全新隔离目录")
    rev, rows=balance.snapshot()
    decks=presets(rows)
    require(decks,"没有合法的预设卡组")
    users=["900001","900002"]
    with closing(core.connect(root)) as db, db:
        db.execute("begin immediate")
        codes=seed(db,balance)
        sync(db,balance,rows,None)
        for i,u in enumerate(users):
            names=list(decks)
            names=names[i:]+names[:i]
            manual={core.uid():dict(name=f,ids=decks[f],revision=1) for f in names}
            player=dict(book=dict(codes=codes),decks=[],manualDecks=manual)
            db.execute("insert into players values(?,?,?)",("共享",u,core.dump(player)))
            db.executemany("insert into items values(?,?,?,?,?,?,?,0)",
                           [("共享",core.uid(),k,u,"","试验","") for k in codes])
    return users,rev


class Trial:
    def __init__(self,root,balance,revision):
        self.balance=balance
        self.accounts=Accounts(root)
        self.revision=revision
        with self.accounts.db() as db:
            self.version=current(db)
        self.images={"/balance-art/"+key:key for key in balance.images.values()}
        self.script=("const art = "+core.dump({name:"/balance-art/"+key for name,key in balance.images.items()})).encode()

    def asset(self,path):
        if path=="/preview/board/art.js":
            return self.script,"text/javascript; charset=utf-8"
        key=self.images.get(path)
        if key:
            with closing(self.balance.reader()) as db:
                row=db.execute("select data from art where id=?",(key,)).fetchone()
            if row:
                return row[0],"image/png" if row[0].startswith(b"\x89PNG") else "image/jpeg"

    def refresh(self):
        rev,rows=self.balance.snapshot()
        if rev!=self.revision:
            with self.accounts.db(write=True) as db:
                version=sync(db,self.balance,rows,self.version)
            self.version=version
            self.revision=rev

