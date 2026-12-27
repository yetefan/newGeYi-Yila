"""出版社沿用主菜单六张功能卡，下接现代文学通栏和九宫格。"""
from .catalog import ROWS, GROUPS, INDEX

GROUPS_TOP = [
            ('随机创作','趣事、语录、关键词都能成篇。',['伊菈写篇小作文','伊菈写篇小作文：泡面、末日']),
            ('引用素材','回复单条消息或合并转发记录。',['伊菈写篇小作文','伊菈写篇新闻，语气严肃']),
            ('指定文体','篇幅、语气和视角都可以指定。',['伊菈写篇论文，用第三人称','伊菈写篇圣旨，册封群主']),
            ('自由创作','由伊菈按素材挑选文体和版式。',['伊菈写篇自由创作','伊菈写篇主编自由发挥']),
            ('阅读与检索','多页合发，目录可加「第2页」。',['伊菈随机阅读','伊菈最新出版','伊菈出版目录','伊菈看作品 1','伊菈搜作品 泡面']),
            ('分类与统计','作品自动出版，全群共享。',['伊菈按文体 野史','伊菈按委托人 昵称或QQ号','伊菈出版统计'])]


def text_menu(footer):
    lines=[a+' '+b+'\n'+'、'.join(c) for a,b,c in GROUPS_TOP]
    for cat,names in GROUPS.items():
        lines.append(cat+'  '+'、'.join(f'{ROWS[INDEX[g]-1][1]}（{g}）' for g in names))
    return '\n'.join(lines+[footer])


class Directory:
    rows=(('现代文学',),('古典文学','新闻传媒','学术教育'),
          ('正式公文','思想流派','神秘文学'),('调查档案','商业实务','创作企划'),
          ('阵营文学',),('游戏与幻想文学',))

    def __init__(self):
        self.height=94
        self.cards=[]
        for row in self.rows:
            cols=6 if len(row)==1 else 2
            width=1400 if cols==6 else 448
            h=86+max((len(GROUPS[k])+cols-1)//cols for k in row)*80
            for i,k in enumerate(row):
                self.cards.append((k,100+i*476,self.height,width,h,cols))
            self.height+=h+28
        self.height-=28

    def draw(self,img,top):
        from PIL import ImageDraw
        from ..presentation import theme as t, menu_card as m
        d=ImageDraw.Draw(img)
        d.text((106,top+47),'文体索引',font=t.title_font(31),fill=t.SILVER,anchor='lm')
        d.text((1494,top+47),f'{len(GROUPS)} 大类   ·   {len(ROWS)} 种文体      伊菈写篇 + 趣味名或标准名',font=t.font(22),fill=m.MUTED,anchor='rm')
        d.line((265,top+48,920,top+48),fill=m.LINE)
        for cat,x,dy,w,h,cols in self.cards:
            y=top+dy
            d.rounded_rectangle((x,y,x+w,y+h),12,fill=m.CARD[:3]+(255,),outline=m.LINE,width=1)
            d.polygon([(x+30,y+40),(x+38,y+32),(x+46,y+40),(x+38,y+48)],fill=t.RUBY)
            d.text((x+58,y+24),cat,font=t.title_font(30),fill=t.SILVER)
            d.text((x+w-30,y+42),f'{len(GROUPS[cat]):02} 种',font=t.font(19),fill=m.MUTED,anchor='rm')
            step=(w-36)//cols
            for j,g in enumerate(GROUPS[cat]):
                cx=x+18+step*(j%cols)
                cy=y+78+80*(j//cols)
                d.rounded_rectangle((cx+4,cy,cx+step-4,cy+70),18,outline=m.LINE)
                for label,size,color,offset in ((ROWS[INDEX[g]-1][1],23,m.CREAM,22),(g,18,m.MUTED,49)):
                    while size>14 and t.font(size).getlength(label)>step-22:
                        size-=1
                    d.text((cx+step//2,cy+offset),label,font=t.font(size),fill=color,anchor='mm')


def render_menu(dest,footer):
    from ..presentation.menu_card import render_sections
    return render_sections(dest,'伊菈出版社',GROUPS_TOP,footer,appendix=Directory())

