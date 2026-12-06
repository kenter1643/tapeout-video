#!/usr/bin/env bash
# TapeOut 主持人视频生成器
#   ./run.sh 早报原文.txt            每日早报（X 上发的原文，存成 txt）
#   ./run.sh 剧本.yaml               月报等自定义剧本
#   ./run.sh xxx --preview           先出关键帧拼图检查排版
set -e
cd "$(dirname "$0")"
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "没找到 ffmpeg，请先运行：brew install ffmpeg"; exit 1
fi
if [ ! -x .venv/bin/python ]; then
  echo "第一次运行：创建 Python 环境并安装依赖…"
  python3 -m venv .venv
  .venv/bin/pip install -q --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple || true
  .venv/bin/pip install -q -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple \
    || .venv/bin/pip install -q -r requirements.txt
fi
ENGINE=$(.venv/bin/python -c "import yaml;print((yaml.safe_load(open('config.yaml')).get('voice') or {}).get('engine','kokoro'))")
for a in "$@"; do case "$a" in clone|kokoro|none) ENGINE="$a";; esac; done
.venv/bin/python scripts/fetch_assets.py "$ENGINE"
exec .venv/bin/python scripts/make_video.py "$@"
