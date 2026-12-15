"""Speech-to-text for video-learn.

Three engines, same output: a list of Seg(start, end, text) in seconds, plus the detected
language code.
- whispercpp: whisper.cpp (whisper-cli) on AMD, Intel or Apple graphics (Vulkan or Metal).
- cuda: faster-whisper on an NVIDIA card.
- faster-whisper: on the CPU.

All get a short glossary (names and technical terms from the title, the post caption and
the on-screen text) so rare names such as "Redis" or "PostgreSQL" come out right.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import Counter, namedtuple
from pathlib import Path

Seg = namedtuple("Seg", "start end text")


class NoAudio(Exception):
    """The video has no audio stream that can be decoded."""


class GpuError(Exception):
    """The GPU engine the user chose did not work."""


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
    # Read the log as it runs: without a usable card, whisper-cli silently goes on with the
    # CPU, so stop it right there.
    log, no_gpu, timed_out = [], False, threading.Event()
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                         encoding="utf-8", errors="replace")
    timer = threading.Timer(timeout_s, lambda: (timed_out.set(), p.kill()))
    timer.start()
    try:
        for line in p.stderr:
            log.append(line.strip())
            if "no GPU found" in line:
                no_gpu = True
                p.kill()
                break
        p.stderr.close()
        p.wait()
    finally:
        timer.cancel()
        wav.unlink(missing_ok=True)
    if no_gpu:
        raise RuntimeError("no usable graphics card found")
    if timed_out.is_set():
        raise subprocess.TimeoutExpired(cmd[0], timeout_s)
    if p.returncode != 0:
        raise RuntimeError(f"whisper-cli exit {p.returncode}: {' '.join([l for l in log if l][-1:])}")
    data = json.loads(Path(f"{base}.json").read_text(encoding="utf-8"))
    segs = [Seg(t["offsets"]["from"] / 1000.0, t["offsets"]["to"] / 1000.0, t["text"].strip())
            for t in data.get("transcription", []) if t.get("text", "").strip()]
    m = re.search(r"using (\w+?)\d* backend", "\n".join(log))
    device = m.group(1) if m and m.group(1).upper() not in ("CPU", "BLAS") else "CPU"
    if device == "CPU":
        raise RuntimeError("no usable graphics card found")
    return segs, (data.get("result") or {}).get("language") or "", device


def _faster_whisper(video, model_name, prompt):
    from faster_whisper import WhisperModel
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(video), beam_size=3, vad_filter=True,
                                      hotwords=prompt or None)
    return [Seg(s.start, s.end, s.text.strip()) for s in segments], info.language or ""


def _cuda_worker(video, model_name, prompt, out_json):
    """Runs in its own process (see _cuda): a missing NVIDIA library can kill the process."""
    import importlib.util
    spec = importlib.util.find_spec("nvidia")  # pip packages nvidia-cublas-cu12, nvidia-cudnn-cu12
    for root in (spec.submodule_search_locations if spec else []):
        if os.name == "nt":
            for d in Path(root).glob("*/bin"):
                os.add_dll_directory(str(d))
                os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]
        else:
            import ctypes
            for lib in [*Path(root).glob("cublas/lib/libcublas*.so*"), *Path(root).glob("cudnn/lib/libcudnn*.so*")]:
                try:
                    ctypes.CDLL(str(lib), mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass
    import ctranslate2
    from faster_whisper import WhisperModel
    if not ctranslate2.get_cuda_device_count():
        raise RuntimeError("no NVIDIA GPU available")
    supported = ctranslate2.get_supported_compute_types("cuda")
    compute = next((c for c in ("int8_float16", "int8_float32", "int8") if c in supported), "default")
    model = WhisperModel(model_name, device="cuda", compute_type=compute)
    segments, info = model.transcribe(str(video), beam_size=3, vad_filter=True, hotwords=prompt or None)
    data = {"language": info.language or "", "segments": [[s.start, s.end, s.text.strip()] for s in segments]}
    Path(out_json).write_text(json.dumps(data), encoding="utf-8")


def _cuda(video, work_dir, model_name, prompt, timeout_s):
    out = Path(work_dir) / "cuda.json"
    p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--cuda-worker",
                        str(video), model_name, prompt, str(out)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout_s)
    if not out.is_file():  # judge by the result: CUDA can crash on exit after the work is done
        last = [l.strip() for l in (p.stderr or "").splitlines() if l.strip()][-1:]
        raise RuntimeError(" ".join(last) or f"process ended with code {p.returncode}")
    data = json.loads(out.read_text(encoding="utf-8"))
    return [Seg(*x) for x in data["segments"]], data["language"], "CUDA"


def _probe(video, ffmpeg):
    """(duration in seconds or 0, has audio), from ffmpeg's banner (no ffprobe needed)."""
    p = subprocess.run([ffmpeg, "-nostdin", "-i", str(video)], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    info = p.stderr or ""
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", info)
    secs = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    return secs, re.search(r"Stream #.*Audio:", info) is not None


def transcribe(video, work_dir, ffmpeg, setting, prompt=""):
    """Transcribe with the engine the user chose. Returns (segments, language).

    setting(env, key, default) reads an env var or a key of ~/.claude/video-learn.json.
    VLEARN_ASR / "asr": auto or whispercpp (whisper.cpp) | cuda (NVIDIA) | faster-whisper (CPU)
    Raises NoAudio when the video has no audio, and GpuError when a GPU engine fails: the
    user decides between the CPU and fixing the GPU, so there is no silent switch.
    """
    secs, has_audio = _probe(video, ffmpeg)
    if not has_audio:
        raise NoAudio("the video has no audio stream")
    mode = (setting("VLEARN_ASR", "asr", "faster-whisper") or "").strip().lower()

    if mode in ("auto", "whispercpp"):
        cli_set = setting("VLEARN_WHISPERCPP_BIN", "whispercpp_bin") or ""
        model_set = setting("VLEARN_WHISPERCPP_MODEL", "whispercpp_model") or ""
        cli = shutil.which(str(Path(cli_set).expanduser())) if cli_set else None
        model = Path(model_set).expanduser()
        if not cli:
            raise GpuError(f"whisper.cpp program not found (whispercpp_bin: {cli_set or 'not set'})")
        if not model_set or not model.is_file():
            raise GpuError(f"speech model not found (whispercpp_model: {model_set or 'not set'})")
        timeout_s = float(setting("VLEARN_WHISPERCPP_TIMEOUT", "whispercpp_timeout", 0)
                          or (120 + 1.5 * secs if secs else 1800))
        name, run = model.stem, lambda tmp: _whispercpp(video, tmp, ffmpeg, cli, str(model), prompt, timeout_s)
        label = "whisper.cpp"
    elif mode == "cuda":
        name = setting("VLEARN_CUDA_MODEL", "cuda_model", "medium")
        # No limit by default: the first run also downloads the model.
        timeout_s = float(setting("VLEARN_CUDA_TIMEOUT", "cuda_timeout", 0)) or None
        run = lambda tmp: _cuda(video, tmp, name, prompt, timeout_s)
        label = "faster-whisper"
    elif mode == "faster-whisper":
        name = setting("VLEARN_WHISPER_MODEL", "whisper_model", "small")
        segs, lang = _faster_whisper(video, name, prompt)
        print(f"ASR: faster-whisper {name} (CPU)")
        return segs, lang
    else:
        raise GpuError(f"unknown engine \"asr\": {mode}")

    try:
        with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
            segs, lang, device = run(tmp)
    except NoAudio:
        raise
    except subprocess.TimeoutExpired:
        raise GpuError(f"{label} {name} took more than {timeout_s:.0f} s") from None
    except Exception as e:  # noqa: BLE001 - whatever went wrong, the user decides what to do
        raise GpuError(f"{label} {name}: {e}") from e
    print(f"ASR: {label} {name} ({device})")
    return segs, lang


if __name__ == "__main__" and len(sys.argv) == 6 and sys.argv[1] == "--cuda-worker":
    _cuda_worker(*sys.argv[2:])
