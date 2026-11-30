"""Local HTTP service for the oracle-bone analysis workbench.

Standard library only. Run: python src/server.py [--port 8771]
"""

import argparse
import json
import mimetypes
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import paths  # noqa: E402

ROOT = paths.ROOT

from corpus import Corpus  # noqa: E402
from decipher import Decipher  # noqa: E402
import llm  # noqa: E402
import providers  # noqa: E402

C = Corpus()
try:
    D = Decipher(C)
except Exception as exc:  # noqa: BLE001
    D = None
    print("[jiagu] semantic layer unavailable:", exc)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write("[jiagu] " + (fmt % args) + "\n")

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path):
        if not os.path.isfile(path):
            self.send_error(404)
            return
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # The front end is edited constantly during development; a stale cached
        # app.js silently produces results from an older scoring model.
        self.send_header("Cache-Control", "no-store, must-revalidate")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        q = parse_qs(u.query)
        one = lambda k, d=None: (q.get(k) or [d])[0]

        if path == "/api/stats":
            s = C.stats()
            if D:
                s["semantic"] = D.stats()["counts"]
            return self.send_json(s)
        if path == "/api/sources":
            return self.send_json(C.sources())
        if path == "/api/search":
            filters = {}
            for k in ("min_strokes", "min_components"):
                v = one(k)
                if v not in (None, ""):
                    try:
                        filters[k] = int(v)
                    except ValueError:
                        pass
            if one("max_symmetry"):
                try:
                    filters["max_symmetry"] = float(one("max_symmetry"))
                except ValueError:
                    pass
            return self.send_json({
                "results": C.search(one("q", ""), one("status", "all"),
                                    int(one("limit", "60")), **filters)
            })
        if path == "/api/detail":
            d = C.detail(one("key", ""))
            return self.send_json(d if d else {"error": "not found"},
                                  200 if d else 404)
        if path == "/api/candidates":
            return self.send_json({"results": C.candidates_for_unknown(
                one("key", ""), int(one("limit", "10")))})
        if path == "/api/samples":
            # Carries the bitmap so the picker can draw every glyph.
            return self.send_json({"results": C.samples(
                one("status", "undeciphered"), int(one("limit", "200")))})
        if path == "/api/semantic_stats":
            return self.send_json(D.stats() if D else {"error": "semantic layer not loaded"},
                                  200 if D else 503)
        if path == "/api/sentence_list":
            return self.send_json({"results": D.unknown_sentences(
                int(one("limit", "40"))) if D else []})
        if path == "/api/decipher":
            if not D:
                return self.send_json({"error": "semantic layer not loaded"}, 503)
            return self.send_json(D.analyze(
                key=one("key", ""), left=one("left", ""), right=one("right", ""),
                limit=int(one("limit", "5"))))
        if path == "/api/decipher_sentence":
            if not D:
                return self.send_json({"error": "semantic layer not loaded"}, 503)
            pos = one("pos")
            return self.send_json(D.analyze_sentence(
                one("id", ""), int(pos) if pos not in (None, "") else None,
                int(one("limit", "5"))))
        if path == "/api/llm_status":
            return self.send_json(llm.status())
        if path == "/api/llm_providers":
            # The whole vendor catalog, so the settings panel can be data-driven
            # instead of hard-coding one dropdown per vendor in the frontend.
            return self.send_json({"providers": providers.catalog()})
        if path == "/api/llm_config":
            return self.send_json(llm.public_config())
        if path == "/api/fragment":
            if not D:
                return self.send_json({"error": "semantic layer not loaded"}, 503)
            d = D.fragment_detail(one("id", ""))
            return self.send_json(d, 200 if "error" not in d else 404)
        if path.startswith("/rubbing/"):
            # Whole-bone rubbings: the frontend crops the target character out of
            # the full plate with CSS, so the reader sees the actual bone.
            name = unquote(path[len("/rubbing/"):])
            if "/" in name or "\\" in name or ".." in name:
                return self.send_error(403)
            return self.send_file(os.path.join(ROOT, "data", "raw", "obimd", "rubbing", name))
        if path.startswith("/facsimile/"):
            # Line-drawing facsimiles: clearer than a rubbing where the bone is
            # damaged, and the same coordinate space as the rubbing.
            name = unquote(path[len("/facsimile/"):])
            if "/" in name or "\\" in name or ".." in name:
                return self.send_error(403)
            return self.send_file(os.path.join(ROOT, "data", "raw", "obimd", "facsimile", name))
        if path.startswith("/image/"):
            name = unquote(path[len("/image/"):])
            if "/" in name or "\\" in name or ".." in name:
                return self.send_error(403)
            return self.send_file(os.path.join(ROOT, "data", "raw", "hust-obc", name))
        if path in ("/", "/index.html"):
            return self.send_file(os.path.join(ROOT, "web", "index.html"))
        if path in ("/app.js", "/style.css", "/favicon.png"):
            return self.send_file(os.path.join(ROOT, "web", path[1:]))
        return self.send_error(404)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path not in ("/api/analyze_bitmap", "/api/llm_review",
                          "/api/llm_config", "/api/llm_test", "/api/llm_models"):
            return self.send_error(404)
        length = int(self.headers.get("Content-Length", "0"))
        if length > 2_000_000:
            return self.send_json({"error": "payload too large"}, 413)
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if u.path == "/api/analyze_bitmap":
                bitmap = payload["bitmap"]
                results = C.candidates_for_bitmap(bitmap, int(payload.get("limit", 10)))
                return self.send_json({"results": results})
            if u.path == "/api/llm_config":
                return self.send_json({"ok": True,
                                       "config": llm.save_config(payload)})
            if u.path == "/api/llm_test":
                # Test the *pending* form values when given, so the user can
                # verify a key before committing it to disk.
                return self.send_json(llm.test(payload.get("config") or payload))
            if u.path == "/api/llm_models":
                # Best effort: not every gateway exposes /models, and failing
                # here is less interesting than what /api/llm_test would say.
                try:
                    return self.send_json({"models": llm.models(payload.get("config") or {})})
                except Exception as exc:  # noqa: BLE001
                    return self.send_json({"models": [], "error": str(exc)})
            analysis = payload.get("analysis") or payload
            return self.send_json(llm.review(analysis))
        except Exception as exc:
            return self.send_json({"error": str(exc)}, 400)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8771)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f" Jiagu Lab running at http://127.0.0.1:{args.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
