"""Telegram /find and /tags for the NPU photo tagger (/usr/local/bin/npu_find.py).

Hooked into opi_bot.py:  `import npu_find`  and, in the message loop before the shell hook,
`if npu_find.handle(m, send, api): continue`. Reads /var/lib/npu-tagger/tags.db read-only.
"""
import html, os, sqlite3, urllib.request, uuid

DB = "/var/lib/npu-tagger/tags.db"
DATA = "/srv/dev-disk-by-uuid-cb678e8e-5e01-420b-b419-3e00c23d8ae9/data"
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")


def _q(sql, args=()):
    if not os.path.exists(DB):
        return []
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def _send_photo(path, caption):
    token, chat = os.environ["BOT_TOKEN"], os.environ["CHAT_ID"]
    b = uuid.uuid4().hex
    with open(path, "rb") as f:
        img = f.read()
    ext = os.path.splitext(path)[1].lower().lstrip(".") or "jpg"
    parts = [
        f"--{b}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat}\r\n".encode(),
        f"--{b}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n".encode()
        + caption[:1000].encode() + b"\r\n",
        f"--{b}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"photo.{ext}\"\r\n"
        f"Content-Type: application/octet-stream\r\n\r\n".encode() + img + b"\r\n",
        f"--{b}--\r\n".encode(),
    ]
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendPhoto", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    urllib.request.urlopen(req, timeout=60).read()


def handle(m, send, api):
    words = (m.get("text") or "").split()
    if not words:
        return False
    cmd = words[0].split("@")[0].lower()
    if cmd == "/tags":
        files = _q("SELECT COUNT(*), COALESCE(SUM(ok), 0) FROM files")
        rows = _q("SELECT label, COUNT(*) FROM tags GROUP BY label ORDER BY 2 DESC LIMIT 30")
        n, ok = files[0] if files else (0, 0)
        body = "\n".join(f"{c:>5}  {html.escape(l)}" for l, c in rows) or "(තාම tags නෑ)"
        send(f"🧠 <b>NPU photo tags</b>\nScan කළ photos: {n} (OK {ok})\n<pre>{body}</pre>\n"
             f"හොයන්න: <code>/find dog</code>")
        return True
    if cmd == "/find":
        label = " ".join(words[1:]).lower().strip()
        if not label:
            send("භාවිතය: <code>/find dog</code>  ·  තියෙන tags බලන්න: /tags")
            return True
        total = _q("SELECT COUNT(*) FROM tags WHERE label=?", (label,))[0][0] if os.path.exists(DB) else 0
        rows = _q("SELECT path, score FROM tags WHERE label=? ORDER BY score DESC LIMIT 15", (label,))
        if not rows:
            send(f"'{html.escape(label)}' තියෙන photos හම්බුනේ නෑ. /tags බලන්න.")
            return True
        lines = "\n".join(f"{s:>3}%  {html.escape(os.path.relpath(p, DATA))}" for p, s in rows)
        send(f"🔎 <b>{html.escape(label)}</b>: photos {total}ක් (හොඳම 15)\n<pre>{lines}</pre>")
        sent = 0
        for p, s in rows:
            if sent >= 3:
                break
            try:
                if p.lower().endswith(PHOTO_EXT) and os.path.getsize(p) < 10 * 2 ** 20:
                    _send_photo(p, f"{label} {s}% · {os.path.relpath(p, DATA)}")
                    sent += 1
            except Exception:
                pass
        return True
    return False
