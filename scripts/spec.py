"""读取并规范化视频剧本（YAML）。

剧本里每一句台词可以写成：
  - 一个字符串：只有字幕/配音，没有卡片
  - 一个字典：{say: 字幕, tts: 配音读法(可选), cards: [...] }
卡片可以写成 ["@handle", "一句话成果"]，也可以写成 "@handle | 一句话成果"。
"""
import yaml

KINDS = {"intro", "numbers", "cards", "outro"}

DEFAULT_META = dict(series="TAPEOUT 月报", period="", host="昆哥", tagline="建设者成绩单", avatar=None)
DEFAULT_VOICE = dict(engine="kokoro", sid=52, speed=1.08, ref_audio=None, ref_text=None, num_steps=4)


def _card(c):
    if isinstance(c, str):
        h, _, t = c.partition("|")
        return (h.strip(), t.strip())
    if isinstance(c, (list, tuple)) and len(c) == 2:
        return (str(c[0]).strip(), str(c[1]).strip())
    if isinstance(c, dict):
        return (str(c.get("handle", "")).strip(), str(c.get("text", "")).strip())
    raise ValueError(f"看不懂的卡片写法：{c!r}")


def _line(x):
    if isinstance(x, str):
        return dict(say=x.strip(), tts=None, cards=[])
    if isinstance(x, dict):
        say = x.get("say") or x.get("text")
        if not say:
            raise ValueError(f"台词缺少 say：{x!r}")
        return dict(say=str(say).strip(), tts=x.get("tts"), cards=[_card(c) for c in x.get("cards", []) or []])
    raise ValueError(f"看不懂的台词写法：{x!r}")


def load(path, defaults=None):
    """defaults：项目 config.yaml 里的 meta / voice / pronounce，剧本里写了的以剧本为准。"""
    if isinstance(path, dict):
        raw = path
    else:
        raw = yaml.safe_load(open(path, encoding="utf-8"))
    d = defaults or {}
    meta = {**DEFAULT_META, **(d.get("meta") or {}), **(raw.get("meta") or {})}
    voice = {**DEFAULT_VOICE, **(d.get("voice") or {}), **(raw.get("voice") or {})}
    raw["pronounce"] = {**(d.get("pronounce") or {}), **(raw.get("pronounce") or {})}
    if "music" not in raw and "music" in d:
        raw["music"] = d["music"]
    scenes = []
    for i, s in enumerate(raw.get("scenes") or []):
        kind = s.get("kind", "cards")
        if kind not in KINDS:
            raise ValueError(f"第 {i+1} 个镜头的 kind={kind} 不支持，只能是 {sorted(KINDS)}")
        lines = [_line(x) for x in s.get("lines") or []]
        if not lines:
            raise ValueError(f"第 {i+1} 个镜头没有台词")
        sc = dict(id=i + 1, kind=kind, chapter=s.get("chapter", ""), title=s.get("title", ""), lines=lines,
                  numbers=[(str(n["value"]), str(n["label"])) for n in s.get("numbers", []) or []],
                  headline=s.get("headline") or [meta["period"], meta["tagline"]],
                  sub=s.get("sub", ""), thanks=s.get("thanks", "感谢每一位 Builder"),
                  slogan=s.get("slogan", "Build First!"), roll=s.get("roll", "auto"),
                  min_duration=float(s.get("min_duration", 16 if kind == "outro" else 0)))
        if kind == "numbers" and not sc["numbers"]:
            raise ValueError(f"第 {i+1} 个镜头是 numbers，但没有 numbers 列表")
        scenes.append(sc)
    if not scenes:
        raise ValueError("剧本里没有镜头（scenes）")
    # 片尾名单：auto = 按出场顺序收集所有卡片里的 @账号，再加上 roll_extra
    handles = []
    for sc in scenes:
        for ln in sc["lines"]:
            for h, _ in ln["cards"]:
                if h.startswith("@") and h not in handles:
                    handles.append(h)
    for sc in scenes:
        if sc["kind"] == "outro":
            if sc["roll"] == "auto" or sc["roll"] is None:
                re_ = raw.get("roll_extra") or []
                if isinstance(re_, str): re_ = re_.split()
                extra = [h for h in re_ if h not in handles]
                sc["roll"] = handles + extra
            elif isinstance(sc["roll"], str):
                sc["roll"] = sc["roll"].split()
    return dict(meta=meta, voice=voice, pronounce=raw.get("pronounce") or {}, music=raw.get("music", True),
                scenes=scenes)
