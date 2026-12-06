"""把发在 X 上的早报原文（纯文本）转成视频剧本 YAML。

识别规则：
  第 1 行            问候 → 开场
  到第一个要点之前    开场后半段（日期、过去24小时……）
  🔹 / • / - / 1️⃣ / 1. 开头的行   每行一个要点：一张建设者卡片 + 一段口播
  要点之后            收尾；含 Build First 的行作为口号
  #话题               忽略（不念、不显示）
"""
import datetime, os, re

EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍⃣\U0001F1E6-\U0001F1FF]")
BULLET = re.compile(r"^\s*(?:🔹|🔸|🔷|▪️?|•|·|-|\*|\d+[\.、)]|\d️?⃣)\s*")
HANDLE = re.compile(r"@[A-Za-z0-9_]+")


def clean(s):
    s = EMOJI.sub("", s)
    return re.sub(r"\s+", " ", s).strip()


def split_sentences(s, maxlen=56):
    """长要点拆成几句字幕，每句不超过约 maxlen 字。"""
    parts = [p for p in re.split(r"(?<=[。！？；!?;])", s) if p.strip()]
    out = []
    for p in parts:
        p = p.strip()
        while len(p) > maxlen:
            cut = max(p.rfind("，", 0, maxlen), p.rfind(",", 0, maxlen))
            if cut < 12: cut = maxlen - 1
            out.append(p[:cut + 1].strip()); p = p[cut + 1:].strip()
        if p:
            if out and len(out[-1]) + len(p) <= maxlen * 0.7:
                out[-1] += p
            else:
                out.append(p)
    return out or [s]


def card_for(item):
    """从一条要点里挑出卡片：(@账号 或 主题词, 一句话)。"""
    topic = ""
    m = re.match(r"^([^：:@]{1,16})[：:]\s*(.*)$", item)
    body = item
    if m:
        topic, body = m.group(1).strip(), m.group(2).strip()
    hs = HANDLE.findall(body) or HANDLE.findall(item)
    if hs:
        label = hs[0]
        rest = body.split(hs[0], 1)[1] if hs[0] in body else body
        rest = re.sub(r"^[\s，,、]+", "", rest)
        rest = re.sub(r"\s+", " ", HANDLE.sub(lambda x: x.group(0)[1:], rest)).strip()
    else:
        label = topic or (re.match(r"[A-Za-z][A-Za-z0-9 ._-]{1,20}", body) or [None])[0] or "TapeOut"
        label = label.strip()
        rest = body[len(label):] if body.startswith(label) else body
    first = re.split(r"[，。；,;！!？?]", rest.strip(" ，,"))[0].strip()
    text = first or rest[:20]
    if topic and topic not in text and len(topic) + len(text) < 24 and hs:
        text = f"{topic}：{text}"
    return (label, text)


def parse(text, date=None):
    raw = [l.rstrip() for l in text.splitlines()]
    lines = [l for l in raw if l.strip()]
    lines = [l for l in lines if not re.fullmatch(r"\s*(#\S+\s*)+", l)]  # 纯话题行
    lines = [re.sub(r"\s#\S+", "", l) for l in lines]
    if not lines:
        raise SystemExit("早报原文是空的")
    idx = [i for i, l in enumerate(lines) if BULLET.match(l) and i > 0]
    if not idx:
        raise SystemExit("没找到要点行（用 🔹 / • / - / 1. 开头）")
    first, last = idx[0], idx[-1]
    # 要点可能跨多行：要点行之后、下一个要点之前的非空行并入
    items, cur = [], None
    for i in range(first, len(lines)):
        l = lines[i]
        if BULLET.match(l):
            if cur: items.append(cur)
            cur = BULLET.sub("", l)
        elif i <= last or (cur and i == last + 1 and not re.search(r"感谢|Build|继续|周末|一句话|总结|从.+到", l)):
            cur = (cur or "") + l.strip()
        else:
            break
        end = i
    if cur: items.append(cur)
    intro = [clean(l) for l in lines[:first]]
    outro = [clean(l) for l in lines[end + 1:]]
    intro = [x for x in intro if x]
    outro = [x for x in outro if x]
    slogan = "Build First!"
    for x in list(outro):
        if re.search(r"build\s*first", x, re.I):
            slogan = re.sub(r"[！!。]+$", "", x).strip() + "!"
            slogan = slogan.replace("!!", "!")
    # 日期
    if date is None:
        m = re.search(r"(\d{1,2})月(\d{1,2})日", text)
        today = datetime.date.today()
        if m:
            date = datetime.date(today.year, int(m.group(1)), int(m.group(2)))
        else:
            date = today
    datestr = f"{date.year}.{date.month:02d}.{date.day:02d}"
    # 开场：问候 + 后续几句
    intro_lines = []
    for x in intro:
        intro_lines += split_sentences(x)
    if not intro_lines:
        intro_lines = ["早上好，TapeOut 的兄弟姐妹们！"]
    greet = intro_lines[0]
    if "昆哥" not in greet:
        greet = re.sub(r"[！!。]*$", "，我是昆哥！", greet, count=1)
        intro_lines[0] = greet
    # 要点
    card_lines = []
    for it in items:
        it = clean(it)
        if not it: continue
        sents = split_sentences(it)
        card_lines.append(dict(say=sents[0], cards=[card_for(it)]))
        for s in sents[1:]:
            card_lines.append(dict(say=s, cards=[]))
    # 每个镜头最多 6 条要点
    scenes = [dict(kind="intro", chapter="早报", headline=[f"{date.month}月{date.day}日", "TapeOut 早报"],
                   sub=f"过去 24 小时 · {len(items)} 项进展", lines=intro_lines)]
    groups, g, n = [], [], 0
    for ln in card_lines:
        if ln["cards"] and n == 6:
            groups.append(g); g, n = [], 0
        g.append(ln); n += 1 if ln["cards"] else 0
    if g: groups.append(g)
    for k, g in enumerate(groups):
        title = "过去 24 小时" if len(groups) == 1 else f"过去 24 小时（{k+1}/{len(groups)}）"
        scenes.append(dict(kind="cards", chapter="生态进展", title=title, lines=g))
    outro_say = []
    for x in outro:
        outro_say += split_sentences(x)
    if not outro_say:
        outro_say = [slogan]
    scenes.append(dict(kind="outro", chapter="收尾", thanks="感谢每一位 Builder", slogan=slogan,
                       roll=list(dict.fromkeys(HANDLE.findall(text))) or "auto",
                       min_duration=max(8.0, 2.0 + 0.6 * len(HANDLE.findall(text))), lines=outro_say))
    return dict(meta=dict(series="TAPEOUT 早报", period=datestr, host="昆哥", tagline=f"{date.month}月{date.day}日早报"),
                scenes=scenes)


def to_yaml(spec, path):
    import yaml
    yaml.safe_dump(spec, open(path, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False, width=200)


if __name__ == "__main__":
    import sys
    src = sys.argv[1]
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", os.path.basename(src))
    d = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
    sp = parse(open(src, encoding="utf-8").read(), d)
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(src)[0] + ".yaml"
    to_yaml(sp, out)
    print(out)
