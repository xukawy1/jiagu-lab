"""Build a portable Windows distribution of Jiagu Lab.

The rubbings archive is 1.9 GB, so it is NOT embedded. The exe carries the
Python runtime and code; the small JSON indexes and the web UI are copied next
to it, and ``data/raw`` is linked (or copied by hand) beside them.

Run:  python tools/build_exe.py
      python tools/build_exe.py --no-link-raw
"""

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
BUILD = os.path.join(ROOT, "build")
ICON = os.path.join(ROOT, "assets", "jiagu.ico")

DATA_FILES = (
    "corpus.json",
    "semantic.json",
    "fragments.json",
    "bronze/index.json",
    "shape_benchmark.json",
    "llm_config.example.json",
)
HIDDEN = ("server", "corpus", "decipher", "llm", "providers", "paths",
          "scenario", "shapematch", "glyph", "charimg", "report", "analyze")


def ensure_icon():
    if not os.path.isfile(ICON):
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "make_icon.py")],
                       cwd=ROOT, check=True)


def run_pyinstaller():
    cmd = [sys.executable, "-m", "PyInstaller",
           "--noconfirm", "--clean", "--onefile",
           "--name", "JiaguLab",
           "--icon", ICON,
           "--distpath", DIST, "--workpath", BUILD, "--specpath", BUILD]
    for mod in HIDDEN:
        cmd += ["--hidden-import", mod]
    cmd.append(os.path.join(ROOT, "src", "app.py"))
    subprocess.run(cmd, cwd=ROOT, check=True)


def copy_payload():
    for rel in DATA_FILES:
        src = os.path.join(ROOT, "data", *rel.split("/"))
        if not os.path.isfile(src):
            print("[跳过] 缺少", rel)
            continue
        dst = os.path.join(DIST, "data", *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)

    src_web = os.path.join(ROOT, "web")
    dst_web = os.path.join(DIST, "web")
    if os.path.isdir(dst_web):
        shutil.rmtree(dst_web)
    shutil.copytree(src_web, dst_web,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def link_raw():
    """Junction keeps the 1.9 GB archive in one place on this machine.

    A junction is not portable to another computer; the release instructions
    tell the recipient to copy their own ``data/raw`` folder here instead.
    """
    src = os.path.join(ROOT, "data", "raw")
    dst = os.path.join(DIST, "data", "raw")
    if not os.path.isdir(src):
        print("[跳过] 源目录 data/raw 不存在")
        return
    if os.path.exists(dst):
        print("[跳过] dist/data/raw 已存在")
        return
    cmd = 'cmd /c mklink /J "%s" "%s"' % (dst, src)
    # cmd.exe speaks the local code page, not UTF-8; errors=replace keeps a
    # Chinese Windows message from killing the reader thread after a success.
    done = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode:
        print("[提示] 无法创建目录链接，请手动把 data/raw 复制到 dist/data/")
        print("       ", (done.stdout + done.stderr).strip()[:200])
    else:
        print("[链接] dist/data/raw -> data/raw")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-link-raw", action="store_true")
    args = ap.parse_args()

    ensure_icon()
    run_pyinstaller()
    copy_payload()
    if not args.no_link_raw:
        link_raw()

    exe = os.path.join(DIST, "JiaguLab.exe")
    if not os.path.isfile(exe):
        raise SystemExit("构建失败：没有生成 " + exe)
    size = os.path.getsize(exe) / 1024 / 1024
    print()
    print("完成：%s (%.1f MB)" % (exe, size))
    print("目录：%s" % DIST)
    print("运行：双击 JiaguLab.exe，或 JiaguLab.exe --no-browser")
    return 0


if __name__ == "__main__":
    sys.exit(main())
