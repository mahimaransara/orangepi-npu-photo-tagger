#!/usr/bin/env python3
"""NPU photo tagger v2 (/usr/local/bin/npu-tagger.py, npu-tagger.timer hourly).

YOLOv5s (COCO, 80 classes) on the Allwinner A733 NPU over the images in the NAS `data` share;
results in /var/lib/npu-tagger/tags.db. Skips the private folder.
v2: big images are shrunk to 1600px with Pillow first (v1 was OOM-killed at 128M on large
design files); images over 60 MP are skipped.
"""
import os, re, sqlite3, subprocess, time
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
DATA = "/srv/dev-disk-by-uuid-cb678e8e-5e01-420b-b419-3e00c23d8ae9/data"
SKIP_DIRS = {"private", ".tmp.driveupload", "lost+found"}
EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
BIN = "/usr/local/bin/opi-yolov5"
MODEL = "/usr/local/share/opi-npu/yolov5.nb"
DB = "/var/lib/npu-tagger/tags.db"
WORK = "/tmp/opi-npu"
SMALL = WORK + "/small.jpg"
MAX_PER_RUN = int(os.environ.get("NPU_MAX", "400"))
MAX_BYTES = 60 * 2 ** 20
MAX_PIXELS = 60_000_000
SIDE = 1600
LINE = re.compile(r"^\s*\d+:\s*(\d+)%,\s*\[[^\]]*\],\s*(.+?)\s*$")


def db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, mtime REAL, size INTEGER, scanned REAL, ok INTEGER);
    CREATE TABLE IF NOT EXISTS tags(path TEXT, label TEXT, score INTEGER, n INTEGER, PRIMARY KEY(path, label));
    CREATE INDEX IF NOT EXISTS tags_label ON tags(label);
    """)
    return c


def images():
    for root, dirs, files in os.walk(DATA):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for f in files:
            if os.path.splitext(f)[1].lower() in EXTS:
                yield os.path.join(root, f)


def prepare(path):
    """Path the detector should read: the original if small JPEG/PNG/BMP, else a 1600px JPEG copy."""
    with Image.open(path) as im:
        w, h = im.size
        if w * h > MAX_PIXELS:
            return None
        if max(w, h) <= SIDE and im.format in ("JPEG", "PNG", "BMP"):
            return path
        if im.format == "JPEG":
            im.draft("RGB", (SIDE, SIDE))              # decode JPEGs at reduced size (fast, low RAM)
        im = im.convert("RGB")
        im.thumbnail((SIDE, SIDE))
        im.save(SMALL, "JPEG", quality=90)
    return SMALL


def detect(path):
    src = prepare(path)
    if src is None:
        return False, {}
    r = subprocess.run([BIN, MODEL, src], cwd=WORK, capture_output=True, text=True, timeout=30)
    tags = {}
    for line in (r.stdout + "\n" + r.stderr).splitlines():
        m = LINE.match(line)
        if m:
            score, label = int(m.group(1)), m.group(2).lower()
            s, n = tags.get(label, (0, 0))
            tags[label] = (max(s, score), n + 1)
    return r.returncode == 0, tags


def main():
    os.makedirs(WORK, exist_ok=True)
    c = db()
    known = {p: (m, s) for p, m, s in c.execute("SELECT path, mtime, size FROM files")}
    seen, todo = set(), []
    for p in images():
        seen.add(p)
        try:
            st = os.stat(p)
        except OSError:
            continue
        if st.st_size == 0 or st.st_size > MAX_BYTES:
            continue
        if known.get(p) != (st.st_mtime, st.st_size):
            todo.append((p, st))
    gone = set(known) - seen
    for p in gone:
        c.execute("DELETE FROM files WHERE path=?", (p,))
        c.execute("DELETE FROM tags WHERE path=?", (p,))
    done = 0
    for p, st in todo[:MAX_PER_RUN]:
        try:
            ok, tags = detect(p)
        except Exception:
            ok, tags = False, {}
        c.execute("DELETE FROM tags WHERE path=?", (p,))
        c.executemany("INSERT INTO tags VALUES(?,?,?,?)",
                      [(p, l, s, n) for l, (s, n) in tags.items()])
        c.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?)",
                  (p, st.st_mtime, st.st_size, time.time(), int(ok)))
        done += 1
        if done % 25 == 0:
            c.commit()
    c.commit()
    total = c.execute("SELECT COUNT(*) FROM files").fetchone()[0]
    print(f"{time.strftime('%F %T')} scanned {done}, removed {len(gone)}, "
          f"pending {max(0, len(todo) - done)}, indexed {total}", flush=True)


if __name__ == "__main__":
    main()
