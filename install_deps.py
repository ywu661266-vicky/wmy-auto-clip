#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
install_deps.py — AI自动剪辑 v8-fast 依赖快速安装器
=================================================
为什么比裸 pip 快很多：
  · 优先用 uv（Rust 写的包管理器，比 pip 快 10~100 倍）；没装 uv 自动回退 pip
  · 走国内镜像（阿里云，已验证收录 faster-whisper），国内网络不卡；镜像失败自动回退官方 PyPI
  · 锁版本 faster-whisper==1.2.1 + av<19（av19 与 whisper 1.2.1 不兼容会崩）

用法（在「装了 Python 3.10+ 的电脑」上，双击或命令行都行）：
  python install_deps.py                  # 自动选 uv/pip + 国内镜像(阿里云)，装全套
  python install_deps.py --pretrain       # 装完顺手把 base 模型(145MB)预下载，首次剪不再等
  python install_deps.py --download       # 只把依赖 whl 抓到 ./deps_offline/（给离线机用）
  python install_deps.py --install-offline# 用 ./deps_offline/ 离线安装（断网机，几秒装完）
  python install_deps.py --no-mirror      # 直连官方 PyPI，不用国内镜像

说明：
  · 大众电脑没独显，默认装 CPU 版推理后端（ctranslate2），体积小、装得快。
  · 有 NVIDIA 独显想提速 10~20 倍：装完本脚本后，再单独装 ctranslate2 的 CUDA 版 wheel，
    之后跑 autoclip.py 加 --device cuda 即可（脚本已自动识别独显）。
  · 首次剪视频要下载语音模型：默认 base(145MB)，已自动走国内镜像(hf-mirror.com)，不用等国外源。
"""
import argparse
import os
import shutil
import subprocess
import sys

# 主镜像：阿里云（国内、已验证收录 faster-whisper）。失效时自动回退官方 PyPI。
MIRROR = "https://mirrors.aliyun.com/pypi/simple"
PYPI = "https://pypi.org/simple"
# 锁版本：faster-whisper 1.2.1 必须配 av<19，否则直接崩
BASE_DEPS = ["faster-whisper==1.2.1", "av<19", "pillow",
             "imageio-ffmpeg", "opencc-python-reimplemented"]


def pick_pip():
    """优先 uv，没有就回退 python -m pip。"""
    uv = shutil.which("uv")
    if uv:
        # uv 非 venv 下需 --system，行为等价于全局 pip install
        return [uv, "pip", "install", "--system", "--python", sys.executable]
    return [sys.executable, "-m", "pip", "install"]


def run(cmd):
    print(">> " + " ".join(cmd))
    rc = subprocess.call(cmd, env=dict(os.environ))
    return rc


def install(mirror=True):
    pip = pick_pip()
    cmd = list(pip)
    if mirror:
        cmd += ["-i", MIRROR]
    cmd += BASE_DEPS
    rc = run(cmd)
    # 主镜像失败（如某包未被镜像收录）→ 回退官方 PyPI 重装，保证能装上
    if rc != 0 and mirror:
        print("[!] 镜像源安装失败，自动回退官方 PyPI 重试…")
        cmd2 = list(pip) + ["-i", PYPI] + BASE_DEPS
        rc = run(cmd2)
    return rc


def download_offline(dest="deps_offline"):
    pip = pick_pip()
    cmd = list(pip) + ["-i", MIRROR, "-d", dest] + BASE_DEPS
    os.makedirs(dest, exist_ok=True)
    return run(cmd)


def install_offline(dest="deps_offline"):
    pip = pick_pip()
    cmd = list(pip) + ["--no-index", "--find-links", dest] + BASE_DEPS
    return run(cmd)


def pretrain(model_size="base"):
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
    try:
        from huggingface_hub import snapshot_download
        repo = f"Systran/faster-whisper-{model_size}"
        print(f"[预下载] {repo}（走国内镜像）…")
        snapshot_download(repo)
        print("[OK] 模型已缓存，首次剪视频不用再等下载")
    except Exception as e:
        print(f"[!] 模型预下载失败（不影响，首次剪时会自动下）：{e}")


def main():
    ap = argparse.ArgumentParser(description="AI自动剪辑 v8-fast 依赖快速安装器")
    ap.add_argument("--pretrain", action="store_true",
                    help="装完顺手预下载 base 模型(145MB)")
    ap.add_argument("--download", action="store_true",
                    help="只把 whl 抓到 deps_offline/（离线机用）")
    ap.add_argument("--install-offline", action="store_true",
                    help="用 deps_offline/ 离线安装（断网机几秒装完）")
    ap.add_argument("--no-mirror", action="store_true", help="不用国内镜像，直连官方 PyPI")
    ap.add_argument("--model", default="base", help="预下载模型大小 base/small")
    args = ap.parse_args()

    if args.download:
        sys.exit(0 if download_offline() == 0 else 1)
    if args.install_offline:
        sys.exit(0 if install_offline() == 0 else 1)

    rc = install(mirror=not args.no_mirror)
    if rc != 0:
        print("[X] 依赖安装失败，看上面报错。建议：先装 uv（pip install uv），再跑本脚本会快很多。")
        sys.exit(1)
    print("[OK] 依赖安装完成")
    if args.pretrain:
        pretrain(args.model)


if __name__ == "__main__":
    main()
