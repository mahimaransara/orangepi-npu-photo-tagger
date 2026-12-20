# NPU Photo Tagger for Orange Pi 4 Pro (Allwinner A733)

Uses the **3 TOPS NPU** of the Orange Pi 4 Pro to tag every photo on my NAS with the objects in it (YOLOv5s, 80 COCO classes such as person, dog, car, cow ...) and lets me search them from **Telegram**: `/find dog` returns the best matches and sends the top 3 photos.

Everything runs locally on the board: no cloud, no internet needed.

## How it works

```
NAS data share ──> npu_tagger.py (hourly systemd timer)
                     ├─ skip unchanged files (mtime + size), private folder, temp folders
                     ├─ big images -> 1600 px JPEG copy with Pillow (low RAM)
                     ├─ opi-yolov5 binary + yolov5.nb model on the NPU
                     └─ results -> SQLite /var/lib/npu-tagger/tags.db
Telegram /find, /tags ──> npu_find.py (hooked into the control bot) ──> reads tags.db read-only
```

- `npu_tagger.py`: incremental scanner. Only new/changed images are processed, deleted files are removed from the DB, at most `NPU_MAX` (default 400) images per run so a run never takes over the board.
- `npu_find.py`: `/tags` (tag counts) and `/find <label>` (top 15 paths + top 3 photos as Telegram images). Plugged into [orangepi-telegram-bot](https://github.com/mahimaransara/orangepi-telegram-bot).

## Getting the NPU working

1. Use Orange Pi's ai-sdk YOLOv5 example for the A733 (Vivante NPU, `.nb` network binary).
2. It needed to be rebuilt **on the board** against the installed OpenCV (4.6 on Debian 12).
3. The built binary is installed as `/usr/local/bin/opi-yolov5`, the model as `/usr/local/share/opi-npu/yolov5.nb`. The tagger parses its text output (`N: score%, [box], label`).

## Install

```bash
sudo apt install python3-pil
sudo cp npu_tagger.py /usr/local/bin/npu-tagger.py
sudo cp npu_find.py /usr/local/bin/
sudo cp npu-tagger.service npu-tagger.timer /etc/systemd/system/
sudo systemctl enable --now npu-tagger.timer
```

Edit `DATA` (your photo folder) and `SKIP_DIRS` at the top of `npu_tagger.py`.

## Problems I hit and how they were fixed

| Problem | Fix |
|---|---|
| v1 was **OOM-killed** (128 MB memory limit) on large PSD/PNG design files | v2 shrinks big images to 1600 px first; JPEGs are decoded at reduced size with `draft()`; images over 60 MP or 60 MB are skipped |
| Full rescans were slow | Incremental scan using mtime + size in SQLite |
| Private files should never be scanned or sent to chat | The private folder and hidden/temp folders (e.g. Google Drive `.tmp.driveupload`) are skipped |
| Telegram photo size limit | Only photos under 10 MB are sent; the rest are listed by path |

Part of my [Orange Pi 4 Pro homelab](https://github.com/mahimaransara/orangepi-4-pro-homelab).
