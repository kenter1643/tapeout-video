# TapeOut 主持人视频生成器

```bash
git clone https://github.com/kenter1643/tapeout-video.git
cd tapeout-video && ./run.sh examples/2026-12-01.txt
```

把每天发在 X 上的早报原文，或者写好的月报剧本，生成竖屏视频（1080×1920，30fps）：昆哥头像、建设者卡片、配音、字幕、背景音乐、片尾名单，同时输出 .srt 字幕。

## 第一次使用

1. 安装 ffmpeg（只需一次）：`brew install ffmpeg`
2. 把火焰版昆哥头像存成 `assets/host.png`（jpg 的话改名 `host.jpg`，并改 config.yaml 里的 avatar）。不放也能跑，会用占位圆章。
3. 第一次运行会自动建 Python 环境、装依赖，并下载配音模型（约 350MB）和思源黑体字体，之后不再下载。国内下载 GitHub 慢的话，先运行 `export GH_PROXY=https://ghfast.top/`。

## 每天出早报

```bash
cd ~/Downloads/tapeout-video
# 1. 把 X 上发的早报原文存成 daily/日期.txt，比如 daily/2026-12-08.txt
# 2. 运行：
./run.sh daily/2026-12-08.txt
```

成片在 `output/2026-12-08.mp4`，字幕在 `output/2026-12-08.srt`。一期 1 分钟左右的早报，在 M 系列 Mac 上大约 1 分钟出片。

早报原文的写法照平时就行，程序会这样拆：

| 原文 | 画面 |
|---|---|
| 第一行问候、到第一个要点前的几行 | 开场：大头像 + 日期 + 「TapeOut 早报」 |
| 🔹 / • / - / 1. / 1️⃣ 开头的行 | 每行一张建设者卡片，第一个 @账号 做卡片标题 |
| 要点之后的几行 | 收尾：致谢 + 本期所有 @账号滚动 + 口号 |
| 含 Build First 的行 | 口号 |
| #话题 | 不显示、不念 |

## 想微调

- 运行 txt 时会在旁边生成同名 `.yaml` 剧本（如 `daily/2026-12-08.yaml`）。卡片文字、字幕、标题不满意就改它，再运行 `./run.sh daily/2026-12-08.yaml`。配音有缓存，只改画面不会重新合成。
- 先看排版不出片：`./run.sh daily/2026-12-08.txt --preview`，拼图在 `work/2026-12-08/preview/grid.jpg`。
- 某个词念错了：在 `config.yaml` 的 `pronounce` 里加一行，比如 `"@Blonskr": B神`。只改声音，不改字幕。
- 只重做某几个镜头：`./run.sh 剧本.yaml --only 2,3`
- 不要背景音乐：加 `--no-music`

## 用自己的声音

1. 安静环境录 10~15 秒，存成 `assets/voice_sample.m4a`。
2. 打开 `config.yaml`：把 `engine` 改成 `clone`，取消 `ref_audio`、`ref_text` 两行的注释，`ref_text` 改成录音里说的原话（一字不差）。
3. 第一次用会下载约 200MB 的克隆模型。比 AI 男声慢，一期早报大约多花几分钟。

## 月报 / 自定义剧本

照 `examples/2026-11-monthly.yaml` 的格式写剧本，然后 `./run.sh 剧本.yaml`。镜头类型有四种：

- `intro`：开场，大头像 + 两行大标题（headline）+ 一行小字（sub）
- `numbers`：标题 + 2×2 数字卡（numbers 写 value 和 label），数字会从 0 滚动上来
- `cards`：标题 + 建设者卡片。每句台词写 `say`（字幕），可选 `tts`（配音读法），`cards` 写成 `"@账号 | 一句话成果"`
- `outro`：致谢 + 滚动名单（roll: auto 会自动收集所有卡片里的 @账号，再加上 roll_extra）+ 口号

## 文件说明

```
run.sh               入口（自动建环境、检查模型、生成视频）
config.yaml          默认设置：头像、配音、读音
daily/               每天的早报原文 txt（和自动生成的 yaml）
examples/            示例：11 月月报剧本、12 月 1 日早报原文
assets/host.png      主持人头像（自己放）
output/              成片和字幕
work/                中间文件和缓存（可以随时删）
models/  fonts/      配音模型（Kokoro，Apache-2.0）、思源黑体（SIL OFL）
scripts/             程序代码
```

国内下载 GitHub 慢的话（只有切换到 clone 声音时才需要下载），先运行 `export GH_PROXY=https://ghfast.top/` 再运行。

## 许可证

本项目代码采用 [MIT 许可证](LICENSE)，可免费商用、修改和再分发，保留版权声明即可。

运行时自动下载的第三方资源不在本仓库里，各有自己的许可证：

- 配音模型 Kokoro-82M（[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 打包）：Apache-2.0
- 克隆声音模型 ZipVoice：代码为 Apache-2.0，但模型用 Emilia 数据集训练，该数据集为 CC BY-NC 4.0（非商用）。商用前请自行确认，默认的 Kokoro 配音不受影响
- 字体 思源黑体 / Noto Sans CJK：SIL Open Font License 1.1
