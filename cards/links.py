"""战斗临时卡与伤害分流。只访问本局快照。"""

from collections import Counter, deque

from .core import check


def who(x):
    return [x["side"], x.get("id"), x["name"]]


class Links:
    def summon_budget(self, a, e, side, budget, z):
        from .battle import matches
        from functools import lru_cache

        free = min(budget, self.r["units"] - len(self.actors))
        repeat = e.get("v", {}).get("允许重复") == "是"
        pool = [[] for _ in range(7)]
        names = set()
        for t in self.snap.get("pool", []):
            if t["type"] == "角色" and matches(t, e) and t["name"] not in names:
                pool[t["star"]].append(t)
                names.add(t["name"])

        # Six bounded buckets. Only choose a count if the remainder is reachable.
        @lru_cache(None)
        def options(star, left, slots):
            if not left:
                return (0,)
            if not star or slots <= 0 or star * slots < left:
                return ()
            size = slots if repeat and pool[star] else len(pool[star])
            return tuple(
                k
                for k in range(min(slots, size, left // star) + 1)
                if options(star - 1, left - star * k, slots - k)
            )

        if not options(6, budget, free):
            self.log.append(f"{a['name']} · 无法在剩余场位凑齐{budget}星")
            return False
        selected = []
        for star in range(6, 0, -1):
            k = self.rng.choice(options(star, budget, free))
            budget -= k * star
            free -= k
            if k:
                selected.extend(
                    self.rng.choices(pool[star], k=k)
                    if repeat
                    else self.rng.sample(pool[star], k)
                )
        self.rng.shuffle(selected)
        for t in selected:
            self.spawn(side, t)
        self.log.append(
            "星级召唤 · " + "、".join(f"{t['name']}({t['star']}星)" for t in selected)
        )
        self.count(side, "召唤", len(selected), a)
        z["召唤"] += len(selected)
        z["数值"] += len(selected)
        return True

    def generate(self, a, e, x, n, z):
        from .battle import matches

        v = e.get("v", {})
        pool = [
            t
            for t in self.snap.get("pool", [])
            if matches(t, e)
            and (
                not e.get("anyTags")
                or set(e["anyTags"]).intersection(t.get("tags", []))
            )
        ]
        selected = []
        for _ in range(max(0, min(50, n))):
            if not pool:
                break
            t = self.rng.choice(pool)
            selected.append(t)
            if v.get("允许重复") != "是":
                pool = [p for p in pool if p["name"] != t["name"]]
        if not selected:
            self.log.append(a["name"] + " 生成失败 · 无候选或数量为零")
            return False
        for t in reversed(selected):
            self.queue.appendleft(
                (
                    a,
                    {
                        "op": "生成出牌",
                        "_card": t,
                        "_side": x["side"],
                        "_skill": e.get("skillName", ""),
                    },
                    None,
                )
            )
        z["生成"] += len(selected)
        z["数值"] += len(selected)
        self.count(x["side"], "生成", len(selected), a)
        self.stats["生成"] += len(selected)
        self.log.append(
            a["name"] + " 生成卡牌 " + "、".join(t["name"] for t in selected)
        )
        self.emit("生成成功", a, n=len(selected), name=e.get("skillName"))
        return True

    def play_temp(self, a, e):
        t = e["_card"]
        i = e["_side"]
        self.trail.append("生成打出·" + t["name"])
        check(
            len(self.actors) < self.r["units"],
            "生成链来源超限 · " + " → ".join(self.trail[-6:]),
        )
        self.played[i].append(t["id"])
        self.log.append(f"{i + 1} 生成并立即打出 {t['name']}（来自{a['name']}）")
        rest = self.queue
        self.queue = deque()
        u = self.spawn(i, t)
        u["generatedBy"] = a["id"]
        self.emit("打出时", u, generated=True)
        if t["type"] == "事件":
            self.discard[i].append(t)
        self.generated.append(
            {
                "round": self.round,
                "source": who(a),
                "skill": e["_skill"],
                "actor": u["id"],
                "side": i,
                "card": t["id"],
            }
        )
        self.queue.extend(rest)

    def bind(self, a, e, c, x, end):
        x.setdefault("routes", []).append(
            {
                "src": a,
                "e": e,
                "c": dict(c, results=list(c["results"])),
                "end": end,
                "hits": Counter(),
            }
        )
        return True

    def routes(self, x):
        from .combat import context

        for r in x.get("routes", []):
            a = r["src"]
            if self.round > r["end"]:
                continue
            if r["e"]["duration"] == "来源存活" and (
                not a["alive"] or a["hp"] <= 0 or self.stat(a, "沉默")
            ):
                continue
            yield r, None
        for s in self.status(x):
            d = s["d"]
            if not d.get("redirect"):
                continue
            a = s["src"]
            if s["bound"] and (not a["alive"] or a["hp"] <= 0):
                continue
            e = {
                "v": d["redirect"],
                "value": d.get("redirectValue", 0),
                "skillName": d["name"],
                "duration": "整场",
            }
            yield (
                {
                    "src": a,
                    "e": e,
                    "c": context(a, x),
                    "hits": s.setdefault("routes", Counter()),
                },
                s,
            )

    def split(self, a, x, n, z, sid, kind, skill):
        from .battle import matches
        from .combat import live, num

        chunks = []
        card = a.get("card", {})
        for r, s in sorted(
            self.routes(x), key=lambda p: -p[0]["e"]["v"].get("优先级", 0)
        ):
            if not n:
                break
            e = r["e"]
            v = e["v"]
            src = r["src"]
            h = r["hits"]
            rel = v.get("来源方", "任意")
            if (
                rel == "自身"
                and a is not src
                or rel in ("己方", "敌方")
                and (a["side"] == src["side"]) != (rel == "己方")
            ):
                continue
            if not matches(
                card,
                {
                    "name": v.get("来源卡名"),
                    "tag": v.get("来源标签"),
                    "series": v.get("来源系列"),
                    "type": v.get("来源类型"),
                },
            ):
                continue
            if v.get("来源技能") and skill != v["来源技能"]:
                continue
            if v.get("来源状态") and sid != v["来源状态"]:
                continue
            if v.get("伤害类型", "任意") not in ("任意", kind) and not (
                v["伤害类型"] == "普通自伤"
                and a["side"] == x["side"]
                and kind == "技能"
            ):
                continue
            if e["duration"] == "指定次数" and h["all"] >= e["span"]:
                continue
            if any(
                v.get(k) and h[j] >= v[k]
                for k, j in (("转移回合上限", self.round), ("转移总上限", "all"))
            ):
                continue
            dest = v["转移目标"]
            if dest.endswith("玩家"):
                targets = [self.players[src["side"] ^ (dest == "敌方玩家")]]
            elif dest == "自身":
                targets = [src] if src["card"]["type"] == "角色" else []
            else:
                q = {
                    "target": dest,
                    "order": v.get("承接选择", "最早"),
                    "count": 1000,
                    "name": v.get("承接卡名"),
                    "tag": v.get("承接标签"),
                }
                targets = self.targets(src, q, None)
            t = next(
                (
                    u
                    for u in targets
                    if u is not x and live(u) and not self.protected(src, u)
                ),
                None,
            )
            if not t:
                continue
            mode = v.get("转移方式", "全部")
            ctx = dict(r["c"], info=dict(r["c"]["info"], incoming=n))
            amount = (
                n
                if mode == "全部"
                else num(n * e["value"] / 100)
                if mode == "百分比"
                else self.calc(src, e, ctx, x)
            )
            m = min(n, max(0, amount))
            if not m or ("转移概率" in v and self.rng.random() * 100 >= v["转移概率"]):
                continue
            self.step()
            h["all"] += 1
            h[self.round] += 1
            n -= m
            if s:
                self.consume(x, s)
            row = {
                "round": self.round,
                "source": who(a),
                "skill": skill,
                "status": sid,
                "kind": kind,
                "original": who(x),
                "final": who(t),
                "via": who(src),
                "effect": e.get("skillName", ""),
                "amount": m,
                "remaining": n,
                "transferred": True,
            }
            self.transfers.append(row)
            self.stats["转移"] += m
            if z is not None:
                z["转移"] += m
            self.log.append(
                f"{src['name']} · {row['effect']} 转移 {a['name']}的{kind}伤害 {x['name']} → {t['name']} {m} 点，余 {n}"
            )
            chunks.append((t, m, row, src))
        return chunks, n

    def hurt(
        self,
        a,
        x,
        n,
        z=None,
        sid="",
        direct=False,
        *,
        kind="",
        skill="",
        receivers=None,
    ):
        from .combat import num

        if n <= 0 or x["hp"] <= 0:
            return 0
        kind = kind or ("状态" if sid else "技能")
        if kind != "普通攻击" and self.protected(a, x):
            if z is not None:
                z["免疫"] += 1
            return 0
        if "card" not in x and self.sharing():
            half = num(n) // 2
            if z is not None:
                z["分摊"] += half
            total = 0
            for target, part in (
                (x, num(n) - half),
                (self.players[1 - x["side"]], half),
            ):
                if part:
                    total += self.hurt_part(
                        a, target, part, z, sid, kind, skill, receivers
                    )
            return total
        return self.hurt_part(a, x, n, z, sid, kind, skill, receivers)

    def hurt_part(self, a, x, n, z, sid, kind, skill, receivers):
        from .combat import num

        chunks, left = self.split(a, x, max(0, num(n)), z, sid, kind, skill)
        total = 0
        if left or not chunks:
            total = self.damage(a, x, left if chunks else n, z, sid)
            if receivers is not None:
                receivers.append((x, total))
        for t, m, row, src in chunks:
            part = Counter()
            dealt = self.damage(a, t, m, part, sid)
            if receivers is not None:
                receivers.append((t, dealt))
            if z is not None:
                for k in ("免疫", "消耗护盾"):
                    z[k] += part[k]
            row.update(actual=dealt, shield=part["消耗护盾"])
            total += dealt
            self.emit("转移成功", src, n=m, name=row["effect"], target=t, attacker=a)
        return total
