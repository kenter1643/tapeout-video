"""画面渲染：竖屏 1080×1920，30fps。每个镜头单独编码成一个 mp4。

镜头类型：
  intro   大头像 + 两行大标题 + 一行小字
  numbers 小头像 + 标题 + 2×2 数字卡（数字从 0 滚动上来）
  cards   小头像 + 标题 + 建设者卡片（随台词依次出现，最多同屏 4 张）
  outro   大头像 + 致谢 + 两列滚动名单 + 口号
"""
import math, os, re, subprocess
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
BG0, BG1 = (13, 15, 23), (22, 26, 38)
AMBER, MINT, WHITE, GREY, DIM = (255, 176, 46), (64, 224, 178), (245, 246, 250), (150, 156, 172), (40, 45, 60)
FONT_DIRS = [os.path.join(os.path.dirname(__file__), "..", "fonts"), "/usr/share/fonts/opentype/noto"]
_fc = {}


def F(weight, size):
    k = (weight, size)
    if k not in _fc:
        for d in FONT_DIRS:
            for name, idx in ((f"NotoSansCJK-{weight}.ttc", 2), (f"NotoSansCJKsc-{weight}.otf", 0),
                              (f"NotoSansSC-{weight}.otf", 0)):
                p = os.path.join(d, name)
                if os.path.exists(p):
                    _fc[k] = ImageFont.truetype(p, size, index=idx)
                    break
            if k in _fc:
                break
        else:
            raise SystemExit("找不到思源黑体（Noto Sans CJK）。Linux: apt install fonts-noto-cjk")
    return _fc[k]


def ease(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def text_img(s, font, color):
    b = font.getbbox(s)
    im = Image.new("RGBA", (max(1, b[2] - b[0]), b[3] - b[1] + 8), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((-b[0], -b[1]), s, font=font, fill=color)
    return im


def fit_font(s, weight, size, maxw, min_size=28):
    while F(weight, size).getlength(s) > maxw and size > min_size:
        size -= 2
    return F(weight, size)


def wrap(s, font, maxw):
    toks = re.findall(r"[A-Za-z0-9@_.,+\-%/]+|.", s)
    lines, cur = [], ""
    for tk in toks:
        if font.getlength(cur + tk) > maxw and cur.strip():
            lines.append(cur.rstrip()); cur = tk.lstrip()
        else:
            cur += tk
    if cur.strip():
        lines.append(cur)
    for i in range(1, len(lines)):  # 标点不放行首
        while lines[i][:1] and lines[i][:1] in "，。；：！？、）」》,.!?;:":
            lines[i - 1] += lines[i][0]; lines[i] = lines[i][1:]
    return [l for l in lines if l.strip()]


def fade(im, a):
    if a >= 0.999:
        return im
    im = im.copy()
    im.putalpha(im.getchannel("A").point(lambda v: int(v * max(0.0, a))))
    return im


def avatar(size, path, host):
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    if path and os.path.exists(path):
        src = Image.open(path).convert("RGB")
        s = min(src.size)
        # 竖图取上半部分（脸通常在上面），横图取中间
        top = 0 if src.height > src.width else (src.height - s) // 2
        src = src.crop(((src.width - s) // 2, top, (src.width - s) // 2 + s, top + s)).resize((size, size), Image.LANCZOS)
        im = src.convert("RGBA")
    else:  # 没有头像时的占位
        im = Image.new("RGBA", (size, size))
        d = ImageDraw.Draw(im)
        for r in range(size // 2, 0, -2):
            k = r / (size / 2)
            d.ellipse((size / 2 - r, size / 2 - r, size / 2 + r, size / 2 + r),
                      fill=(int(255 - 120 * k), int(120 - 60 * k), int(30 + 10 * k)))
        d.text((size / 2, size / 2), host[:2], font=F("Black", int(size * 0.3)), fill=WHITE, anchor="mm")
    im.putalpha(mask)
    ring = Image.new("RGBA", (size + 24, size + 24), (0, 0, 0, 0))
    d = ImageDraw.Draw(ring)
    d.ellipse((0, 0, size + 23, size + 23), fill=AMBER + (255,))
    d.ellipse((6, 6, size + 17, size + 17), fill=BG0 + (255,))
    ring.alpha_composite(im, (12, 12))
    glow = Image.new("RGBA", (size + 104, size + 104), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((30, 30, size + 74, size + 74), fill=(255, 120, 20, 150))
    glow = glow.filter(ImageFilter.GaussianBlur(26))
    glow.alpha_composite(ring, (40, 40))
    return glow


def background():
    px = Image.linear_gradient("L").resize((W, H))
    im = Image.composite(Image.new("RGB", (W, H), BG1), Image.new("RGB", (W, H), BG0), px)
    d = ImageDraw.Draw(im)
    for x in range(0, W, 90):
        d.line((x, 0, x, H), fill=(26, 30, 43))
    for y in range(0, H, 90):
        d.line((0, y, W, y), fill=(26, 30, 43))
    return im


def chip(s, color, size=34):
    f = F("Bold", size)
    tw = int(f.getlength(s))
    im = Image.new("RGBA", (tw + 40, size + 26), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, tw + 39, size + 25), radius=(size + 26) // 2, fill=color + (40,),
                        outline=color + (255,), width=3)
    d.text((20, (size + 26) // 2), s, font=f, fill=color, anchor="lm")
    return im


def card(handle, line, accent):
    cw, chh = 940, 190
    im = Image.new("RGBA", (cw, chh), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, cw - 1, chh - 1), radius=26, fill=(30, 35, 50, 245), outline=(58, 64, 84, 255), width=2)
    d.rounded_rectangle((0, 0, 12, chh - 1), radius=6, fill=accent + (255,))
    im.alpha_composite(chip(handle, accent, 34), (40, 24))
    f = fit_font(line, "Bold", 44, cw - 80, 30)
    if f.getlength(line) > cw - 80:  # 最小字号仍放不下就截断
        while f.getlength(line + "…") > cw - 80:
            line = line[:-1]
        line += "…"
    d.text((40, 100 + (44 - f.size) // 2), line, font=f, fill=WHITE)
    return im


def subtitle(s):
    f = F("Bold", 50)
    ls = wrap(s, f, 900)
    if len(ls) > 3:
        f = F("Bold", 42); ls = wrap(s, f, 900)
    lh = int(f.size * 1.44)
    h = lh * len(ls) + 40
    im = Image.new("RGBA", (W - 80, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 81, h - 1), radius=24, fill=(0, 0, 0, 165))
    for i, l in enumerate(ls):
        d.text(((W - 80) / 2, 20 + lh * i + lh / 2), l, font=f, fill=WHITE, anchor="mm")
    return im


class Scene:
    """plan: dict(sc=镜头, dur=秒, spans=[(开始, 时长)...])"""

    def __init__(self, plan, idx, n, meta):
        self.plan, self.sc, self.idx, self.n, self.meta = plan, plan["sc"], idx, n, meta
        sc = self.sc
        base = background()
        d = ImageDraw.Draw(base)
        head = meta["series"] + (f" · {meta['period']}" if meta.get("period") else "")
        d.text((70, 96), head, font=F("Bold", 34), fill=AMBER)
        if sc["chapter"]:
            c = chip(sc["chapter"], MINT, 30)
            base.paste(c, (W - 70 - c.width, 88), c)
        gap = 10
        self.segw = (W - 140 - (n - 1) * gap) / n
        for k in range(n):
            x0 = 70 + k * (self.segw + gap)
            d.rounded_rectangle((x0, 1860, x0 + self.segw, 1868), 4, fill=AMBER if k < idx else DIM)
        self.segx = 70 + idx * (self.segw + gap)
        self.base = base
        kind = sc["kind"]
        if kind in ("intro", "outro"):
            self.av = avatar(440, meta.get("avatar"), meta["host"])
        else:
            self.av = avatar(200, meta.get("avatar"), meta["host"])
            self.title = text_img(sc["title"], fit_font(sc["title"], "Black", 72, W - 330 - 60, 44), WHITE)
            self.sub = text_img(f"{meta['host']} · {meta['tagline']}", F("Medium", 32), GREY)
        self.cards, n_ = [], 0
        for li, ln in enumerate(sc["lines"]):
            for h_, t_ in ln["cards"]:
                self.cards.append((li, card(h_, t_, AMBER if n_ % 2 == 0 else MINT)))
                n_ += 1
        self.subs = [subtitle(ln["say"]) for ln in sc["lines"]]
        if kind == "intro":
            hl = [x for x in sc["headline"] if x][:2]
            self.hl = [text_img(x, fit_font(x, "Black", 120, W - 120, 60), AMBER if k == 0 else WHITE)
                       for k, x in enumerate(hl)]
            self.isub = text_img(sc["sub"], fit_font(sc["sub"], "Medium", 40, W - 120, 28), GREY) if sc["sub"] else None
        if kind == "outro":
            f = F("Bold", 40)
            self.roll = [text_img(h_, f, MINT if i % 2 else WHITE) for i, h_ in enumerate(sc["roll"])]
            self.bf = text_img(sc["slogan"], fit_font(sc["slogan"], "Black", 110, W - 120, 60), AMBER)
            self.thx = text_img(sc["thanks"], fit_font(sc["thanks"], "Black", 76, W - 120, 44), WHITE)
            top, bot = 880, 1520
            m = Image.new("L", (1, bot - top))
            for yy in range(bot - top):
                m.putpixel((0, yy), int(255 * min(1, yy / 90, (bot - top - yy) / 90)))
            self.rollmask = m.resize((W, bot - top))

    def line_at(self, t):
        cur = -1
        for i, (s, _) in enumerate(self.plan["spans"]):
            if t >= s - 0.05:
                cur = i
        return cur

    def frame(self, t):
        sc, dur, kind = self.sc, self.plan["dur"], self.sc["kind"]
        fr = self.base.copy()
        d = ImageDraw.Draw(fr)
        d.rounded_rectangle((self.segx, 1860, self.segx + self.segw * min(1, t / dur), 1868), 4, fill=AMBER)
        off = int(t * 120) % 60
        for y in range(-60 + off, H, 60):
            d.line((12, y, 12, y + 30), fill=AMBER, width=6)
        li = self.line_at(t)
        talking = li >= 0 and self.plan["spans"][li][0] <= t <= sum(self.plan["spans"][li])
        pulse = 1.0 + (0.012 * math.sin(t * 18) if talking else 0)
        av = self.av
        if abs(pulse - 1) > 1e-3:
            s = int(av.width * pulse); av = av.resize((s, s))
        o = (av.width - self.av.width) // 2
        if kind in ("intro", "outro"):
            a = ease(t / 0.6)
            fr.paste(av, ((W - av.width) // 2, 230 - o - int(40 * (1 - a))), fade(av, a))
            if kind == "intro":
                y = 820
                for k, im in enumerate(self.hl):
                    a2 = ease((t - 0.4 - 0.25 * k) / 0.5)
                    if a2 > 0:
                        fr.paste(im, ((W - im.width) // 2, y + int(40 * (1 - a2))), fade(im, a2))
                    y += 160
                if self.isub is not None:
                    a3 = ease((t - 1.2) / 0.5)
                    if a3 > 0:
                        fr.paste(self.isub, ((W - self.isub.width) // 2, y + 40), fade(self.isub, a3))
            else:
                fr.paste(self.thx, ((W - self.thx.width) // 2, 760), fade(self.thx, ease((t - 0.3) / 0.5)))
                top, bot, rh = 880, 1520, 62
                rows = [self.roll[i:i + 2] for i in range(0, len(self.roll), 2)]
                speed = (len(rows) * rh + (bot - top)) / max(1.0, dur - 4.5)
                y0 = bot - (t - 0.8) * speed
                layer = Image.new("RGBA", (W, bot - top), (0, 0, 0, 0))
                for r, pair in enumerate(rows):
                    y = y0 + r * rh - top
                    if -rh < y < bot - top:
                        layer.alpha_composite(pair[0], (W // 2 - 30 - pair[0].width, int(y)))
                        if len(pair) > 1:
                            layer.alpha_composite(pair[1], (W // 2 + 30, int(y)))
                layer.putalpha(Image.composite(layer.getchannel("A"), Image.new("L", layer.size, 0), self.rollmask))
                fr.paste(layer, (0, top), layer)
                ab = ease((t - (dur - 4.2)) / 0.6)
                if ab > 0:
                    fr.paste(self.bf, ((W - self.bf.width) // 2, 1210), fade(self.bf, ab))
        else:
            fr.paste(av, (30 - o, 170 - o), av)
            a = ease(t / 0.5)
            fr.paste(self.title, (330, 250 + int(30 * (1 - a))), fade(self.title, a))
            fr.paste(self.sub, (334, 360), fade(self.sub, a))
            if kind == "numbers":
                for k, (v, lab) in enumerate(sc["numbers"][:4]):
                    st = 0.6 + k * 0.5
                    a2 = ease((t - st) / 0.5)
                    if a2 <= 0:
                        continue
                    tile = Image.new("RGBA", (460, 400), (0, 0, 0, 0))
                    td = ImageDraw.Draw(tile)
                    td.rounded_rectangle((0, 0, 459, 399), 30, fill=(30, 35, 50, 240), outline=(58, 64, 84, 255), width=2)
                    num = re.sub(r"[^0-9.]", "", v)
                    try:
                        p = ease((t - st) / 1.4)
                        dec = len(num.split(".")[1]) if "." in num else 0
                        s = re.sub(r"[0-9.,]+", f"{float(num) * p:,.{dec}f}", v, count=1)
                    except ValueError:
                        s = v
                    td.text((230, 170), s, font=fit_font(v, "Black", 104, 420, 50),
                            fill=AMBER if k % 2 == 0 else MINT, anchor="mm")
                    td.text((230, 300), lab, font=fit_font(lab, "Bold", 40, 420, 24), fill=WHITE, anchor="mm")
                    fr.paste(tile, (70 + (k % 2) * 480, 560 + (k // 2) * 430 + int(40 * (1 - a2))), fade(tile, a2))
            else:
                shown = []
                for cli, im in self.cards:
                    if cli <= li:
                        st = self.plan["spans"][cli][0] + 0.15 * sum(1 for x in shown if x[0] == cli)
                        if t >= st:
                            shown.append((cli, im, st))
                for k, (cli, im, st) in enumerate(shown[-4:]):
                    a2 = ease((t - st) / 0.45)
                    fr.paste(im, (70 + int(80 * (1 - a2)), 540 + k * 215), fade(im, a2))
        if li >= 0:
            s0, _ = self.plan["spans"][li]
            sub = self.subs[li]
            fr.paste(sub, (40, 1610 - sub.height // 2), fade(sub, ease((t - s0 + 0.05) / 0.15)))
        return fr


def render_scene(plan, idx, n, meta, out):
    sc = Scene(plan, idx, n, meta)
    frames = int(round(plan["dur"] * FPS))
    tmp = out + ".part.mp4"
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                          "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS), tmp], stdin=subprocess.PIPE)
    black = Image.new("RGB", (W, H), BG0)
    for f in range(frames):
        fr = sc.frame(f / FPS)
        a = min(1, f / 8, (frames - 1 - f) / 8)
        if a < 1:
            fr = Image.blend(black, fr, max(0, a))
        p.stdin.write(fr.tobytes())
    p.stdin.close()
    if p.wait() != 0:
        raise SystemExit(f"ffmpeg 渲染第 {idx+1} 个镜头失败")
    os.replace(tmp, out)


def preview(plan, idx, n, meta, out):
    sc = Scene(plan, idx, n, meta)
    sp = plan["spans"]
    t = plan["dur"] * 0.55 if plan["sc"]["kind"] == "outro" else min(plan["dur"] - 0.5, sp[-1][0] + 0.8)
    sc.frame(t).save(out, quality=88)
