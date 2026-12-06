#!/usr/bin/env python3
"""TapeOut 主持人视频生成器：剧本 YAML → 竖屏成片（配音 + 字幕 + 背景音乐）+ SRT 字幕。

用法：
  python3 make_video.py 剧本.yaml -o 成片.mp4                 # 完整生成
  python3 make_video.py 剧本.yaml --preview                    # 只出每个镜头的关键帧和拼图，先检查排版
  python3 make_video.py 剧本.yaml -o 成片.mp4 --avatar 头像.png  # 换主持人头像
  python3 make_video.py 剧本.yaml -o 成片.mp4 --voice clone --ref-audio 录音.m4a --ref-text "录音里的原话"
  python3 make_video.py 剧本.yaml -o 成片.mp4 --voice none     # 无配音（按字数估时长）
  python3 make_video.py 剧本.yaml -o 成片.mp4 --only 3,5        # 只重渲第 3、5 个镜头（其余用缓存）
"""
import argparse, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import spec as S  # noqa: E402

LEAD, GAP, TAIL, FPS = 0.45, 0.28, 0.7, 30


def plan_timeline(scenes, durs):
    plans, t = [], 0.0
    for sc in scenes:
        lead = 1.0 if sc["kind"] == "intro" else LEAD
        cur, spans = lead, []
        for d in durs[sc["id"]]:
            spans.append((cur, d)); cur += d + GAP
        dur = max(cur - GAP + TAIL, sc["min_duration"])
        dur = round(dur * FPS) / FPS
        plans.append(dict(sc=sc, start=t, dur=dur, spans=spans))
        t += dur
    return plans


def _render(args):
    import renderer
    plan, i, n, meta, out = args
    t = time.time(); renderer.render_scene(plan, i, n, meta, out)
    return i, time.time() - t


def mix_audio(plans, files, out, music=True):
    import numpy as np, soundfile as sf
    SR = 44100
    total = sum(p["dur"] for p in plans)
    N = int(total * SR) + SR
    voice = np.zeros(N)
    for p in plans:
        for (s, _), fn in zip(p["spans"], files[p["sc"]["id"]]):
            if not fn:
                continue
            a, sr = sf.read(fn)
            if a.ndim > 1: a = a[:, 0]
            if sr != SR:
                a = np.interp(np.arange(0, len(a), sr / SR), np.arange(len(a)), a)
            i = int((p["start"] + s) * SR)
            voice[i:i + len(a)] += a[:N - i]
    if np.abs(voice).max() > 0:
        voice = voice / np.abs(voice).max() * 0.92
    mus = np.zeros(N)
    if music:
        t = np.arange(N) / SR
        beat = 60 / 100; bar = beat * 4
        chords = [[220.0, 277.18, 329.63], [196.0, 246.94, 293.66], [174.61, 220.0, 261.63], [196.0, 246.94, 329.63]]
        for k in range(int(total / bar) + 2):
            s, e = int(k * bar * SR), min(int((k + 1) * bar * SR), N)
            if s >= N: break
            tt = t[s:e] - k * bar
            env = np.minimum(1, tt / 0.4) * np.minimum(1, (bar - tt) / 0.4)
            for f in chords[k % 4]:
                mus[s:e] += 0.05 * env * (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt))
        for k in range(int(total / beat) + 1):
            s, L = int(k * beat * SR), int(0.25 * SR)
            if s + L >= N: break
            tt = np.arange(L) / SR
            mus[s:s + L] += 0.35 * np.sin(2 * np.pi * (50 + 80 * np.exp(-tt * 30)) * tt) * np.exp(-tt * 12)
        mus /= np.abs(mus).max()
        fi, fo = int(1.5 * SR), int(3 * SR)
        mus[:fi] *= np.linspace(0, 1, fi); mus[-fo:] *= np.linspace(1, 0, fo)
        env = np.convolve(np.abs(voice), np.ones(4410) / 4410, "same")
        mus *= 0.22 * (1 - 0.6 * np.clip(env / 0.04, 0, 1))
    mix = voice + mus
    peak = np.abs(mix).max()
    if peak > 0: mix /= peak * 1.05
    sf.write(out, np.stack([mix, mix], 1), SR)


def srt(plans, path):
    def ts(x):
        ms = int(round(x * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    k, out = 1, []
    for p in plans:
        for ln, (s, d) in zip(p["sc"]["lines"], p["spans"]):
            a = p["start"] + s
            out.append(f"{k}\n{ts(a)} --> {ts(a + d + 0.2)}\n{ln['say']}\n"); k += 1
    open(path, "w", encoding="utf-8").write("\n".join(out))


def main():
    ap = argparse.ArgumentParser(description="TapeOut 主持人视频生成器")
    ap.add_argument("script")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--work", default=None, help="中间文件目录（默认：剧本同名 _work 目录）")
    ap.add_argument("--preview", action="store_true")
    ap.add_argument("--avatar")
    ap.add_argument("--voice", choices=["kokoro", "clone", "none"])
    ap.add_argument("--ref-audio"); ap.add_argument("--ref-text")
    ap.add_argument("--speed", type=float)
    ap.add_argument("--no-music", action="store_true")
    ap.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    ap.add_argument("--only", help="只重渲这些镜头号，逗号分隔")
    a = ap.parse_args()

    import yaml
    root = os.path.abspath(os.path.join(HERE, ".."))
    cfg_path = os.path.join(root, "config.yaml")
    cfg = yaml.safe_load(open(cfg_path, encoding="utf-8")) if os.path.exists(cfg_path) else {}
    # 配置里的相对路径（头像、录音）相对项目根目录
    for sec, key in (("meta", "avatar"), ("voice", "ref_audio")):
        v_ = (cfg.get(sec) or {}).get(key)
        if v_ and not os.path.isabs(v_):
            cfg[sec][key] = os.path.join(root, v_)
    script = a.script
    if not os.path.exists(script):
        sys.exit(f"找不到文件：{script}\n"
                 f"先把早报原文存成这个文件再运行，或者先用示例试一下：./run.sh examples/2026-12-01.txt")
    if script.lower().endswith((".txt", ".md")):
        import zaobao, datetime, re as _re
        m = _re.search(r"(\d{4})-(\d{2})-(\d{2})", os.path.basename(script))
        d = datetime.date(*map(int, m.groups())) if m else None
        y = os.path.splitext(script)[0] + ".yaml"
        zaobao.to_yaml(zaobao.parse(open(script, encoding="utf-8").read(), d), y)
        print("早报原文已转成剧本：", y, "（想微调卡片文字就改它，再用它重新运行）")
        script = y
    sp = S.load(script, cfg)
    a.script = script
    base = os.path.splitext(os.path.abspath(a.script))[0]
    name = os.path.basename(base)
    work = a.work or os.path.join(root, "work", name)
    os.makedirs(os.path.join(work, "vo"), exist_ok=True); os.makedirs(os.path.join(work, "scenes"), exist_ok=True)
    meta, voice_cfg = sp["meta"], sp["voice"]
    sdir = os.path.dirname(os.path.abspath(a.script))
    if a.avatar: meta["avatar"] = a.avatar
    if meta.get("avatar") and not os.path.isabs(meta["avatar"]):
        meta["avatar"] = os.path.join(sdir, meta["avatar"])
    if not meta.get("avatar") or not os.path.exists(meta["avatar"]):
        for c in ("host.png", "host.jpg"):
            p = os.path.join(HERE, "..", "assets", c)
            if os.path.exists(p): meta["avatar"] = p; break
        else:
            print("提示：没有主持人头像，用占位圆章。加 --avatar 头像.png 换上。")
            meta["avatar"] = None
    if a.voice: voice_cfg["engine"] = a.voice
    if a.ref_audio: voice_cfg["ref_audio"] = a.ref_audio
    if a.ref_text: voice_cfg["ref_text"] = a.ref_text
    if a.speed: voice_cfg["speed"] = a.speed
    if voice_cfg.get("ref_audio") and not os.path.isabs(voice_cfg["ref_audio"]):
        voice_cfg["ref_audio"] = os.path.join(sdir, voice_cfg["ref_audio"])

    from voice import Voice
    eng = "none" if a.preview and voice_cfg["engine"] != "none" and not os.listdir(os.path.join(work, "vo")) else voice_cfg["engine"]
    v = Voice({**voice_cfg, "engine": eng}, sp["pronounce"], threads=os.cpu_count() or 2)
    durs, files = {}, {}
    t0 = time.time()
    n_lines = sum(len(sc["lines"]) for sc in sp["scenes"])
    k = 0
    for sc in sp["scenes"]:
        durs[sc["id"]], files[sc["id"]] = [], []
        for ln in sc["lines"]:
            fn, d = v.synth(ln["say"], ln["tts"], os.path.join(work, "vo"))
            durs[sc["id"]].append(d); files[sc["id"]].append(fn)
            k += 1
            print(f"\r配音 {k}/{n_lines}", end="", flush=True)
    print(f"  ({time.time()-t0:.0f}s)")
    plans = plan_timeline(sp["scenes"], durs)
    n = len(plans)
    total = sum(p["dur"] for p in plans)
    print(f"共 {n} 个镜头，{total:.1f} 秒")

    if a.preview:
        import renderer
        from PIL import Image
        pdir = os.path.join(work, "preview"); os.makedirs(pdir, exist_ok=True)
        ims = []
        for i, p in enumerate(plans):
            fn = os.path.join(pdir, f"{i+1:02d}.jpg"); renderer.preview(p, i, n, meta, fn); ims.append(fn)
        cols = min(5, n); rows = (n + cols - 1) // cols
        g = Image.new("RGB", (360 * cols, 640 * rows))
        for i, fn in enumerate(ims):
            g.paste(Image.open(fn).resize((360, 640)), ((i % cols) * 360, (i // cols) * 640))
        g.save(os.path.join(pdir, "grid.jpg"), quality=85)
        print("预览：", os.path.join(pdir, "grid.jpg"))
        return

    only = {int(x) for x in a.only.split(",")} if a.only else None
    sig = json.dumps([[p["dur"], p["spans"]] for p in plans]) + json.dumps(meta, default=str)
    jobs = []
    for i, p in enumerate(plans):
        out = os.path.join(work, "scenes", f"sc{i+1:02d}.mp4")
        stamp = out + ".sig"
        key = json.dumps([sig, p["sc"]], ensure_ascii=False, default=str)
        fresh = os.path.exists(out) and os.path.exists(stamp) and open(stamp).read() == key
        if (only is None and not fresh) or (only is not None and (i + 1 in only or not os.path.exists(out))):
            jobs.append(((p, i, n, meta, out), stamp, key))
    t0 = time.time()
    with ProcessPoolExecutor(a.jobs) as ex:
        for (i, dt), (_, stamp, key) in zip(ex.map(_render, [j[0] for j in jobs]), jobs):
            open(stamp, "w").write(key)
            print(f"镜头 {i+1}/{n} 完成（{dt:.0f}s）", flush=True)
    print(f"渲染 {len(jobs)} 个镜头用时 {time.time()-t0:.0f}s")

    mix = os.path.join(work, "mix.wav")
    mix_audio(plans, files, mix, music=sp["music"] and not a.no_music)
    lst = os.path.join(work, "list.txt")
    open(lst, "w").write("".join(f"file '{os.path.join(work, 'scenes', f'sc{i+1:02d}.mp4')}'\n" for i in range(n)))
    os.makedirs(os.path.join(root, "output"), exist_ok=True)
    out = a.out or os.path.join(root, "output", name + ".mp4")
    vid = os.path.join(work, "video.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", vid], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", vid, "-i", mix, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", out + ".part.mp4"], check=True)
    os.replace(out + ".part.mp4", out)
    srt(plans, os.path.splitext(out)[0] + ".srt")
    print("成片：", out)


if __name__ == "__main__":
    main()
