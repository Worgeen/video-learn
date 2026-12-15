---
name: video-learn
description: Extract maximum context, pacing, audio, and visual details from any video using minimal tokens via local pre-processing. Accepts a local video file OR a link (YouTube videos/Shorts, Instagram Reels, TikTok, and other sites supported by yt-dlp). Use whenever the user asks to watch, learn, analyze, summarize, or understand a video, or pastes a video link.
---

# Token-Minimal Video Ingestion Protocol

`<SKILL_DIR>` below is this skill's base directory (the folder holding this SKILL.md). Run commands with the Bash tool (Git Bash on Windows). Talk to the user in their language.

## Hard rules
- **Never install, update or download software, packages or models yourself**, not even with the user's general approval of the task. When something is missing, tell the user what it is and the command they can run; they run it.
- **Ask before checking the computer.** Before the first requirements check, get the user's yes. Checking means only: looking for Python and ffmpeg, and asking Python which packages it has. The graphics card (GPU) is a separate check that needs its own yes ([GPU.md](GPU.md)). Look nowhere else: ask the user for paths instead of searching the disk.
- **The user makes the setup choices** (language, folders, engine, speech model). Ask each question and wait for the answer, even when you already know or find a likely value, such as a model file on the disk: offer it as an option.
- Never read browser cookies unless the user agrees in this conversation (see "If a download fails").

## Step 0: Setup (only when needed)
The settings file is `~/.claude/video-learn.json`. Read it. If it exists and has `"python"`, `"native_language"` and `"asr"`, go to Step 1. If it has `"python"` but lacks one of the other two, do only the matching part of step 4 below, update the file, then go to Step 1.

Otherwise, before checking anything, ask the user, for example: "To watch videos I need Python 3.9+, ffmpeg and a few Python packages. Can I check whether your computer has them? I will only look, I won't install anything." If they say no, stop and explain that the skill cannot run without them.

If they say yes:
1. Find Python: try `python3 --version`, `python --version`, then (Windows) `py -3 --version`. Stop at the first that prints a version. If none works, tell the user Python 3.9+ is missing (python.org) and stop.
2. Run `"<PYTHON>" "<SKILL_DIR>/scripts/check.py"`, where `<PYTHON>` is the full path of that interpreter (get it with `<cmd> -c "import sys; print(sys.executable)"`). It only reads, and prints each item and `STATUS: ok` or `STATUS: missing`.
3. If anything is `MISSING`: show the user the list, explain each item in one line, and give the commands to fix it (the `SUGGEST_PIP` line for packages; for ffmpeg: ffmpeg.org, `winget install ffmpeg` on Windows, `brew install ffmpeg` on macOS, `sudo apt install ffmpeg` on Linux). Ask whether they already have a Python environment (venv) or ffmpeg somewhere else; if they give a path, re-run step 2 with that Python, or with `--ffmpeg "<path>"`. Do not run the install commands. Stop until they say it is done, then check again.
4. When `STATUS: ok`, ask:
   - their native language (`native_language`, e.g. `pt-BR`, `en`). Explain that transcripts and notes stay in the video's language, and that this language is used for the note's file name and whenever they ask for a translation;
   - where to save the permanent notes (default `~/Documents/video-learn`);
   - whether you may look at their graphics card to recommend a speech model. If yes, follow [GPU.md](GPU.md): it analyzes the card, shows the models that fit, and the user picks one. If no, record `"asr": "faster-whisper"` (CPU);
   - and warn that the first CPU transcription downloads a speech model (Whisper "small", about 500 MB) once. This is the only download the script makes besides the video itself; if they refuse, stop.
5. Write `~/.claude/video-learn.json`. Use forward slashes; omit any key they left at the default:
   ```json
   {
     "python": "<full path of the Python that passed>",
     "native_language": "<e.g. pt-BR>",
     "asr": "<auto = whisper.cpp | cuda = NVIDIA | faster-whisper = CPU>",
     "whispercpp_bin": "<only with auto: full path of whisper-cli>",
     "whispercpp_model": "<only with auto: full path of the ggml model>",
     "cuda_model": "<only with cuda: model name, e.g. medium>",
     "ffmpeg": "<path, only if not on PATH>",
     "notes_dir": "<notes folder>",
     "work_dir": "<temporary folder, default: system temp>",
     "hf_home": "<where the speech model is stored, default: ~/.cache/huggingface>",
     "whisper_model": "small"
   }
   ```
   Tell the user the file exists and that they can edit or delete it to redo the setup.

To change the speech model later, follow [GPU.md](GPU.md) again and update the file.

If Step 1 prints `SETUP NEEDED`, the file lacks a choice that only the user can make: do the part of Step 0 it names. If Step 1 fails with `ModuleNotFoundError` or `ffmpeg not found`, the setup changed: tell the user, and offer to check again (asking first, as above).

## Step 1: Run Local Compression
Never inspect raw video files or load dozens of individual frames. Run the pre-processor on the video path or URL, with `<PYTHON>` from the settings file. Always quote the argument (URLs contain `&` and `?`):
```bash
"<PYTHON>" "<SKILL_DIR>/scripts/extract.py" "<VIDEO_PATH_OR_URL>"
```
It prints `READY: <OUT_DIR>/manifest.xml`, `OUT_DIR: <OUT_DIR>` and `KNOWLEDGE_DIR: <KDIR>` (permanent folder `<notes_dir>/<title> - @<handle>`, holding copies of manifest.xml and the grids). Use those exact printed paths below. Other lines:
- `ASR: <engine> <model> (<device>)`: which engine transcribed, e.g. `whisper.cpp ggml-medium (Vulkan)`, `faster-whisper medium (CUDA)` or `faster-whisper small (CPU)`. The language is detected automatically.
- `GPU FAILED: <reason>`: the graphics card engine did not work and the script stopped. See "If the graphics card fails".
- `WARN: transcription skipped`: the video has no usable audio; continue with the rest.

For one run, an environment variable before the command wins over the file (it does not replace the setup): `VLEARN_ASR` (`auto` | `whispercpp` | `cuda` | `faster-whisper`), `VLEARN_CUDA_MODEL`, `VLEARN_CUDA_TIMEOUT`, `VLEARN_WHISPERCPP_BIN`, `VLEARN_WHISPERCPP_MODEL`, `VLEARN_WHISPERCPP_TIMEOUT` (seconds; default 120 + 1.5 × video length), `VLEARN_WHISPER_MODEL` (CPU model), `VLEARN_OUT`, `VLEARN_KNOWLEDGE`, `VLEARN_FFMPEG`, `HF_HOME`.

For a URL, the video is downloaded (max 720p) to `<OUT_DIR>/source.mp4` first; it is replaced on the next run of the same URL.

### If the graphics card fails
Tell the user the reason in plain words, and ask: **continue on the CPU, or try to fix the graphics card?** Wait for the answer; the choice is theirs every time. The downloaded video is kept, and `--resume` after the video argument reuses it.
- **CPU:** say that it is slower, and that the first time it downloads the Whisper "small" model (about 500 MB). Then run the same command with `VLEARN_ASR=faster-whisper` before it and `--resume` at the end. This applies to this video only; afterwards, ask whether to make the CPU the default (`"asr": "faster-whisper"`).
- **Fix:** follow "If it fails" in [GPU.md](GPU.md), then run the same command with `--resume`.

### If a download fails
- Instagram/private/age-restricted ("login required", "rate-limit", "empty media response"): explain that the site wants a login, and ask whether you may use the login cookies of one of their browsers. Only if they agree, re-run with `VLEARN_COOKIES_BROWSER=firefox` (or `edge` / `chrome`) before the command. Chrome/Edge must be fully closed for this; Firefox works while open. Alternatively they can export a cookies file and you pass `VLEARN_COOKIES_FILE="<path>"` (Netscape format).
- "Unsupported URL" or extractor errors: the downloader (yt-dlp) is probably outdated. Give the user the command `"<PYTHON>" -m pip install -U yt-dlp` to run themselves, then retry once after they say it is done.
- Never try to download the video any other way.

## Step 2: Read the XML Manifest First
Read `<OUT_DIR>/manifest.xml` in full. It contains:
- Video pacing metrics (avg_cut, total duration, scene count, spoken language)
- For URLs: `<source>` (url, title, uploader, upload_date) and `<description>` (post caption)
- Scene-by-scene timestamps (start, end)
- Spoken transcript aligned to each scene (`<speech>`)
- On-screen text extracted from each keyframe (`<ocr>`)

## Step 3: View Contact Sheets (Only If Visuals Matter)
- To understand the visual "feel", framing, colors, or UI layout, use the Read tool on `<OUT_DIR>/grid_01.jpg` (each grid shows up to 9 timestamped scenes in 1 image; more grids = grid_02.jpg, ...).
- Only read an individual `<OUT_DIR>/frames/scene_XXX.jpg` if you need fine detail on one specific moment that is unclear from the XML + grid.

## Step 4: Save the Knowledge Note (always)
**Language:** write the note in the video's language (the `lang` attribute of `<video>` in the manifest), headings included, so it can be checked against the video. Name the file with the word for "summary" in the user's `native_language`: `resumo.md` (Portuguese), `summary.md` (English), `resumen.md` (Spanish), and so on; call it `<NOTE>` below. Translate only when the user explicitly asks, into their `native_language`: then write the translation as a second file, `<NOTE>` with the language code added (e.g. `resumo.pt-BR.md`), and keep the original. Talk to the user in their own language as usual.

Write `<KDIR>/<NOTE>` (overwrite if it exists; never delete other files in `<KDIR>`). It must stand alone, so it can be pasted or attached into another chat that has never seen the video. Fix obvious transcription mistakes (e.g. "RayDisk" → Redis, "cloud" → Claude) and say so in one line. Template (translate the headings and labels into the video's language):

```markdown
# <title>
- **Author:** <uploader> (@<handle>) · **Date:** <YYYY-MM-DD> · **Length:** <m:ss>
- **Link:** <url>
- **Post caption:** <description, short>

## Summary
<3–6 sentences: what the video teaches and why it matters>

## Key points
- <key idea / step / number, with timestamp [mm:ss]>

## Terms
- **<term>:** <one-line explanation>

## How to apply
- <concrete actions the viewer can take>

## Transcript (corrected)
<full spoken text, cleaned, grouped in short paragraphs with [mm:ss] markers>
```
Then tell the user the folder path and that `<NOTE>` is the file to attach in another chat.
