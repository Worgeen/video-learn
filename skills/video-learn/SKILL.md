---
name: video-learn
description: Extract maximum context, pacing, audio, and visual details from any video using minimal tokens via local pre-processing. Accepts a local video file OR a link (YouTube videos/Shorts, Instagram Reels, TikTok, and other sites supported by yt-dlp). Use whenever the user asks to watch, learn, analyze, summarize, or understand a video, or pastes a video link.
---

# Token-Minimal Video Ingestion Protocol

Never inspect raw video files or load dozens of individual frames. Always follow this exact 3-step progressive pipeline:

## Step 1: Run Local Compression
`<SKILL_DIR>` is this skill's base directory (the folder holding this SKILL.md). Execute the pre-processor script on the target video file path or URL (Bash tool / Git Bash). Always quote the argument (URLs contain `&` and `?`):
```bash
HF_HOME="D:/Dev/cache/huggingface" HF_HUB_DISABLE_SYMLINKS_WARNING=1 VLEARN_OUT="D:/Dev/cache/vlearn" "D:/Dev/venvs/video-learn/Scripts/python.exe" "<SKILL_DIR>/scripts/extract.py" "<VIDEO_PATH_OR_URL>"
```
It prints `READY: <OUT_DIR>/manifest.xml`, `OUT_DIR: <OUT_DIR>` (`<OUT_DIR>` = `D:/Dev/cache/vlearn/vlearn_<hash>`) and `KNOWLEDGE_DIR: <KDIR>` (permanent folder `D:/Conhecimento/videos/<title> - @<handle>`, holding copies of manifest.xml and the grids). Use those exact printed paths below. A `WARN: transcription skipped` line means the video has no usable audio; continue with the rest.

For a URL, the video is downloaded (max 720p) to `<OUT_DIR>/source.mp4` first; it is replaced on the next run of the same URL.

### If a download fails
- Instagram/private/age-restricted ("login required", "rate-limit", "empty media response"): re-run with login cookies by adding `VLEARN_COOKIES_BROWSER=firefox` (or `edge` / `chrome`) before the command. Chrome/Edge must be fully closed for cookie reading to work; Firefox works while open. Alternatively `VLEARN_COOKIES_FILE="D:/path/cookies.txt"` (Netscape format). Tell the user which browser must be logged in to the site.
- "Unsupported URL" or extractor errors: update the downloader with `PIP_CACHE_DIR="D:/Dev/cache/pip" "D:/Dev/venvs/video-learn/Scripts/python.exe" -m pip install -U yt-dlp`, then retry once.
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
Write `<KDIR>/resumo.md` in Portuguese (overwrite if it exists; never delete other files in `<KDIR>`). It must stand alone, so it can be pasted or attached into another chat that has never seen the video. Fix obvious transcription mistakes (e.g. "cloud"/"clob" → Claude, "esquilos" → skills) and say so in one line. Template:

```markdown
# <title>
- **Autor:** <uploader> (@<handle>) · **Data:** <YYYY-MM-DD> · **Duração:** <m:ss>
- **Link:** <url>
- **Legenda do post:** <description, short>

## Resumo
<3–6 sentences: what the video teaches and why it matters>

## Pontos principais
- <key idea / step / number, with timestamp [mm:ss]>

## Conceitos e termos
- **<term>:** <one-line explanation>

## Como aplicar
- <concrete actions the viewer can take>

## Transcrição (corrigida)
<full spoken text, cleaned, grouped in short paragraphs with [mm:ss] markers>
```
Then tell the user the folder path and that `resumo.md` is the file to attach in another chat.
