"""配音：kokoro（AI 男声）或 clone（ZipVoice 零样本克隆，用主持人自己的录音）。

模型第一次用时从 GitHub 下载到 ~/.cache/tapeout-video/，之后复用。
每句配音按「文本+引擎+参数」做缓存，改字幕不改读法时不会重新合成。
"""
import hashlib, json, os, re, subprocess, tarfile, urllib.request
import numpy as np, soundfile as sf

CACHE = os.environ.get("TAPEOUT_MODELS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models")
REL = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
MODELS = {
    "kokoro": (f"{REL}/tts-models/kokoro-multi-lang-v1_0.tar.bz2", "kokoro-multi-lang-v1_0"),
    "clone": (f"{REL}/tts-models/sherpa-onnx-zipvoice-distill-zh-en-emilia.tar.bz2",
              "sherpa-onnx-zipvoice-distill-zh-en-emilia"),
}
VOCOS = f"{REL}/vocoder-models/vocos_24khz.onnx"

# 只影响配音、不影响字幕的读法替换（剧本里的 pronounce 会覆盖/补充这里）
PRONOUNCE = {
    "TapeOutWorld": "Tape Out World", "TapeOut": "Tape Out", "DeWEB": "D Web", "DeWeb": "D Web",
    "TapeRelay": "Tape Relay", "TapeStore": "Tape Store", "TapeTape": "Tape Tape", "TapeCircle": "Tape Circle",
    "YouTape": "You Tape", "TapeAI": "Tape A I", "TapeAPI": "Tape A P I", "TapeUP": "Tape Up",
    "TapeLaunch": "Tape Launch", "TapeLiquid": "Tape Liquid", "TapeFly": "Tape Fly", "TapeCode": "Tape Code",
    "TapeXO": "Tape X O", "TapeLock": "Tape Lock", "TapeSwarm": "Tape Swarm", "TapeMine": "Tape Mine",
    "OwlGate": "Owl Gate", "Fusebox": "Fuse box", "BEM": "B E M", "USDT": "U S D T", "NAND": "南德",
    "LATCH": "latch", "Gas": "gas", "Agent": "agent", "TAI": "T A I", "AI": "A I", "OKX": "O K X",
    "BSC": "B S C", "NFT": "N F T", "DAO": "dao", "Builder": "builder", "M5Stack": "M five stack",
    "Bruce": "布鲁斯", "Felix": "菲利克斯", "Keccak": "凯查克", "Tapeout": "Tape Out", "Siman": "西曼",
    "JQ": "J Q", "PoB": "P O B", "PoD": "P O D", "ITO": "I T O",
    "@Blonskr": "B神", "@xiaozhanyangx": "羊总", "@bitcoin2themars": "火星大哥", "@web3xJQ": "J Q",
    "@BruceBlue": "布鲁斯", "@TapeOutCF": "社区基金会", "@TapeOutWorld": "Tape Out 官方", "@tapeupio": "Tape Up",
    "@TapeAIAgent": "Tape A I", "@fruitfly_world": "Fruit Fly", "@RaccooonForge": "Raccoon Forge",
    "@TapeLaunch": "Tape Launch", "@EmberWorldX": "余烬世界", "@Fabx_global": "Fab X", "@SIMANLABS": "西曼 Labs",
    "@tapemineworld": "Tape Mine World", "@TAPELIQUID": "Tape Liquid", "@btc1668899": "B T C 1668899",
    "「": "", "」": "", "《": "", "》": "", "@": "",
}


def _fetch(url, dest):
    os.makedirs(CACHE, exist_ok=True)
    tmp = dest + ".part"
    print(f"下载 {url}", flush=True)
    urllib.request.urlretrieve(url, tmp)
    os.replace(tmp, dest)


def model_dir(engine):
    url, name = MODELS[engine]
    d = os.path.join(CACHE, name)
    if not os.path.isdir(d):
        tb = os.path.join(CACHE, name + ".tar.bz2")
        if not os.path.exists(tb):
            _fetch(url, tb)
        with tarfile.open(tb) as t:
            t.extractall(CACHE)
        os.remove(tb)
    if engine == "clone" and not os.path.exists(os.path.join(d, "vocos_24khz.onnx")):
        _fetch(VOCOS, os.path.join(d, "vocos_24khz.onnx"))
    return d


def speakable(text, extra=None):
    m = {**PRONOUNCE, **(extra or {})}
    keys = sorted(m, key=len, reverse=True)
    pat = re.compile("|".join(re.escape(k) for k in keys))
    return pat.sub(lambda x: m[x.group(0)], text)


def _load_ref(path):
    """任意音频（m4a/mp3/wav）转成 24k 单声道 float32。"""
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", "24000", "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(out, dtype=np.float32), 24000


class Voice:
    def __init__(self, cfg, pronounce=None, threads=2):
        import sherpa_onnx
        self.cfg, self.extra = cfg, pronounce or {}
        self.engine = cfg["engine"]
        if self.engine == "kokoro":
            d = model_dir("kokoro")
            c = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
                kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                    model=f"{d}/model.onnx", voices=f"{d}/voices.bin", tokens=f"{d}/tokens.txt",
                    data_dir=f"{d}/espeak-ng-data", dict_dir=f"{d}/dict",
                    lexicon=f"{d}/lexicon-us-en.txt,{d}/lexicon-zh.txt"), num_threads=threads),
                rule_fsts=f"{d}/date-zh.fst,{d}/number-zh.fst", max_num_sentences=1)
            self.tts = sherpa_onnx.OfflineTts(c)
            self.lex = set()
            for fn in ("lexicon-us-en.txt", "lexicon-gb-en.txt"):
                with open(f"{d}/{fn}", encoding="utf-8") as fh:
                    for row in fh:
                        self.lex.add(row.split(" ", 1)[0].lower())
        elif self.engine == "clone":
            if not cfg.get("ref_audio") or not cfg.get("ref_text"):
                raise SystemExit("clone 需要 voice.ref_audio（主持人录音）和 voice.ref_text（录音里说的原话）")
            d = model_dir("clone")
            c = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
                zipvoice=sherpa_onnx.OfflineTtsZipvoiceModelConfig(
                    tokens=f"{d}/tokens.txt", encoder=f"{d}/text_encoder_int8.onnx",
                    decoder=f"{d}/fm_decoder_int8.onnx", vocoder=f"{d}/vocos_24khz.onnx",
                    data_dir=f"{d}/espeak-ng-data", lexicon=f"{d}/pinyin.raw"), num_threads=threads))
            self.tts = sherpa_onnx.OfflineTts(c)
            self.ref, self.ref_sr = _load_ref(cfg["ref_audio"])
        elif self.engine != "none":
            raise SystemExit(f"voice.engine 只能是 kokoro / clone / none，现在是 {self.engine}")

    def fix_oov(self, text):
        """kokoro 会直接跳过词典里没有的英文词（比如很多 X 账号名）。
        拆开下划线 / 驼峰 / 数字后再查，还查不到就按字母念。"""
        if self.engine != "kokoro":
            return text
        def one(m):
            w = m.group(0)
            if w.lower() in self.lex:
                return w
            parts = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", w)
            out = []
            for p in parts:
                if p.isdigit() or p.lower() in self.lex:
                    out.append(p)
                else:
                    seg = self._segment(p.lower())
                    out.append(" ".join(seg) if seg else " ".join(p.upper()))
            return " ".join(out)
        return re.sub(r"[A-Za-z][A-Za-z0-9_]*", one, text)

    def _segment(self, w):
        """把连写的英文拆成词典里的词（最少片段），如 agentfly → agent fly。"""
        n = len(w); best = [None] * (n + 1); best[0] = []
        for i in range(1, n + 1):
            for j in range(max(0, i - 15), i):
                piece = w[j:i]
                if best[j] is not None and (len(piece) >= 3 or piece in ("go", "up", "my", "ai", "id", "of", "to", "in", "on", "x")) and piece in self.lex:
                    cand = best[j] + [piece]
                    if best[i] is None or len(cand) < len(best[i]):
                        best[i] = cand
        return best[n]

    def key(self, text):
        c = self.cfg
        sig = json.dumps([self.engine, text, c.get("sid"), c.get("speed"), c.get("ref_audio"), c.get("ref_text"),
                          c.get("num_steps")], ensure_ascii=False)
        return hashlib.sha1(sig.encode()).hexdigest()[:16]

    def synth(self, say, tts_text, outdir):
        """返回 (wav 路径, 秒数)。engine=none 时按字数估算时长，返回 None 路径。"""
        text = self.fix_oov(speakable(tts_text or say, self.extra)).replace("_", " ")
        if self.engine == "none":
            cjk = len(re.findall(r"[一-鿿]", say)); lat = len(re.findall(r"[A-Za-z0-9]+", say))
            return None, cjk * 0.23 + lat * 0.4 + 0.4
        fn = os.path.join(outdir, self.key(text) + ".wav")
        if os.path.exists(fn):
            return fn, sf.info(fn).duration
        c = self.cfg
        if self.engine == "kokoro":
            a = self.tts.generate(text, sid=int(c["sid"]), speed=float(c["speed"]))
        else:
            a = self.tts.generate(text, prompt_text=c["ref_text"], prompt_samples=self.ref.tolist(),
                                  sample_rate=self.ref_sr, speed=float(c["speed"]), num_steps=int(c["num_steps"]))
        x = np.array(a.samples, dtype=np.float32)
        nz = np.where(np.abs(x) > 0.01)[0]
        if len(nz):
            x = x[max(0, nz[0] - int(0.02 * a.sample_rate)): nz[-1] + int(0.04 * a.sample_rate)]
        sf.write(fn + ".part.wav", x, a.sample_rate)
        os.replace(fn + ".part.wav", fn)
        return fn, len(x) / a.sample_rate
