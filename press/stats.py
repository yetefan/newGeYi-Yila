"""Aggregate public works only. Never fetch titles, briefs or names for the card."""
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

from .catalog import FREE, NORMAL, GROUPS


@dataclass
class Report:
    now: str
    queue: str
    clients: int
    words: int
    free: int
    counts: Counter
    days: dict

    @property
    def total(self):
        return sum(self.counts.values())

    def text(self):
        return (f'累计出版 {self.total} 篇，今日 {self.days[self.now[:10]]} 篇，'
                f'{self.clients} 位委托人，{self.words} 字，自由创作 {self.free} 篇\n'
                f'创作队列 · {self.queue}\n按实际文体统计\n'
                + '、'.join(f'{g} {self.counts[g]}' for g in NORMAL))


def snapshot(db,now,queue):
    today=date.fromisoformat(now[:10])
    days={(today-timedelta(days=i)).isoformat():0 for i in range(6,-1,-1)}
    # One statement keeps all totals consistent while other workers publish.
    rows=db.execute("""
        WITH books AS (
          SELECT uid, words, genre, layout, substr(created,1,10) AS day
          FROM publications WHERE pages IS NOT NULL
        )
        SELECT 'total',count(distinct uid),coalesce(sum(words),0),count(case when genre=? then 1 end) FROM books
        UNION ALL SELECT 'layout',layout,count(*),0 FROM books GROUP BY layout
        UNION ALL SELECT 'day',day,count(*),0 FROM books WHERE day BETWEEN ? AND ? GROUP BY day
    """,(FREE,min(days),max(days)))
    counts=Counter()
    for kind,key,value,n in rows:
        if kind=='total':
            clients,words,free=key,value,n
        elif kind=='layout':
            counts[key]=value
        elif key in days:
            days[key]=value
    return Report(now,queue,clients,words,free,counts,days)


def render_stats(dest,data):
    from ..presentation.menu_card import render_sections
    return render_sections(dest,'出版统计',[],f'创作队列 · {data.queue}',appendix=Statistics(data))


class Statistics:
    @staticmethod
    def rows():
        from .menu import Directory
        for row in Directory.rows:
            cols=6 if len(row)==1 else 2
            names=[[g for g in GROUPS[cat] if g in NORMAL] for cat in row]
            h=94+max((len(items)+cols-1)//cols for items in names)*51
            yield row,cols,names,h


    def __init__(self,data):
        self.data=data
        self.height=756+sum(h+24 for _,_,_,h in self.rows())

    def draw(self,img,top):
        from PIL import ImageDraw
        from ..presentation import theme as t
        d=ImageDraw.Draw(img)
        r=self.data
        accent=(226,119,135)
        faint=(161,157,167)
        face=lru_cache(None)(t.font)

        def text(x,y,value,size=26,color=t.CREAM,align='lm',bold=False,width=None):
            value=str(value)
            while width and size>14 and face(size,bold).getlength(value)>width:
                size-=1
            d.text((x,top+y),value,font=face(size,bold),fill=color,anchor=align)

        def card(x,y,w,h,title):
            d.rounded_rectangle((x,top+y,x+w,top+y+h),14,t.CARD,outline=t.LINE)
            d.polygon([(x+27,top+y+42),(x+36,top+y+33),(x+45,top+y+42),(x+36,top+y+51)],t.RUBY)
            text(x+59,y+41,title,28,t.SILVER,bold=True)

        text(1500,-54,r.now[:16].replace('T','  ')+'  北京时间',22,faint,'rm')
        for i,(name,value) in enumerate([('累计出版',r.total),('今日出版',r.days[r.now[:10]]),
                                        ('委托人数',r.clients),('累计字数',r.words)]):
            x=100+356*i
            card(x,0,332,174,name)
            text(x+30,111,f'{value:,}',55,accent if i==1 else t.CREAM,bold=True,width=274)

        card(100,202,686,400,'近七日出版')
        high=max(1,max(r.days.values()))
        for i,(day,num) in enumerate(r.days.items()):
            x=172+i*90
            h=round(194*num/high)
            d.rounded_rectangle((x-22,top+515-max(3,h),x+22,top+515),4,
                                fill=(t.RUBY if i==6 else (140,145,163)) if num else t.LINE)
            text(x,482-h,num,24,t.CREAM if num else faint,'mm')
            text(x,553,day[5:].replace('-','/') if i<6 else '今天',22,accent if i==6 else faint,'mm')

        card(814,202,686,400,'热门文体')
        ranked=r.counts.most_common(5)
        if not ranked:
            text(1157,407,'还没有已出版的作品',27,faint,'mm')
        for i,(genre,num) in enumerate(ranked):
            y=313+i*60
            text(846,y,f'{i+1:02}',23,accent)
            text(901,y,genre,25,width=200)
            for w,c in [(258,t.LINE),(max(8,int(258*num/ranked[0][1])),t.RUBY)]:
                d.rounded_rectangle((1114,top+y-6,1114+w,top+y+6),6,fill=c)
            text(1463,y,num,26,t.CREAM,'rm',True,82)

        text(102,665,'文体分布',34,t.SILVER,bold=True)
        text(1500,665,f'已出版 {len(r.counts)} / {len(NORMAL)} 种　·　自由创作 {r.free} 篇已计入实际文体',24,faint,'rm')
        y=724
        for row,cols,names,h in self.rows():
            w=1400 if cols==6 else 448
            for k,(cat,items) in enumerate(zip(row,names)):
                x=100+k*476
                card(x,y,w,h,cat)
                text(x+w-28,y+42,f'{sum(r.counts[g] for g in items)} 篇',23,faint,'rm')
                step=(w-20)//cols
                for j,g in enumerate(items):
                    lx=x+10+(j%cols)*step
                    cy=y+99+(j//cols)*51
                    n=r.counts[g]
                    text(lx+15,cy,g,23,t.CREAM if n else faint,width=step-80)
                    text(lx+step-15,cy,n,24,accent if n else t.SILVER_DIM,'rm',bool(n),45)
            y+=h+24

