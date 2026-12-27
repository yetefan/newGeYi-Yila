"""手动启动的同网双席试战。仅提供临时账号，绝不绑定通配地址。"""
from ipaddress import ip_address, ip_network
from http.cookies import SimpleCookie, CookieError
from pathlib import Path
import secrets
import socket
import tempfile
import webbrowser

from lobby import Lobby, ROOT
from match import Handler, BASE
from balance_trial import prepare, Trial
from cards.manual import Illegal, require
from cards.manual_balance import workspace
from cards.manual_accounts import digest


PRIVATE = tuple(map(ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def private_address(value):
    return any(ip_address(value) in net for net in PRIVATE)


def select_address():
    ips = sorted({entry[4][0] for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                  if private_address(entry[4][0])})
    if not ips:
        raise RuntimeError("未发现私有 IPv4 地址，请连接可信局域网后重试")
    print("仅在可信网络试战，临时 HTTP 服务没有加密。不要转发到公网。")
    for n, value in enumerate(ips, 1):
        print(f"{n}. {value}")
    while True:
        n = input("选择与对手同网的地址序号，输入 0 退出：").strip()
        if n == "0":
            return None
        if n.isdecimal() and 1 <= int(n) <= len(ips):
            return ips[int(n)-1]


class PairHandler(Handler):
    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def send_lobby(self, data):
        self.grant = None
        if "token" in data:
            self.grant = secrets.token_urlsafe(24)
            with self.server.lock:
                self.server.passes[self.grant] = digest(data["token"])
        super().send_lobby(data)

    def end_headers(self):
        if getattr(self,"grant",False):
            # 单独的临时素材通行标记，不能用作席位凭证。
            self.send_header("Set-Cookie", self.server.cookie+"="+self.grant+
                             "; Path=/; HttpOnly; SameSite=Strict")
        super().end_headers()

    def do_GET(self):
        if self.headers.get("Host") != self.server.host:
            return self.send(403)
        if self.path.startswith("/balance-art/") or self.path==BASE+"art.js":
            cookie=SimpleCookie()
            try:
                cookie.load(self.headers.get("Cookie",""))
            except CookieError:
                return self.send(403)
            key=cookie.get(self.server.cookie)
            if not key or key.value not in self.server.passes:
                if self.path==BASE+"art.js":
                    return self.send(200,b"const art = {}","text/javascript")
                return self.send(403)
        # 原单机试演的其他立绘不在同网版开放范围内。
        if self.path.lower().endswith(".png") and self.path!=BASE+"astral.png":
            return self.send(404)
        if "%" in self.path:
            return self.send(404)
        super().do_GET()


class PairedLobby(Lobby):
    def __init__(self,root,trial,users,bind):
        require(private_address(bind) or bind=="127.0.0.1","仅支持本机或私有 IPv4")
        require(len(users)==2 and users[0]!=users[1],"需要两个试验席位")
        self.users=users
        self.cookie="trial_"+secrets.token_hex(6)
        self.passes={}
        super().__init__(root,trial=trial,bind=bind,handler=PairHandler)
        self.pages["/"]=self.pages["/"].replace(b"data-balance>",b"data-balance data-paired>")

    def verify_request(self,request,client_address):
        return client_address[0]=="127.0.0.1" or private_address(client_address[0])

    def request(self,token,device,body,client):
        if body.get("op")=="pair":
            with self.lock:
                try:
                    self.hub.tick()
                    who=self.hub.accounts.identify(token)
                    room=self.hub.by_user.get(who)
                    require(who==("共享",self.users[0]) and room and not room.game and
                            room.code==body.get("room"),"仅限等待对手的甲席邀请")
                    self.hub.handle(token,device,dict(op="watch",room=room.code),client)
                    code=self.hub.accounts.issue(("共享",self.users[1]))
                    return dict(code=code)
                except Illegal as exc:
                    return dict(problem=str(exc))
        result=super().request(token,device,body,client)
        if body.get("op")=="logout" and not result:
            session=digest(token)
            with self.lock:
                for key,owner in list(self.passes.items()):
                    if owner==session:
                        self.passes.pop(key)
        return result

    def profile_flags(self, who):
        return dict(paired=True, host=who[1]==self.users[0])


def main():
    address=select_address()
    if not address:
        return
    scratch=ROOT/"_tmp_tests"
    balance=workspace(ROOT)
    with tempfile.TemporaryDirectory(dir=scratch,prefix="paired-") as folder:
        root=Path(folder)
        users,revision=prepare(root,balance)
        with PairedLobby(root,Trial(root,balance,revision),users,address) as app:
            code=app.hub.accounts.issue(("共享",users[0]))
            print("甲席进入大厅后创建房间，点击邀请另一台设备。关闭窗口结束试战。")
            webbrowser.open_new_tab("http://"+app.host+"/#trial="+code)
            try:
                app.serve_forever(poll_interval=.2)
            except KeyboardInterrupt:
                pass


if __name__=="__main__":
    main()

