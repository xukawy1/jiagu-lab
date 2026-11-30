"""Range-based partial reader for the HUST-OBC zip on ModelScope.

Avoids downloading the whole ~608 MB archive: fetches only the ZIP central
directory plus the members we actually need (label maps, sample glyphs).
Python standard library only.
"""

import argparse
import json
import os
import struct
import urllib.request
import zlib

SOURCE = "https://www.modelscope.cn/datasets/wpj2003/HUST-OBC/resolve/master/HUST-OBC.zip"
EOCD_SIG = b"PK\x05\x06"
EOCD64_SIG = b"PK\x06\x06"
LOC64_SIG = b"PK\x06\x07"
CEN_SIG = b"PK\x01\x02"
LOC_SIG = b"PK\x03\x04"


class RemoteZip:
    def __init__(self, url=SOURCE):
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req) as r:
            self.url = r.geturl()
            self.size = int(r.headers["Content-Length"])
        self._read_eocd()

    def fetch(self, start, length, timeout=30):
        end = min(start + length, self.size) - 1
        req = urllib.request.Request(self.url, headers={"Range": f"bytes={start}-{end}"})
        # A stalled CDN connection would otherwise block a worker forever.
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
        if len(data) != end - start + 1:
            raise IOError(f"short range read: {len(data)} vs {end - start + 1}")
        return data

    def _read_eocd(self):
        tail_len = min(65557, self.size)
        tail = self.fetch(self.size - tail_len, tail_len)
        pos = tail.rfind(EOCD_SIG)
        if pos < 0:
            raise ValueError("EOCD not found")
        eocd = tail[pos:]
        (
            _, disk, cd_disk, n_disk, n_total, cd_size, cd_offset, comment_len
        ) = struct.unpack("<IHHHHIIH", eocd[:22])

        if n_total == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF:
            loc_pos = tail.rfind(LOC64_SIG, 0, pos)
            if loc_pos < 0:
                raise ValueError("ZIP64 locator not found")
            off64 = struct.unpack("<Q", tail[loc_pos + 8 : loc_pos + 16])[0]
            z64 = self.fetch(off64, 56)
            if z64[:4] != EOCD64_SIG:
                raise ValueError("ZIP64 EOCD not found")
            fields = struct.unpack("<IQHHIIQQQQ", z64[:56])
            n_total = fields[7]
            cd_size = fields[8]
            cd_offset = fields[9]

        self.n_total = n_total
        self.cd_offset = cd_offset
        self.cd = self.fetch(cd_offset, cd_size)
        self.entries = self._parse_cd()

    def _parse_cd(self):
        out = []
        p = 0
        while p + 46 <= len(self.cd):
            if self.cd[p : p + 4] != CEN_SIG:
                break
            (_, _, _, flags, method, _, _, _, csize, usize, nlen, elen, clen,
             _, _, _, lho) = struct.unpack("<IHHHHHHIIIHHHHHII", self.cd[p : p + 46])
            raw_name = self.cd[p + 46 : p + 46 + nlen]
            if flags & 0x800:
                name = raw_name.decode("utf-8", "replace")
            else:
                try:
                    name = raw_name.decode("gbk")
                except UnicodeDecodeError:
                    name = raw_name.decode("cp437")
            extra = self.cd[p + 46 + nlen : p + 46 + nlen + elen]
            # ZIP64 extended information in the central directory
            extra_p = 0
            while extra_p + 4 <= len(extra):
                tag, sz = struct.unpack("<HH", extra[extra_p : extra_p + 4])
                body = extra[extra_p + 4 : extra_p + 4 + sz]
                q = 0
                if tag == 0x0001:
                    if usize == 0xFFFFFFFF and q + 8 <= len(body):
                        usize = struct.unpack("<Q", body[q : q + 8])[0]
                        q += 8
                    if csize == 0xFFFFFFFF and q + 8 <= len(body):
                        csize = struct.unpack("<Q", body[q : q + 8])[0]
                        q += 8
                    if lho == 0xFFFFFFFF and q + 8 <= len(body):
                        lho = struct.unpack("<Q", body[q : q + 8])[0]
                        q += 8
                    break
                extra_p += 4 + sz
            out.append({
                "name": name, "method": method, "csize": csize,
                "usize": usize, "lho": lho,
            })
            p += 46 + nlen + elen + clen
        return out

    def extract(self, entry, out_path):
        start = entry["lho"]
        head = self.fetch(start, 30)
        if head[:4] != LOC_SIG:
            raise ValueError("bad local header for " + entry["name"])
        nlen, elen = struct.unpack("<HH", head[26:30])
        data_start = start + 30 + nlen + elen
        raw = self.fetch(data_start, entry["csize"])
        if entry["method"] == 8:
            data = zlib.decompress(raw, -15)
        elif entry["method"] == 0:
            data = raw
        else:
            raise ValueError("unsupported compression " + str(entry["method"]))
        if len(data) != entry["usize"]:
            raise ValueError("size mismatch for " + entry["name"])
        os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
        with open(out_path, "wb") as f:
            f.write(data)
        return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["list", "stats", "extract"])
    ap.add_argument("--prefix", default="")
    ap.add_argument("--out", default="data/raw/hust-obc")
    ap.add_argument("--samples-per-source", type=int, default=40)
    ap.add_argument("--sources", default="L,X,Y+H")
    ap.add_argument("--skip-json", action="store_true")
    args = ap.parse_args()

    z = RemoteZip()
    print(f"size={z.size} entries={z.n_total} parsed={len(z.entries)}")

    if args.mode == "list":
        matches = [e for e in z.entries if e["name"].startswith(args.prefix)]
        print(f"matched={len(matches)}")
        for e in matches[:200]:
            print(f"{e['usize']:>10}  {e['name']}")
        return

    if args.mode == "stats":
        groups = {}
        jsons = []
        for e in z.entries:
            parts = e["name"].split("/")
            if len(parts) < 2:
                continue
            g = parts[1]
            groups.setdefault(g, {"files": 0, "bytes": 0, "dirs": 0})
            if e["name"].endswith("/"):
                groups[g]["dirs"] += 1
            else:
                groups[g]["files"] += 1
                groups[g]["bytes"] += e["usize"]
            if e["name"].lower().endswith(".json"):
                jsons.append(e["name"])
        print(json.dumps(groups, ensure_ascii=False, indent=2))
        print("json files:")
        for n in jsons[:80]:
            print(" ", n)
        return

    wanted = set(args.sources.split(","))
    selected = []
    if not args.skip_json:
        for e in z.entries:
            n = e["name"]
            if n.lower().endswith(".json") and "HUST-OBC/" in n:
                selected.append(e)
    counts = {}
    for e in z.entries:
        if "/undeciphered/" not in e["name"] or e["name"].endswith("/"):
            continue
        parts = e["name"].split("/")
        if len(parts) < 5:
            continue
        src = parts[2]
        if src not in wanted:
            continue
        if counts.get(src, 0) >= args.samples_per_source:
            continue
        counts[src] = counts.get(src, 0) + 1
        selected.append(e)
    print("sample counts:", counts, "selected:", len(selected), flush=True)
    manifest_path = os.path.join(args.out, "_manifest.json")
    manifest = []
    if os.path.exists(manifest_path):
        manifest = json.load(open(manifest_path, encoding="utf-8"))
    have = {m["source_path"] for m in manifest}
    for e in selected:
        if e["name"] in have:
            continue
        rel = e["name"].replace("/", "__")
        path = z.extract(e, os.path.join(args.out, rel))
        if path == "None":
            continue
        manifest.append({"source_path": e["name"], "local": path,
                         "size": os.path.getsize(path)})
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("manifest entries:", len(manifest))


if __name__ == "__main__":
    main()
