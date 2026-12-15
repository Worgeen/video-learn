---
name: video-learn
description: Extract maximum context, pacing, audio, and visual details from any video using minimal tokens via local pre-processing. Accepts a local video file OR a link (YouTube videos/Shorts, Instagram Reels, TikTok, and other sites supported by yt-dlp). Use whenever the user asks to watch, learn, analyze, summarize, or understand a video, or pastes a video link.
---

# Token-Minimal Video Ingestion Protocol

`<SKILL_DIR>` below is this skill's base directory (the folder holding this SKILL.md). Run commands with the Bash tool (Git Bash on Windows). Talk to the user in their language.

## Hard rules
- **Never install, update or download software, packages or models yourself**, not even with the user's general approval of the task. When something is missing, tell the user what it is and the command they can run; they run it.
- **Ask before checking the computer.** Before the first requirements check, get the user's yes. Checking means only: looking for Python and ffmpeg, and asking Python which packages it has. The graphics card (GPU) is a separate check that needs its own yes ([GPU.md](GPU.md)). Look nowhere else.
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
   - whether they want faster, more accurate transcription on their graphics card. If yes, follow [GPU.md](GPU.md), which ends with `"asr": "auto"` and the whisper.cpp keys. If no, record `"asr": "faster-whisper"`;
   - and warn that the first CPU transcription downloads a speech model (Whisper "small", about 500 MB) once. This is the only download the script makes besides the video itself; if they refuse, stop.
5. Write `~/.claude/video-learn.json`. Use forward slashes; omit any key they left at the default:
   ```json
   {
     "python": "<full path of the Python that passed>",
     "native_language": "<e.g. pt-BR>",
     "asr": "auto or faster-whisper",
     "whispercpp_bin": "<only with a GPU: full path of whisper-cli>",
     "whispercpp_model": "<only with a GPU: full path of the ggml model>",
     "ffmpeg": "<path, only if not on PATH>",
     "notes_dir": "<notes folder>",
     "work_dir": "<temporary folder, default: system temp>",
     "hf_home": "<where the speech model is stored, default: ~/.cache/huggingface>",
     "whisper_model": "small"
   }
   ```
   Tell the user the file exists and that they can edit or delete it to redo the setup.

If Step 1 later fails with `ModuleNotFoundError` or `ffmpeg not found`, the setup changed: tell the user, and offer to check again (asking first, as above).

## Step 1: Run Local Compression
Never inspect raw video files or load dozens of individual frames. Run the pre-processor on the video path or URL, with `<PYTHON>` from the settings file. Always quote the argument (URLs contain `&` and `?`):
```bash
"<PYTHON>" "<SKILL_DIR>/scripts/extract.py" "<VIDEO_PATH_OR_URL>"
```
It prints `READY: <OUT_DIR>/manifest.xml`, `OUT_DIR: <OUT_DIR>` and `KNOWLEDGE_DIR: <KDIR>` (permanent folder `<notes_dir>/<title> - @<handle>`, holding copies of manifest.xml and the grids). Use those exact printed paths below. Other lines:
- `ASR: <engine> <model> (<device>)`: which engine transcribed, e.g. `whisper.cpp ggml-medium (Vulkan)` or `faster-whisper small (CPU)`. The language is detected automatically.
- `WARN: whisper.cpp failed (...)` or `WARN: whisper.cpp ... not found`: the GPU engine did not run and the CPU engine took over. Tell the user in one line; if it repeats, offer to check the GPU setup again ([GPU.md](GPU.md)).
- `WARN: transcription skipped`: the video has no usable audio; continue with the rest.

Every setting can also be given as an environment variable before the command, which wins over the file: `VLEARN_ASR` (`auto` | `whispercpp` | `faster-whisper`), `VLEARN_WHISPERCPP_BIN`, `VLEARN_WHISPERCPP_MODEL`, `VLEARN_WHISPERCPP_TIMEOUT` (seconds; default 120 + 1.5 × video length), `VLEARN_WHISPER_MODEL` (CPU model), `VLEARN_OUT`, `VLEARN_KNOWLEDGE`, `VLEARN_FFMPEG`, `HF_HOME`.

For a URL, the video is downloaded (max 720p) to `<OUT_DIR>/source.mp4` first; it is replaced on the next run of the same URL.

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
