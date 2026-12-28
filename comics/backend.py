import os
import random
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import requests

from .drawing import DEFAULT, PREFIX, Comfy, n_body, unpack, save_image, shape
from .director import conflicts, excluded_tags, prompt_words


POSITIONS = {2: ("left", "right"), 3: ("left", "center", "right"),
             4: ("left", "center-left", "center-right", "right")}


def _traits(tags, excluded):
    return ", ".join(
        tag.strip() for tag in re.split(r"[,，;；]", tags) if tag.strip() and not conflicts(tag, excluded)
    )


def _legacy_actions(scene, positions):
    # Only use complete, unambiguous left-to-right sentences in older storyboards.
    matches = re.findall(
        r"(?:^|[.!;]\s*)(?:on |in |at )?(?:the )?(center-left|center-right|left|center|middle|right)"
        r"(?: character)?[:, ]+([^.!;]+)", scene, re.IGNORECASE,
    )
    if tuple(pos.lower().replace("middle", "center") for pos, _ in matches) == positions:
        return [s.strip() for _, s in matches]
    return [""] * len(positions)


def group_conditions(frame, scene, people):
    positions = POSITIONS[len(people)]
    actors = frame.get("actors")
    if actors:
        ordered = [actors[k] for k in frame["characters"]]
        actions = [cue["action"] for cue in ordered]
        negatives = [cue["negative"] for cue in ordered]
    else:
        actions = _legacy_actions(scene, positions)
        negatives = [""] * len(people)

    # Older reviews put actor restrictions such as "nun holding broom" in the
    # global list. A qualified phrase can suppress a prop even without a literal
    # match against the positive sentence. Never guess between two possible owners.
    global_tags = []
    wanted = set(prompt_words(" ".join([scene, *actions])).split())
    for tag in re.split(r"[,，;；]", frame["negative"]):
        words = prompt_words(tag)
        if not words:
            continue
        match = re.fullmatch(r"(.+?) (?:holding|carrying|wearing|with) (?:an? |the )?(.+)", words)
        if match:
            who, prop = match.groups()
            owners = [i for i, ((identity, _), pos) in enumerate(zip(people, positions))
                      if who in (prompt_words(pos), prompt_words(pos) + " character")
                      or conflicts(identity, {who})]
            if len(owners) == 1 and not conflicts(actions[owners[0]], {prop}):
                i = owners[0]
                negatives[i] = ", ".join(filter(None, (negatives[i], prop)))
                continue
        noun = words.split()[-1]
        # A qualifier like "leaning" can suppress the broom itself. Retain
        # unrelated colour/quality constraints such as green eyes or extra hands.
        if (noun in wanted or noun + "s" in wanted or (noun.endswith("s") and noun[:-1] in wanted)) and (
            match or words == noun or re.search(r"\b(?!missing\b)[a-z]+ing\b", words)
        ):
            continue
        global_tags.append(tag.strip())

    negative = ", ".join(global_tags)
    shared = excluded_tags(negative)
    identities = [(_traits(tag, shared | excluded_tags(neg)), path)
                  for (tag, path), neg in zip(people, negatives)]
    tags = ". ".join(f"{pos} character: {person[0]}" for pos, person in zip(positions, identities))
    regions = [(", ".join(filter(None, (action, tag))), path)
               for (tag, path), action in zip(identities, actions)]
    return tags, negative, regions, negatives


def retry_wait(value, attempt):
    try:
        delay = float(value)
    except (ValueError, TypeError):
        try:
            delay = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, AttributeError):
            delay = 2 ** (attempt + 1)
    if delay > 180:
        raise TimeoutError("retry window")
    return max(0, delay)


class Backend:
    def __init__(self, db, notify):
        self.db = db
        self.notify = notify

    def alert(self, text):
        try:
            if not self.notify(text):
                self.db.fault(0, "N notice unavailable")
        except Exception:
            self.db.fault(0, "N notice failed")

    def key(self):
        path = self.db.home / "n.private"
        if os.getenv("GEYI_COMIC_N_KEY"):
            return os.environ["GEYI_COMIC_N_KEY"].strip()
        if path.is_file():
            from .private import decrypt

            return decrypt(path.read_bytes())
        return ""

    def n(self, cfg, dest, seed, prompt, negative, size, *, tries=3, test=False):
        if cfg["n_url"] != DEFAULT["n_url"]:
            raise ValueError("endpoint not approved")
        if self.db.config().get("n_paused") and not test:
            raise RuntimeError("N paused")
        secret = self.key()
        if not secret:
            raise RuntimeError("N not configured")
        payload = n_body(cfg, seed, prompt, negative, size)
        for attempt in range(tries):
            ident, alert, count = self.db.begin_n(self.db.config()["threshold"])
            code = "network"
            cost = None
            retry = False
            wait = 0
            try:
                r = requests.post(
                    cfg["n_url"],
                    json=payload,
                    timeout=(10, 200),
                    allow_redirects=False,
                    headers={"Authorization": "Bearer " + secret},
                )
                code = str(r.status_code)
                raw = r.headers.get("X-Request-Cost", "")
                if raw.replace(".", "", 1).isdigit() and len(raw) < 24:
                    cost = raw
                if r.status_code == 200:
                    checksum = save_image(unpack(r), dest)
                    code = "ok"
                    if test:
                        self.db.set(n_paused=False)
                    return checksum
                if r.status_code in (401, 402, 403) or any(
                    t in r.content[:1500].lower()
                    for t in ("余额不足".encode(), b"insufficient balance", b"insufficient credits")
                ):
                    self.db.set(n_paused=True)
                    self.alert("漫画社 N 绘图已暂停，请核对鉴权与余额。")
                elif r.status_code == 429 or r.status_code >= 500:
                    retry = True
                    wait = retry_wait(r.headers.get("Retry-After"), attempt)
            finally:
                self.db.end_n(ident, code, cost)
                if alert:
                    self.alert(f"漫画社本期 N 绘图已请求 {count} 次，仍会继续使用。")
            if not retry or attempt + 1 == tries:
                raise RuntimeError("N " + code)
            time.sleep(wait)

    def draw(self, j, cfg, dest, frame, ratio, people, repair=None, seed=None):
        seed = seed or random.SystemRandom().randint(1, 4294967294)
        size = shape(ratio, cfg["pixels"])
        start = time.monotonic()
        local = repair and repair[1] is not None
        if local:
            people = []
        # Archived N plans can supply the wording, never the drawing route.
        scene = (frame.get("c") or frame["n"]).strip().removeprefix(PREFIX).strip()
        negative = frame["negative"]
        options = {}
        if len(people) > 1:
            tags, negative, people, negatives = group_conditions(frame, scene, people)
            if any(negatives):
                options["actor_negatives"] = negatives
        else:
            if frame.get("redraw") and people:
                people = [(_traits(tag, excluded_tags(negative)), path) for tag, path in people]
            tags = ", ".join(x[0] for x in people)
        prompt = ", ".join(part for part in (scene, tags) if part)
        if len(people) > 1:
            prompt = "one continuous scene, shared background, " + prompt
            separators = "split screen, diptych, collage, character sheet, dividing line, separate panels"
            negative = ", ".join(filter(None, (negative, separators)))
        digest = Comfy(cfg).render(
            dest, seed, prompt, negative, size, people, repair, poses=frame.get("poses", ()), **options
        )
        return seed, "C", digest, round(time.monotonic() - start, 2)
