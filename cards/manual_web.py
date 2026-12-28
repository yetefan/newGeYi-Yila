"""反向代理后方的同源 WSGI 应用。正式网页不导入本机试验服、面板或模拟账号。"""
import ipaddress
import json
import logging
import mimetypes
import re
import sqlite3
import threading
from http.cookies import SimpleCookie, CookieError
from urllib.parse import urlsplit

from .manual import Illegal, require
from .manual_accounts import Accounts, SESSION_TTL_SECONDS, GROUP_LOGIN_TTL_SECONDS, group_login_enabled
from .manual_durable import DurableRooms
from .manual_history import History, encode
from .manual_editions import fingerprint, verify

BASE = "/preview/board/"
COOKIE = "__Host-Yila"
PENDING = "__Host-YilaPending"
LOG = logging.getLogger("battle")


def origin_host(origin):
    url = urlsplit(origin)
    require(url.scheme=="https" and url.hostname and
            re.fullmatch(r"[a-z0-9][a-z0-9.-]*",url.hostname) and
            origin=="https://"+url.hostname+(":"+str(url.port) if url.port else ""),
            "需要独立 HTTPS 站点根地址，不含路径、凭证或参数")
    return url.netloc


MUSIC = tuple(f"music/BGM_{i:03}_v{3 if i==5 else 1:02}.mp3" for i in range(1,9))


def assets(web):
    def page(name):
        return (web/name).read_text(encoding="utf-8-sig").replace('<html lang="zh-CN">',
                              '<html lang="zh-CN" data-live data-balance>')
    board = page("index.html").replace(" | 交互试演","").replace("本地试演","星海对决")
    board = board.replace("<canvas>",'<link rel="stylesheet" href="match.css"><link rel="stylesheet" href="/style.css"><canvas>')
    board = board.replace('<script src="demo.js"></script>',
        '<script src="demo.js" data-match></script><script src="/connection.js"></script><script src="match.js"></script>')
    require('data-match' in board and 'data-live' in board,"战场资源版本不兼容")
    lobby = page("lobby.html")
    if group_login_enabled():
        lobby = lobby.replace("data-live data-balance", "data-live data-balance data-group-login")
    data = {"/":(lobby.encode(),"text/html; charset=utf-8"),BASE:(board.encode(),"text/html; charset=utf-8")}
    for path in ["lobby.css","lobby.js","connection.js","style.css","archive.js"]:
        data["/"+path] = ((web/path).read_bytes(),"text/javascript" if path.endswith(".js") else "text/css")
    for path in ["scene.css","hud.css","match.css","astral.png","demo.js","match.js","audio.js",
                 "fx/vendor/runtime.js","fx/shaders.js","fx/effects.js","fx/board.js"]:
        data[BASE+path] = ((web/path).read_bytes(),"text/javascript" if path.endswith(".js") else mimetypes.guess_type(path)[0])
    for path in MUSIC:
        if (web/path).is_file():
            data[BASE+path]=((web/path).read_bytes(),"audio/mpeg")
    return data


class Site:
    def __init__(self,root,web,origin,items=(),goals=()):
        self.host=origin_host(origin)
        self.origin=origin
        self.files=assets(web)
        self.lock=threading.Lock()
        self.accounts=Accounts(root)
        self.version=None
        self.images={}
        with self.accounts.db() as db:
            self.refresh(db)
        self.hub=DurableRooms(self.accounts,History(self.accounts,"pvp",items,goals))

    def refresh(self, db):
        row=db.execute("select version,body from manual_editions where s='共享' and active=1").fetchone()
        require(row,"没有已启用的战斗版本")
        version,raw=row
        if self.version==version:
            return
        verify(db,"共享",version,raw)
        mapping=json.loads(raw)["images"]
        keys={name:"/image/"+fingerprint(key) for name,key in mapping.items()}
        self.images={keys[name]:key for name,key in mapping.items()}
        self.art=("const art = "+encode(keys)).encode()
        self.version=version

    def heartbeat(self,stop):
        while not stop.wait(.25):
            try:
                with self.lock:
                    self.hub.tick()
            except Exception:
                LOG.error("战斗时钟推进失败，请检查服务状态")

    def __call__(self,env,start_response):
        headers=[("Cache-Control","private, no-store"),("Referrer-Policy","no-referrer"),
                 ("X-Content-Type-Options","nosniff"),("Cross-Origin-Resource-Policy","same-origin"),
                 ("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; script-src 'self' 'unsafe-eval'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")]
        def reply(status,body=b"",mime="application/json"):
            start_response(status,headers+[("Content-Type",mime),("Content-Length",str(len(body)))])
            return [body]
        def result(data):
            return reply("200 OK",encode(data).encode())
        try:
            if (env.get("REMOTE_ADDR")!="127.0.0.1" or env.get("HTTP_HOST")!=self.host or
                    env.get("HTTP_X_BATTLE_HTTPS")!="1"):
                return reply("403 Forbidden")
            client=str(ipaddress.ip_address(env["HTTP_X_BATTLE_CLIENT"]))
            path=env["PATH_INFO"]
            method=env["REQUEST_METHOD"]
            if method=="GET" and path in self.files:
                return reply("200 OK",*self.files[path])
            cookies=SimpleCookie()
            cookies.load(env.get("HTTP_COOKIE",""))
            token=cookies[COOKIE].value if COOKIE in cookies else ""
            if method=="GET":
                if path!=BASE+"art.js" and not path.startswith("/image/"):
                    return reply("404 Not Found")
                try:
                    who=self.accounts.identify(token)
                    require(who[0]=="共享")
                except Illegal:
                    if path==BASE+"art.js":
                        return reply("200 OK",b"const art = {}","text/javascript")
                    return reply("403 Forbidden")
                if path==BASE+"art.js":
                    with self.lock, self.accounts.db() as db:
                        self.accounts.player(db,who)
                        self.refresh(db)
                        return reply("200 OK",self.art,"text/javascript")
                with self.accounts.db() as db:
                    self.accounts.player(db,who)
                    key=self.images.get(path)
                    row=db.execute("select data from art where id=?",(key,)).fetchone() if key else None
                if not row:
                    return reply("404 Not Found")
                headers[0]=("Cache-Control","private, max-age=3600")
                return reply("200 OK",row[0],"image/png" if row[0].startswith(b"\x89PNG") else "image/jpeg")
            if (path!="/api" or method!="POST" or env.get("HTTP_ORIGIN")!=self.origin or
                    env.get("CONTENT_TYPE","").split(";")[0]!="application/json"):
                return reply("403 Forbidden")
            size=int(env.get("CONTENT_LENGTH") or "0")
            if not 0<size<=20000:
                return reply("413 Payload Too Large")
            body=json.loads(env["wsgi.input"].read(size))
            require(isinstance(body,dict))
            op=body.get("op")
            with self.lock:
                if op=="groupBegin":
                    browser,code=self.accounts.begin_group_login(body.get("qq"),client)
                    headers.append(("Set-Cookie",f"{PENDING}={browser}; Max-Age={GROUP_LOGIN_TTL_SECONDS}; Path=/; Secure; HttpOnly; SameSite=Strict"))
                    return result(dict(code=code,expiresIn=GROUP_LOGIN_TTL_SECONDS))
                if op=="groupPoll":
                    browser=cookies[PENDING].value if PENDING in cookies else ""
                    value=self.accounts.finish_group_login(browser,body.get("code"))
                    if not value:
                        return result(dict(pending=True))
                    data=dict(token=value)
                else:
                    if op!="login":
                        who=self.accounts.identify(token)
                        require(who[0]=="共享","此分区暂未开放")
                        if op!="logout":
                            with self.accounts.db() as db:
                                self.accounts.player(db,who)
                                if op in ("profile","check","save","import","create","join","rematch"):
                                    self.refresh(db)
                    data=self.hub.handle(token,env.get("HTTP_X_DEVICE",""),body,client)
                if op in ("login","logout","groupPoll"):
                    value=data.pop("token","")
                    if value and self.accounts.identify(value)[0]!="共享":
                        self.accounts.logout(value)
                        raise Illegal("此分区暂未开放")
                    if PENDING in cookies:
                        headers.append(("Set-Cookie",f"{PENDING}=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict"))
                    headers.append(("Set-Cookie",f"{COOKIE}={value}; Max-Age={SESSION_TTL_SECONDS if value else 0}; Path=/; Secure; HttpOnly; SameSite=Lax"))
                    data["ok"]=True
            return result(data)
        except Illegal as exc:
            return result(dict(problem=str(exc)))
        except (ValueError,TypeError,KeyError,RecursionError,CookieError,OverflowError):
            return reply("400 Bad Request")
        except sqlite3.Error:
            return reply("503 Service Unavailable")
        except Exception:
            LOG.error("战斗请求失败，已省略请求内容")
            return reply("500 Internal Server Error")

