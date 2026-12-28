"""Per-panel API graphs. A preview is downloaded from the exact prompt's history."""

import base64
import colorsys
import hashlib
import io
import math
import os
from pathlib import Path
import time
import uuid
import zipfile

from PIL import Image, ImageChops, ImageDraw
import requests

PREFIX = "1.0::artist:ciloranko::, 0.8::artist:sho (sho lwlw)::, 0.7::artist:baku-p::, -1::artist collaboration::, masterpiece, best quality, amazing quality, very aesthetic, absurdres, highres,"
NEG = "text, signature, logo, speech bubble, comic border, watermark, bad anatomy, fused hands, extra fingers, extra limbs, duplicate, blurry, low quality"
DEFAULT = dict(
    c_url="http://127.0.0.1:18188",
    model="anima-base-v1.0.safetensors",
    lora=r"Studio156\bbstyle156-v3-r32.safetensors",
    weight=0.88,
    steps=20,
    cfg=4.0,
    pixels=768,
    highres=False,
    refine=1,
    workflow="Anima",
    n_url="https://api.huamio.vip/v1/ai/generate-image",
    threshold=56,
    n_model="nai-diffusion-5-full",
    n_steps=28,
    scale=6,
    sampler="k_dpmpp_2m",
    writer="",
    vision="",
    daily=True,
    priority=50,
    emoji="127878",
    n_paused=False,
)


def shape(ratio, pixels):
    ratio = min(3.2, max(0.36, ratio))
    return tuple(max(384, round(pixels * v / 64) * 64) for v in (math.sqrt(ratio), 1 / math.sqrt(ratio)))


POSE_MODEL = "anima-lllite-pose-1.safetensors"


def pose_map(size, actors):
    """Render a DWPose body guide from normalized director instructions. No detector required."""
    w, h = size
    im = Image.new("RGB", size)
    pen = ImageDraw.Draw(im)
    links = ((1, 2), (1, 5), (2, 3), (3, 4), (5, 6), (6, 7), (1, 8), (8, 9), (9, 10),
             (1, 11), (11, 12), (12, 13), (1, 0), (0, 14), (14, 16), (0, 15), (15, 17))
    colors = [tuple(round(x * 255) for x in colorsys.hsv_to_rgb(i / 18, 1, 1)) for i in range(18)]
    radius = max(2, round(min(w, h) / 170))
    for index, actor in enumerate(actors):
        face, action, crop = actor
        direction = {"left": -1, "front": 0, "right": 1}[face]
        spacing = w / len(actors)
        cx = (index + 0.5) * spacing
        unit = min(spacing * 0.32, h * (0.127 if crop == "full" else 0.235))
        cy = h * (0.24 if crop == "full" else 0.4)
        offsets = [(direction * 0.26, -0.65), (0, 0)]
        for side in (-1, 1):
            shoulder = (0.49 * side, 0.04)
            arm = [(side * 0.60, 0.83), (side * 0.64, 1.55)]
            if action == "hold":
                arm = [(side * 0.64, 0.84), (side * 0.19 + direction * 0.32, 0.56)]
            elif action == "grip":
                # Stack the wrists along a handle instead of folding both at chest level.
                near = side == (direction or 1)
                arm = [(side * 0.59, 0.71 if near else 0.96),
                       ((direction or 1) * (0.32 if near else 0.21), 0.36 if near else 1.10)]
            elif action == "fold":
                arm = [(side * 0.59, 0.73), (-side * 0.35, 0.57)]
            elif side == (direction or 1):
                if action in ("reach", "take"):
                    target = min(2.0, spacing * 0.50 / unit)
                    arm = [(side * (target + 0.5) / 2, 0.38 if action == "reach" else 0.77),
                           (side * target, 0.32 if action == "reach" else 0.55)]
                elif action == "raise":
                    arm = [(side * 1.12, -0.34), (side * 1.03, -1.14)]
                elif action == "point":
                    arm = [(side * 1.14, 0.11), (side * 1.88, 0.06)]
                elif action == "point_down":
                    arm = [(side * 0.86, 0.57), (side * 1.32, 1.02)]
            offsets.extend([shoulder, *arm])
        for side in (-1, 1):
            offsets.extend([(side * 0.34, 1.92), (side * 0.44, 3.40), (side * 0.56, 4.86)])
        offsets.extend([(direction * 0.19 + side * 0.13, -0.76) for side in (-1, 1)])
        offsets.extend([(side * 0.32, -0.63) for side in (-1, 1)])
        points = [(round(cx + x * unit), round(cy + y * unit)) for x, y in offsets]
        for k, (a, b) in enumerate(links):
            pen.line((points[a], points[b]), fill=tuple(round(c * 0.6) for c in colors[k]), width=radius * 2)
        for (x, y), color in zip(points, colors):
            pen.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)
    stream = io.BytesIO()
    im.save(stream, "PNG")
    return stream.getvalue()


def repair_bounds(box, size):
    x, y, r, b = box
    w, h = size
    if not (0 <= x < r <= 1 and 0 <= y < b <= 1):
        raise ValueError("invalid repair region")
    bounds = int(x * w), int(y * h), math.ceil(r * w), math.ceil(b * h)
    if bounds == (0, 0, w, h):
        raise ValueError("local repair requires a partial region")
    return bounds


def repair_areas(repair, size):
    """Local edit and protected intersections, in the original image's pixel grid."""
    x, y, r, b = repair_bounds(repair[1], size)
    holes = []
    for protected in repair[2] if len(repair) > 2 else ():
        l2, t2, r2, b2 = repair_bounds(protected, size)
        left, top, right, bottom = max(x, l2), max(y, t2), min(r, r2), min(b, b2)
        if left < right and top < bottom:
            holes.append((left, top, right, bottom))
    if holes:
        remaining = Image.new("1", (r - x, b - y), 1)
        for left, top, right, bottom in holes:
            remaining.paste(0, (left - x, top - y, right - x, bottom - y))
        if not remaining.getbbox():
            raise ValueError("entire repair is protected")
    return (x, y, r, b), holes


def graph(cfg, seed, prompt, negative, size, people=(), repair=None, guide=None, actor_negatives=()):
    w, h = size
    nodes = {}

    def add(kind, **inputs):
        key = str(len(nodes) + 1)
        nodes[key] = dict(class_type=kind, inputs=inputs)
        return [key, 0]

    net = add("UNETLoader", unet_name=cfg["model"], weight_dtype="default")
    net = add("LoraLoaderModelOnly", model=net, lora_name=cfg["lora"], strength_model=cfg["weight"])
    clip = add(
        "CLIPLoader", clip_name="qwen_3_06b_base.safetensors", type="stable_diffusion", device="default"
    )
    vae = add("VAELoader", vae_name="qwen_image_vae.safetensors")

    def encode(text):
        return add("CLIPTextEncode", clip=clip, text=text)

    positive = encode("bbstyle156, safe, best quality, " + prompt)
    negative = encode(negative + ", " + NEG)
    latent = add("EmptySD3LatentImage", width=w, height=h, batch_size=1)

    def photo(name, width):
        src = add("LoadImage", image=name)
        scaled = add(
            "ImageScale", image=src, width=width, height=h, upscale_method="lanczos", crop="disabled"
        )
        return scaled

    n = len(people)
    if n > 1:
        if actor_negatives and len(actor_negatives) != n:
            raise ValueError("actor mask count")
        # Keep a single latent scene. The feathered regions overlap at hand-off points.
        background = add("SolidMask", width=w, height=h, value=0.0)
        fade = max(8, round(w * 0.18 / n))
        for i, (tag, _) in enumerate(people):
            left = max(0, round(w * i / n) - fade)
            right = min(w, round(w * (i + 1) / n) + fade)
            band = add("SolidMask", width=right - left, height=h, value=1.0)
            soft = add("FeatherMask", mask=band, top=0, bottom=0,
                       left=2 * fade if i else 0, right=2 * fade if i + 1 < n else 0)
            area = add("MaskComposite", destination=background, source=soft, x=left, y=0, operation="add")
            region = add("ConditioningSetMask", conditioning=encode(tag), mask=area,
                         set_cond_area="default", strength=0.5)
            positive = add("ConditioningCombine", conditioning_1=positive, conditioning_2=region)
            if actor_negatives and actor_negatives[i]:
                # Feather inwards. A ban on one actor must not span the hand-off
                # zone of a neighbour who needs the same object.
                start, end = round(w * i / n), round(w * (i + 1) / n)
                core = add("SolidMask", width=end - start, height=h, value=1.0)
                inner = add("FeatherMask", mask=core, top=0, bottom=0,
                            left=fade if i else 0, right=fade if i + 1 < n else 0)
                mask = add("MaskComposite", destination=background, source=inner, x=start, y=0, operation="add")
                exclusion = add("ConditioningSetMask", conditioning=encode(actor_negatives[i]), mask=mask,
                                set_cond_area="default", strength=0.65)
                negative = add("ConditioningCombine", conditioning_1=negative, conditioning_2=exclusion)
    if guide and not repair:
        net = add("AnimaLLLiteApply", model=net, model_patch=add("ModelPatchLoader", name=POSE_MODEL),
                  image=add("LoadImage", image=guide), strength=1.0, start_percent=0.0, end_percent=0.8)
    denoise = 1.0
    if n == 1 and people[0][1] and not repair and not guide:
        latent = add("VAEEncode", pixels=photo(people[0][1], w), vae=vae)
        denoise = 0.89
    if repair:
        name, box = repair[:2]
        (x, y, r, b), holes = repair_areas(repair, size) if box is not None else ((0, 0, w, h), [])
        bg = add("SolidMask", width=w, height=h, value=0.0)
        fg = add("SolidMask", width=r - x, height=b - y, value=1.0)
        mask = add("MaskComposite", destination=bg, source=fg, x=x, y=y, operation="add")
        for left, top, right, bottom in holes:
            guard = add("SolidMask", width=right - left, height=bottom - top, value=1.0)
            mask = add("MaskComposite", destination=mask, source=guard, x=left, y=top, operation="subtract")
        latent = add(
            "SetLatentNoiseMask", samples=add("VAEEncode", pixels=photo(name, w), vae=vae), mask=mask
        )
        denoise = 0.62 if box else 0.50

    def sample(data, strength, steps):
        return add(
            "KSampler",
            model=net,
            positive=positive,
            negative=negative,
            latent_image=data,
            seed=seed,
            steps=steps,
            cfg=cfg["cfg"],
            sampler_name="euler",
            scheduler="simple",
            denoise=strength,
        )

    latent = sample(latent, denoise, cfg["steps"])
    if cfg["highres"] and not repair:
        latent = sample(
            add("LatentUpscaleBy", samples=latent, scale_by=1.5, upscale_method="bislerp"), 0.32, 8
        )
    add("PreviewImage", images=add("VAEDecode", samples=latent, vae=vae))
    return nodes


def actor_blend(bounds, holes):
    """Feather towards the interior only. Protected pixels always have alpha zero."""
    x, y, r, b = bounds
    w, h = r - x, b - y
    mask = Image.new("L", (w, h))
    radius = min(10, w // 8, h // 8)
    for inset in range(radius + 1):
        opacity = round(255 * (inset + 1) / (radius + 1))
        mask.paste(opacity, (inset, inset, w - inset, h - inset))
    if not holes:
        return mask
    protect = Image.new("L", (w, h), 255)
    for pad in range(radius, -1, -1):
        opacity = round(255 * pad / (radius + 1))
        for left, top, right, bottom in holes:
            protect.paste(opacity, (left - x - pad, top - y - pad, right - x + pad, bottom - y + pad))
    return ImageChops.darker(mask, protect)


def save_image(raw, dest, repair=None):
    if len(raw) > 30_000_000:
        raise ValueError("image length")
    with Image.open(io.BytesIO(raw)) as im:
        if im.width * im.height > 20000000 or min(im.size) < 96:
            raise ValueError("image size")
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".part-" + uuid.uuid4().hex)
        output = im.convert("RGB")
        if repair and repair[1] is not None:
            # The VAE round trip changes pixels even outside the noise mask.
            with Image.open(repair[0]) as source:
                if source.size != output.size:
                    raise ValueError("repair size changed")
                original = source.convert("RGB")
            bounds, holes = repair_areas(repair, original.size)
            alpha = actor_blend(bounds, holes) if len(repair) > 2 else None
            original.paste(output.crop(bounds), bounds, alpha)
            output = original
        output.save(tmp, "PNG")
        os.replace(tmp, dest)
    return hashlib.sha256(dest.read_bytes()).hexdigest()


class Comfy:
    _node_cache = {}

    def __init__(self, cfg):
        self.cfg = cfg
        self.base = cfg["c_url"].rstrip("/")
        self.http = requests.Session()
        self.http.trust_env = False

    def request(self, path, **args):
        r = self.http.request(
            "POST" if "files" in args or "json" in args else "GET",
            self.base + "/" + path,
            timeout=(4, 45),
            allow_redirects=False,
            **args,
        )
        if r.status_code != 200:
            raise ValueError("comfy " + str(r.status_code))
        return r

    def upload(self, path):
        data = path if isinstance(path, bytes) else Path(path).read_bytes()
        name = "comic-" + hashlib.sha256(data).hexdigest()[:24] + ".png"
        obj = self.request(
            "upload/image",
            files={"image": (name, data, "image/png")},
            data={"subfolder": "comic", "overwrite": "true"},
        ).json()
        return obj["subfolder"] + "/" + obj["name"]

    def render(self, dest, seed, prompt, negative, size, people=(), repair=None, poses=(), actor_negatives=()):
        self.request("system_stats")
        start = time.monotonic()
        while True:
            q = self.request("queue").json()
            if not q["queue_running"] and not q["queue_pending"]:
                break
            if time.monotonic() - start > 600:
                raise TimeoutError("busy")
            time.sleep(3)
        if repair and repair[1] is not None:
            with Image.open(repair[0]) as source:
                size = source.size  # A high-resolution original must not be downscaled.
            repair_areas(repair, size)
        guide = None
        if poses and not repair:
            available = self.request("object_info/ModelPatchLoader").json().get("ModelPatchLoader")
            if available and POSE_MODEL in available["input"]["required"]["name"][0]:
                guide = self.upload(pose_map(size, poses))
        use_portrait = len(people) == 1 and not repair and not guide
        people = [(tag, self.upload(p) if p and use_portrait else "") for tag, p in people]
        uploaded = (self.upload(repair[0]), *repair[1:]) if repair else None
        nodes = graph(self.cfg, seed, prompt, negative, size, people, uploaded, guide, actor_negatives)
        stamp, info = self._node_cache.get(self.base, (0, None))
        if not info or time.monotonic() - stamp > 300:
            info = frozenset(self.request("object_info").json())
            self._node_cache[self.base] = (time.monotonic(), info)
        if any(node["class_type"] not in info for node in nodes.values()):
            raise ValueError("node unavailable")
        ident = self.request("prompt", json={"prompt": nodes, "client_id": uuid.uuid4().hex}).json()[
            "prompt_id"
        ]
        until = time.monotonic() + 900
        while time.monotonic() < until:
            row = self.request("history/" + ident).json().get(ident)
            if row:
                if row["status"]["status_str"] != "success":
                    raise RuntimeError("comfy generation")
                item = row["outputs"][str(len(nodes))]["images"][0]
                return save_image(self.request("view", params=item).content, dest, repair)
            time.sleep(1)
        raise TimeoutError("comfy history")


def n_body(cfg, seed, prompt, negative, size):
    text = prompt.strip().removeprefix(PREFIX).strip()
    return dict(
        input=PREFIX + " " + text,
        model=cfg["n_model"],
        action="generate",
        parameters=dict(
            width=size[0],
            height=size[1],
            steps=cfg["n_steps"],
            scale=cfg["scale"],
            sampler=cfg["sampler"],
            effort="high",
            seed=seed,
            n_samples=1,
            uc=negative + ", " + NEG,
            qualityToggle=False,
        ),
    )


def unpack(r):
    if r.content.startswith(b"PK"):
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            item = next(
                f
                for f in z.infolist()
                if f.filename.endswith((".png", ".webp", ".jpg")) and f.file_size <= 30000000
            )
            return z.read(item)
    if "json" in r.headers.get("Content-Type", ""):
        body = r.json()
        data = body.get("image") or body.get("images", [None])[0] or body.get("data")
        if isinstance(data, dict):
            data = data.get("image") or data.get("b64_json")
        return base64.b64decode(data.split(",")[-1], validate=True)
    return r.content
