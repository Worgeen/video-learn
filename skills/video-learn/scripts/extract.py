import sys, os, json, hashlib, subprocess, math, shutil, tempfile
from pathlib import Path

# Settings: ~/.claude/video-learn.json (written by the skill after the user agrees),
# overridable by env vars. Loaded before the heavy imports so hf_home takes effect.
CONFIG_PATH = Path(os.environ.get("VLEARN_CONFIG") or Path.home() / ".claude" / "video-learn.json")
try:
    CFG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
except (OSError, ValueError):
    CFG = {}


def setting(env, key, default=None):
    return os.environ.get(env) or CFG.get(key) or default


# The user makes these choices during setup (SKILL.md, Step 0). Stop before any work if one
# is missing, so a first run cannot silently pick a speech model or engine for them.
_missing = [k for k in ("python", "native_language", "asr") if not CFG.get(k)]
if __name__ == "__main__" and _missing:
    sys.exit(f"SETUP NEEDED: {CONFIG_PATH.as_posix()} lacks {', '.join(_missing)}. "
             "Follow Step 0 of SKILL.md and let the user answer; environment variables do not replace it.")

if setting("HF_HOME", "hf_home"):
    os.environ["HF_HOME"] = setting("HF_HOME", "hf_home")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from xml.sax.saxutils import escape
from PIL import Image, ImageDraw
from scenedetect import open_video, SceneManager
from scenedetect.detectors import ContentDetector
from rapidocr_onnxruntime import RapidOCR
from asr import GpuError, build_glossary, transcribe

# Work folder (temporary files); defaults to the OS temp folder.
OUT_ROOT = Path(setting("VLEARN_OUT", "work_dir") or tempfile.gettempdir()).expanduser().resolve()
_ff = setting("VLEARN_FFMPEG", "ffmpeg")
FFMPEG = (_ff if _ff and (Path(_ff).is_file() or shutil.which(_ff)) else None) or shutil.which("ffmpeg")
MAX_HEIGHT = int(setting("VLEARN_MAX_HEIGHT", "max_height", 720))
# Permanent notes folder; defaults to ~/Documents/video-learn.
KNOWLEDGE_ROOT = Path(setting("VLEARN_KNOWLEDGE", "notes_dir")
                      or Path.home() / "Documents" / "video-learn").expanduser()


def secs(tc):
    # scenedetect >=0.7 uses .seconds; older versions use get_seconds()
    v = getattr(tc, "seconds", None)
    return float(v) if v is not None else tc.get_seconds()


def is_url(s):
    return s.lower().startswith(("http://", "https://"))


def download(url, out_dir):
    """Download a video URL (YouTube, Shorts, Instagram Reels, ...) with yt-dlp.
    Returns (local_path, metadata dict)."""
    from yt_dlp import YoutubeDL
    opts = {
        "format": f"bv*[height<={MAX_HEIGHT}]+ba/b[height<={MAX_HEIGHT}]/bv*+ba/b",
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / "source.%(ext)s"),
        "ffmpeg_location": str(Path(FFMPEG).parent),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
    }
    # Optional login cookies (Instagram often requires them):
    #   VLEARN_COOKIES_BROWSER=firefox   or   VLEARN_COOKIES_FILE=D:/path/cookies.txt
    if os.environ.get("VLEARN_COOKIES_BROWSER"):
        opts["cookiesfrombrowser"] = (os.environ["VLEARN_COOKIES_BROWSER"],)
    if os.environ.get("VLEARN_COOKIES_FILE"):
        opts["cookiefile"] = os.environ["VLEARN_COOKIES_FILE"]
    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Exception as e:
        sys.exit(f"ERROR: download failed ({type(e).__name__}: {e})\n"
                 "HINT: if the video is private/age-restricted or Instagram asks to log in, "
                 "re-run with VLEARN_COOKIES_BROWSER=firefox (or edge/chrome) or VLEARN_COOKIES_FILE=<cookies.txt>.")
    if info.get("_type") == "playlist" and info.get("entries"):
        info = next(e for e in info["entries"] if e)
    dl = (info.get("requested_downloads") or [{}])[0]
    path = Path(dl.get("filepath") or dl.get("_filename") or "")
    if not path.is_file():
        found = sorted(out_dir.glob("source.*"))
        if not found:
            sys.exit("ERROR: download finished but no video file was found.")
        path = found[0]
    desc = (info.get("description") or "").strip()
    # Handle: YouTube -> "@channel" (uploader_id); Instagram -> username (channel).
    handle = ""
    for k in ("uploader_id", "channel", "uploader"):
        v = str(info.get(k) or "").strip()
        if v and not v.isdigit():
            handle = v
            break
    handle = handle.lstrip("@").replace(" ", "")
    # Title: Instagram titles are generic ("Video by x"), so use the caption's first line.
    title = (info.get("title") or "").strip()
    if info.get("extractor_key", "").lower().startswith("instagram") or not title:
        first = next((l.strip() for l in desc.splitlines() if l.strip()), "")
        title = first or f"Post {info.get('id') or ''}".strip()
    meta = {
        "handle": handle,
        "folder_title": title,
        "url": info.get("webpage_url") or url,
        "title": info.get("title") or "",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "upload_date": info.get("upload_date") or "",
        "description": desc[:1500] + ("..." if len(desc) > 1500 else ""),
    }
    return path, meta


def main(source, resume=False):
    if not FFMPEG:
        sys.exit("ERROR: ffmpeg not found. Set \"ffmpeg\" in ~/.claude/video-learn.json or add it to PATH.")
    meta = None
    key = source.strip() if is_url(source) else str(Path(source).resolve())
    if not is_url(source) and not Path(key).is_file():
        sys.exit(f"ERROR: file not found: {key}")
    vid_hash = hashlib.md5(key.encode()).hexdigest()[:8]
    out_dir = OUT_ROOT / f"vlearn_{vid_hash}"
    # --resume: reuse the video that a run stopped by a GPU failure already downloaded.
    saved = out_dir / "resume.json"
    saved_data = json.loads(saved.read_text(encoding="utf-8")) if resume and saved.is_file() else None
    if saved_data and not Path(saved_data["video"]).is_file():
        saved_data = None
    if out_dir.exists() and not saved_data:
        shutil.rmtree(out_dir)  # avoid stale frames/grids from a previous run
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    if saved_data:
        vpath, meta = Path(saved_data["video"]), saved_data["meta"]
    elif is_url(source):
        vpath, meta = download(source.strip(), out_dir)
    else:
        vpath = Path(key)

    # 1. Detect Scenes (cuts & visual shifts)
    video = open_video(str(vpath))
    sm = SceneManager()
    sm.add_detector(ContentDetector(threshold=27.0))
    sm.detect_scenes(video)
    scene_list = sm.get_scene_list()
    if not scene_list:
        scene_list = [(video.base_timecode, video.base_timecode + video.duration)]

    # 2. Extract 1 compressed keyframe per scene + run local OCR
    ocr_engine = RapidOCR()
    scenes_data = []
    for idx, (start, end) in enumerate(scene_list, 1):
        mid = (secs(start) + secs(end)) / 2.0
        img_path = frames_dir / f"scene_{idx:03d}.jpg"
        subprocess.run([
            FFMPEG, "-y", "-ss", f"{mid:.2f}", "-i", str(vpath),
            "-frames:v", "1", "-vf", "scale=512:-2", "-q:v", "5", str(img_path)
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        ocr_text = ""
        if img_path.exists():
            res, _ = ocr_engine(str(img_path))
            if res:
                ocr_text = " | ".join([line[1] for line in res])

        scenes_data.append({
            "id": idx,
            "start": secs(start),
            "end": secs(end),
            "img": img_path,
            "ocr": ocr_text
        })

    # 3. Transcribe Audio: with the engine the user chose at setup. If the GPU engine fails, stop and ask
    #    (skipped gracefully if no audio). The glossary of names from the title, caption and
    #    on-screen text helps the model spell rare names; the language is auto-detected.
    transcript_segs, lang = [], ""
    try:
        prompt = build_glossary(meta["title"] if meta else "",
                                meta["description"] if meta else "",
                                [s["ocr"] for s in scenes_data])
        transcript_segs, lang = transcribe(vpath, out_dir, FFMPEG, setting, prompt)
    except GpuError as e:
        saved.write_text(json.dumps({"video": str(vpath), "meta": meta}), encoding="utf-8")
        print(f"GPU FAILED: {e}\n"
              "ASK THE USER: continue on the CPU, or try to fix the graphics card? "
              "Then run the same command with --resume.", file=sys.stderr)
        sys.exit(3)
    except Exception as e:  # NoAudio included: a video without sound is not an error
        print(f"WARN: transcription skipped ({type(e).__name__}: {e})", file=sys.stderr)

    # 4. Build 3x3 Tiled Contact Sheets (9 scenes = 1 image token cost)
    #    Cell size follows the video's aspect ratio (works for vertical reels too).
    valid_imgs = [s for s in scenes_data if s["img"].exists()]
    if valid_imgs:
        with Image.open(valid_imgs[0]["img"]) as first:
            fw, fh = first.size
        if fw >= fh:
            w, h = 512, max(1, round(512 * fh / fw))
        else:
            h, w = 512, max(1, round(512 * fw / fh))
    for g_idx in range(0, len(valid_imgs), 9):
        batch = valid_imgs[g_idx:g_idx+9]
        cols, rows = min(3, len(batch)), math.ceil(len(batch) / 3)
        grid = Image.new("RGB", (cols * w, rows * h), (15, 15, 15))
        draw = ImageDraw.Draw(grid)
        for i, item in enumerate(batch):
            with Image.open(item["img"]) as im:
                im = im.convert("RGB")
                im.thumbnail((w, h))
                x, y = (i % 3) * w, (i // 3) * h
                grid.paste(im, (x + (w - im.width) // 2, y + (h - im.height) // 2))
            draw.rectangle([x+4, y+4, x+145, y+26], fill=(0, 0, 0))
            draw.text((x+8, y+8), f"S{item['id']:03d} ({item['start']:.1f}s)", fill=(255, 255, 0))
        grid.save(out_dir / f"grid_{(g_idx//9)+1:02d}.jpg", quality=75)

    # 5. Output Compact Claude-Optimized XML
    total_dur = scenes_data[-1]["end"] if scenes_data else 0
    avg_cut = total_dur / max(len(scenes_data), 1)
    lang_attr = f' lang="{escape(lang)}"' if lang else ""
    xml_lines = [
        f'<video file="{escape(vpath.name)}" duration="{total_dur:.1f}s" scenes="{len(scenes_data)}" avg_cut="{avg_cut:.1f}s"{lang_attr}>'
    ]
    if meta:
        q = lambda v: escape(v, {'"': "&quot;"})
        xml_lines.append(
            f'  <source url="{q(meta["url"])}" title="{q(meta["title"])}" '
            f'uploader="{q(meta["uploader"])}" upload_date="{q(meta["upload_date"])}"/>'
        )
        if meta["description"]:
            xml_lines.append(f'  <description>{escape(meta["description"])}</description>')
    for s in scenes_data:
        words = " ".join([
            seg.text.strip() for seg in transcript_segs
            if seg.end > s["start"] and seg.start < s["end"]
        ])
        xml_lines.append(
            f'  <scene id="{s["id"]}" start="{s["start"]:.1f}s" end="{s["end"]:.1f}s">'
        )
        if s["ocr"]:
            xml_lines.append(f'    <ocr>{escape(s["ocr"])}</ocr>')
        if words:
            xml_lines.append(f'    <speech>{escape(words)}</speech>')
        xml_lines.append('  </scene>')
    xml_lines.append('</video>')

    manifest_path = out_dir / "manifest.xml"
    manifest_path.write_text("\n".join(xml_lines), encoding="utf-8")
    print(f"READY: {manifest_path.as_posix()}")
    print(f"OUT_DIR: {out_dir.as_posix()}")

    # 6. Permanent knowledge folder: "<title> - @handle" (local files: file name)
    if meta:
        name = safe_name(meta["folder_title"])
        if meta["handle"]:
            name = f"{name} - @{safe_name(meta['handle'], 40)}"
    else:
        name = safe_name(vpath.stem)
    kdir = KNOWLEDGE_ROOT / name
    kdir.mkdir(parents=True, exist_ok=True)
    for old in list(kdir.glob("grid_*.jpg")) + [kdir / "manifest.xml"]:
        if old.exists():
            old.unlink()  # refresh generated files, keep the user's own notes
    shutil.copy2(manifest_path, kdir / "manifest.xml")
    for g in sorted(out_dir.glob("grid_*.jpg")):
        shutil.copy2(g, kdir / g.name)
    print(f"KNOWLEDGE_DIR: {kdir.as_posix()}")


def safe_name(s, limit=80):
    """Make a string safe as a Windows folder name (keeps accents, drops emoji/symbols)."""
    import unicodedata, re
    s = unicodedata.normalize("NFC", s)
    s = "".join(ch for ch in s
                if ord(ch) <= 0xFFFF and unicodedata.category(ch)[0] in "LNPZ" or ch in "-_.,'()&+")
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f#]', " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0] if " " in s[:limit] else s[:limit]
    s = s.rstrip(" .")
    return s or "video"


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")  # accents in printed folder paths
        except Exception:
            pass
    if len(sys.argv) < 2:
        sys.exit("usage: extract.py <VIDEO_PATH_OR_URL> [--resume]")
    main(sys.argv[1], resume="--resume" in sys.argv[2:])
