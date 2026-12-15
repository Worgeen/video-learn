"""Speech-to-text for video-learn.

Two engines, same output: a list of Seg(start, end, text) in seconds, plus the detected
language code.
- whisper.cpp (whisper-cli): runs on the GPU (Vulkan, CUDA or Metal, depending on the build).
- faster-whisper: runs on the CPU. Fallback, and the default when whisper.cpp is not set up.

Both get a short glossary (names and technical terms from the title, the post caption and
the on-screen text) so rare names such as "Redis" or "PostgreSQL" come out right.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, namedtuple
from pathlib import Path

Seg = namedtuple("Seg", "start end text")


class NoAudio(Exception):
    """The video has no audio stream that can be decoded."""


# ---------------------------------------------------------------- glossary prompt

MAX_TERMS = 30
MAX_CHARS = 600  # Whisper allows a prompt of at most half of its 448-token text context

# Capitalized words that are rarely useful as glossary terms.
COMMON = set("""
a an and are as at be but by can do does for from has have here how i if in into is it its
just let me more most my new no not now of on one or our out so some than that the their
them then there these they this time to too up us was we what when where which while who
why will with you your yours every each all any after before again also only over under
watch save send drop follow learn learning video post part day week today first second
which who whose whom imagine look see check think know want need make take give get go
next last other same such very really here's it's don't isn't aren't you're that's what's
""".split())

TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]|[A-Za-z]")


def _is_term(tok, lower_words):
    """A name or technical term: inner capital (PostgreSQL), short acronym (API),
    digits (S3, GPT-4), symbols (C++, Node.js), or a capitalized word that never
    appears in lowercase in the same text (Redis, Docker)."""
    if tok.lower() in COMMON or len(tok) < 2 or not re.search(r"[aeiouyAEIOUY0-9+#]", tok):
        return False
    if re.search(r"[a-z][A-Z]", tok):
        return True
    if re.fullmatch(r"[A-Z]{2,5}s?", tok):
        return True
    if re.search(r"\d", tok) and re.search(r"[A-Za-z]", tok):
        return True
    if re.search(r"[+#]|[a-z]\.[a-z]", tok):
        return True
    return tok[0].isupper() and len(tok) >= 3 and tok.lower() not in lower_words


def _count_terms(text, lower_words, weight, counter):
    for m in TOKEN.finditer(text):
        tok = m.group(0).rstrip(".-")
        if _is_term(tok, lower_words):
            counter[tok] += weight


def build_glossary(title="", description="", ocr_texts=()):
    """Return a short prompt such as 'Some title. Redis, Docker, PostgreSQL.' or ''."""
    if re.match(r"(?i)^(video|post|reel) by ", title or ""):
        title = ""  # generic title (Instagram): no information
    ocr_texts = [t.replace("|", " ") for t in ocr_texts if t]
    all_text = " ".join([title or "", description or "", *ocr_texts])
    lower = {m.group(0) for m in TOKEN.finditer(all_text) if m.group(0).islower()}
    counts = Counter()
    _count_terms(title or "", lower, 3, counts)
    _count_terms(description or "", lower, 2, counts)
    ocr_counts = Counter()
    for t in ocr_texts:
        _count_terms(t, lower, 1, ocr_counts)
    for tok, n in ocr_counts.items():
        # OCR is noisy: an OCR-only term must look like a word.
        if tok in counts or re.fullmatch(r"[A-Za-z][A-Za-z+#.]{2,19}", tok):
            counts[tok] += n
    best = {}  # merge API/APIs/APIS under the most frequent spelling
    for tok, n in counts.most_common():
        key = tok.lower().rstrip("s") if len(tok) > 3 else tok.lower()
        if key in best:
            best[key][1] += n
        else:
            best[key] = [tok, n]
    ranked = [t for t, _ in sorted(best.values(), key=lambda x: -x[1])]
    head = title.strip().rstrip(".") + ". " if title else ""
    terms = []
    for t in ranked[:MAX_TERMS]:
        if len(head) + len(", ".join(terms + [t])) > MAX_CHARS:
            break
        terms.append(t)
    return (head + ", ".join(terms) + ".") if terms else head.strip()


# ---------------------------------------------------------------- engines

def _whispercpp(video, work_dir, ffmpeg, cli, model, prompt, timeout_s):
    """Run whisper-cli on a 16 kHz mono WAV. Returns (segments, language, device)."""
    wav = Path(work_dir) / "audio_16k.wav"
    p = subprocess.run([ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-i", str(video),
                        "-vn", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
                       capture_output=True, text=True, errors="replace")
    if p.returncode != 0 or not wav.is_file() or wav.stat().st_size <= 44:
        raise NoAudio("the video has no audio stream")
    base = Path(work_dir) / "transcript"
    cmd = [cli, "-m", model, "-f", str(wav), "-l", "auto", "-bs", "3", "-oj", "-of", str(base)]
    if prompt:
        cmd += ["--prompt", prompt, "--carry-initial-prompt"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout_s)
    finally:
        wav.unlink(missing_ok=True)
    if p.returncode != 0:
        last = [l for l in (p.stderr or "").splitlines() if l.strip()][-1:]
        raise RuntimeError(f"whisper-cli exit {p.returncode}: {' '.join(last)}")
    data = json.loads(Path(f"{base}.json").read_text(encoding="utf-8"))
    segs = [Seg(t["offsets"]["from"] / 1000.0, t["offsets"]["to"] / 1000.0, t["text"].strip())
            for t in data.get("transcription", []) if t.get("text", "").strip()]
    m = re.search(r"using (\w+?)\d* backend", p.stderr or "")
    device = m.group(1) if m and m.group(1).upper() not in ("CPU", "BLAS") else "CPU"
    return segs, (data.get("result") or {}).get("language") or "", device


def _faster_whisper(video, model_name, prompt):
    from faster_whisper import WhisperModel
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(video), beam_size=3, vad_filter=True,
                                      hotwords=prompt or None)
    return [Seg(s.start, s.end, s.text.strip()) for s in segments], info.language or ""


def _audio_seconds(video, ffmpeg):
    """Duration from ffmpeg's banner (no ffprobe needed). 0 if unknown."""
    p = subprocess.run([ffmpeg, "-nostdin", "-i", str(video)], capture_output=True,
                       text=True, errors="replace")
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", p.stderr or "")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def transcribe(video, work_dir, ffmpeg, setting, prompt=""):
    """Pick the engine from the settings and transcribe. Returns (segments, language).

    setting(env, key, default) reads an env var or a key of ~/.claude/video-learn.json.
    VLEARN_ASR / "asr": auto (default) | whispercpp | faster-whisper
    VLEARN_WHISPERCPP_BIN / "whispercpp_bin", VLEARN_WHISPERCPP_MODEL / "whispercpp_model"
    Raises NoAudio when the video has no usable audio.
    """
    mode = (setting("VLEARN_ASR", "asr", "auto") or "auto").strip().lower()
    cli_set = setting("VLEARN_WHISPERCPP_BIN", "whispercpp_bin")
    model_set = setting("VLEARN_WHISPERCPP_MODEL", "whispercpp_model")
    cli = None
    if cli_set:
        cli = str(Path(cli_set).expanduser()) if Path(cli_set).expanduser().is_file() else shutil.which(cli_set)
    model = str(Path(model_set).expanduser()) if model_set and Path(model_set).expanduser().is_file() else None
    fw_model = setting("VLEARN_WHISPER_MODEL", "whisper_model", "small")

    if mode in ("auto", "whispercpp"):
        if cli and model:
            secs = _audio_seconds(video, ffmpeg)
            timeout_s = float(setting("VLEARN_WHISPERCPP_TIMEOUT", "whispercpp_timeout", 0)
                              or (120 + 1.5 * secs if secs else 1800))
            try:
                with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
                    segs, lang, device = _whispercpp(video, tmp, ffmpeg, cli, model, prompt, timeout_s)
                print(f"ASR: whisper.cpp {Path(model).stem} ({device})")
                return segs, lang
            except NoAudio:
                raise
            except subprocess.TimeoutExpired:
                reason = f"took more than {timeout_s:.0f} s"
            except Exception as e:  # noqa: BLE001 - any failure falls back to the CPU engine
                reason = f"{type(e).__name__}: {e}"
            print(f"WARN: whisper.cpp failed ({reason}); using faster-whisper on the CPU",
                  file=sys.stderr)
        elif mode == "whispercpp" or cli_set or model_set:
            # Set up (or forced) but broken. Not set up at all in auto mode: silent CPU default.
            missing = "program (whispercpp_bin)" if not cli else "model (whispercpp_model)"
            print(f"WARN: whisper.cpp {missing} not found; using faster-whisper on the CPU",
                  file=sys.stderr)
    segs, lang = _faster_whisper(video, fw_model, prompt)
    print(f"ASR: faster-whisper {fw_model} (CPU)")
    return segs, lang
