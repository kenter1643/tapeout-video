"""第一次运行时下载配音模型和字体（已经有了就跳过）。
国内网络下载 GitHub 慢的话，可以先设置代理：export GH_PROXY=https://ghfast.top/"""
import os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PROXY = os.environ.get("GH_PROXY", "")
FONTS = {w: f"https://github.com/notofonts/noto-cjk/raw/main/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-{w}.otf"
         for w in ("Black", "Bold", "Medium")}


def get(url, dest):
    tmp = dest + ".part"
    print("下载", os.path.basename(dest), "…", flush=True)
    urllib.request.urlretrieve(PROXY + url, tmp)
    os.replace(tmp, dest)


def main(engine="kokoro"):
    fd = os.path.join(ROOT, "fonts"); os.makedirs(fd, exist_ok=True)
    system_font = any(os.path.exists(os.path.join(d, "NotoSansCJK-Bold.ttc"))
                      for d in ("/usr/share/fonts/opentype/noto", "/usr/share/fonts/noto-cjk"))
    for w, u in FONTS.items():
        p = os.path.join(fd, f"NotoSansCJKsc-{w}.otf")
        if not os.path.exists(p) and not system_font:
            try:
                get(u, p)
            except Exception as e:  # 下载失败不中断，渲染时找不到字体会再提示
                print(f"字体下载失败（{e}），可设置 GH_PROXY 后重试")
    if engine in ("kokoro", "clone"):
        import voice
        if PROXY:
            voice.REL = PROXY + voice.REL
            voice.MODELS = {k: (PROXY + u if not u.startswith(PROXY) else u, n) for k, (u, n) in voice.MODELS.items()}
            voice.VOCOS = PROXY + voice.VOCOS
        voice.model_dir(engine)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "kokoro")
