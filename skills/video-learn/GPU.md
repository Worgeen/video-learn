# Graphics card: analyze, recommend, let the user choose

Reached from SKILL.md, Step 0. The result is an engine and a speech model **picked by the user**.

| Card | Engine | `"asr"` |
|---|---|---|
| NVIDIA | faster-whisper with CUDA | `cuda` |
| AMD, Intel | whisper.cpp with Vulkan | `auto` |
| Apple Silicon | whisper.cpp with Metal | `auto` |
| None, or too little memory | faster-whisper on the CPU | `faster-whisper` |

The hard rules of SKILL.md apply: you check only with the user's yes, and the user runs every install and download command.

## 1. Analyze
Ask first, for example: "Can I look at your graphics card to recommend a speech model? I will only read its name and memory." With their yes, run:
```bash
"<PYTHON>" "<SKILL_DIR>/scripts/gpu.py"
```
It only reads. If they say no, or it prints `GPU: none found` and they do have a card, ask for its brand and memory and run it with `--vendor nvidia|amd|intel|apple --vram-gb <N>` (Apple: the computer's memory). If they prefer not to say, record `"asr": "faster-whisper"`.

## 2. Recommend, and let the user choose
Show the card, its memory and **every** `OPTION` line as a table (model, download size, note, fits or not), with the `RECOMMENDED` one marked and one sentence on why. Then ask which one they want and wait for the answer. The memory needs are estimates. If they want a model marked `does not fit`, explain that it may fail or be slow.

CPU chosen: record `"asr": "faster-whisper"` and go back to SKILL.md.

## 3. Install (the user runs this)
Ask whether they already have the program or the model file; if so, use the paths they give.

### NVIDIA: faster-whisper with CUDA
It needs an up-to-date NVIDIA driver and two libraries: `"<PYTHON>" -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"` (a large download, more than 1 GB). The first transcription downloads the chosen model; tell the user its size and get their yes. If CUDA does not work on their computer, whisper.cpp with Vulkan also runs on NVIDIA cards: run `gpu.py --vendor amd --vram-gb <N>` to list its models and follow the next section.

### AMD, Intel or Apple: whisper.cpp
Ask where they want programs installed (`<PROGRAMS>`) and models stored (`<MODELS>`). Then give the commands for their system:

- **Windows** (through Vulkan): the MSYS2 package of whisper.cpp is built with Vulkan, so nothing needs compiling, and it needs no administrator rights.
  1. Download the newest `msys2-base-x86_64-<date>.sfx.exe` from https://repo.msys2.org/distrib/x86_64/ and extract it: `msys2-base-x86_64-<date>.sfx.exe -y -o"<PROGRAMS>"`
  2. Update it (run twice): `"<PROGRAMS>\msys64\usr\bin\bash.exe" -lc "pacman -Syu --noconfirm"`
  3. Install: `"<PROGRAMS>\msys64\usr\bin\bash.exe" -lc "pacman -S --noconfirm mingw-w64-ucrt-x86_64-whisper.cpp"` (about 100 MB download, 600 MB on disk)
  4. The program is `<PROGRAMS>/msys64/ucrt64/bin/whisper-cli.exe`.
- **macOS**: `brew install whisper-cpp`. The program is `whisper-cli` (find it with `which whisper-cli`).
- **Linux**: build the latest release tag of https://github.com/ggml-org/whisper.cpp with `cmake -B build -DGGML_VULKAN=1`, then `cmake --build build -j --config Release`. Vulkan needs the Vulkan headers and `glslc` (distribution packages, or the LunarG Vulkan SDK). The program is `build/bin/whisper-cli`.

Model download, any system: `curl -L --fail -o "<MODELS>/<model file>" https://huggingface.co/ggerganov/whisper.cpp/resolve/main/<model file>`

## 4. Check and save
When the user says it is done, write into `~/.claude/video-learn.json`:
- NVIDIA: `"asr": "cuda"` and `"cuda_model"` (the name they picked).
- whisper.cpp: run `"<whisper-cli>" --version`, confirm that the model file exists, then write `"asr": "auto"`, `"whispercpp_bin"` and `"whispercpp_model"` (full paths, forward slashes).

On the first video, the `ASR:` line confirms the GPU was used: `(Vulkan)`, `(CUDA)` or `(MTL)`.

## If it fails
Match the reason in the `GPU FAILED` line. Propose one fix at a time; the user runs any install or download.
- **Program or model not found:** the file moved or was never installed. Ask for the right path and update the settings file, or go back to section 3.
- **Took more than N s:** the card is busy or too slow for the model. Suggest closing games and other programs that use it, or a lighter model (section 2).
- **Out of memory / allocation failed:** same as above: free the card, or choose a lighter model.
- **No NVIDIA GPU available, or a missing `cublas` / `cudnn` library:** update the NVIDIA driver and repeat the `pip install` from section 3; if it still fails, offer whisper.cpp with Vulkan.
- **No usable graphics card found** (whisper.cpp): update the graphics driver and restart the computer.
- **Anything else:** suggest updating the graphics driver and restarting the computer. If it fails again for the same reason, offer the CPU.
