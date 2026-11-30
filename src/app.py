"""Double-click entry point for the packaged application.

The HTTP server is still the engine; this module is just the shell a Windows
user actually launches. It checks that the portable data folder is present,
picks a free loopback port, opens the browser, and keeps the console alive.

Run from source:   python src/app.py [--port 8771] [--no-browser]
Packaged:          JiaguLab.exe     [--port 8771] [--no-browser]
"""

import argparse
import os
import socket
import sys
import threading
import time
import webbrowser

from paths import ROOT, data as data_path

REQUIRED = (
    "corpus.json",
    "semantic.json",
    "fragments.json",
    "bronze/index.json",
)


def console_utf8():
    """Chinese status lines should not turn to mojibake in a fresh console."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace",
                               line_buffering=True)
        except (AttributeError, ValueError):
            pass


def check_data():
    missing = [p for p in REQUIRED if not os.path.isfile(data_path(p))]
    if not missing:
        return True
    print("数据不完整，程序无法启动。缺少：")
    for p in missing:
        print("  - " + os.path.join(ROOT, "data", *p.split("/")))
    print("请把 data 文件夹整体放在与本程序相同的目录下。")
    return False


def free_port(start):
    for port in range(start, start + 40):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", port))
            return port
        except OSError:
            continue
        finally:
            sock.close()
    raise RuntimeError("8771 到 %d 端口都被占用了" % (start + 39))


def main():
    console_utf8()
    ap = argparse.ArgumentParser(description="甲骨字形分析台")
    ap.add_argument("--port", type=int, default=0,
                    help="指定端口；默认从 8771 起找一个空闲端口")
    ap.add_argument("--no-browser", action="store_true",
                    help="只启动服务，不打开浏览器")
    args = ap.parse_args()

    if not check_data():
        if sys.stdin.isatty():
            input("按回车退出…")
        return 1

    port = args.port or free_port(8771)
    url = "http://127.0.0.1:%d/" % port

    # Import after the data check: server.py loads ~20 MB of JSON at import time.
    import server  # noqa: E402

    if server.D is None:
        print("[提示] 语义层未载入，推演功能会降级；检查 data/semantic.json。")

    httpd = server.ThreadingHTTPServer(("127.0.0.1", port), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True, name="http").start()

    print()
    print("  甲骨字形分析台已启动")
    print("  " + url)
    print("  服务只监听本机；关掉这个窗口即可退出。")
    print()
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception as exc:  # noqa: BLE001
            print("[提示] 没能自动打开浏览器，请手动访问上面的地址：", exc)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.shutdown()
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
