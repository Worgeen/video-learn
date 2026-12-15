# GPU transcription (optional)

Reached from SKILL.md, Step 0, when the user wants faster, more accurate transcription on their graphics card. The engine is **whisper.cpp** (`whisper-cli`), which runs Whisper models on the GPU through Vulkan (AMD, Intel, NVIDIA on Windows/Linux), CUDA (NVIDIA) or Metal (Apple Silicon). Without it, the skill transcribes on the CPU with faster-whisper, as before.

The hard rules of SKILL.md apply here: you check only with the user's yes, and the user runs every install and download command.

## 1. Find the GPU
Ask first, for example: "Can I look at your graphics card to suggest a speech model that fits it? I will only read its name and memory." If they say no, ask them for the card's name and memory (VRAM), or skip GPU setup and record `"asr": "faster-whisper"`.

With their yes, run the line for their system. Each one only reads.
- Windows or Linux: `vulkaninfo --summary` (lists `deviceName`). For the memory: `vulkaninfo | grep -A3 "memoryHeaps\[0\]"` (`size` = total, `budget` = free now). NVIDIA cards also: `nvidia-smi --query-gpu=name,memory.total,memory.used --format=csv`.
- macOS: `system_profiler SPDisplaysDataType`. Apple Silicon (M1 or newer) uses Metal and shares the computer's memory.

No `deviceName` from a real GPU (or only `llvmpipe`, a software renderer): there is no usable GPU. Tell the user, and record `"asr": "faster-whisper"`.

## 2. Suggest a model
Pick by the GPU's free memory, and show the user the choice with its size. Files come from the Hugging Face repository `ggerganov/whisper.cpp`.

| Free GPU memory | Model file | Download | Notes |
|---|---|---|---|
| 1.5–3 GB | `ggml-large-v3-turbo-q5_0.bin` | 574 MB | fastest; good, but spells rare names worse |
| 3–6 GB | `ggml-medium.bin` | 1.53 GB | best names per second in tests; the usual pick |
| 6 GB or more | `ggml-large-v3.bin` | 3.1 GB | most accurate, slower |

Less than 1.5 GB free: GPU setup is not worth it; record `"asr": "faster-whisper"`.

## 3. Install whisper.cpp (the user runs this)
Ask where they want programs installed (`<PROGRAMS>`) and models stored (`<MODELS>`). Then give the commands for their system:

- **Windows** (any GPU, through Vulkan): the MSYS2 package of whisper.cpp is built with Vulkan, so nothing needs compiling, and it needs no administrator rights.
  1. Download the newest `msys2-base-x86_64-<date>.sfx.exe` from https://repo.msys2.org/distrib/x86_64/ and extract it: `msys2-base-x86_64-<date>.sfx.exe -y -o"<PROGRAMS>"`
  2. Update it (run twice): `"<PROGRAMS>\msys64\usr\bin\bash.exe" -lc "pacman -Syu --noconfirm"`
  3. Install: `"<PROGRAMS>\msys64\usr\bin\bash.exe" -lc "pacman -S --noconfirm mingw-w64-ucrt-x86_64-whisper.cpp"` (about 100 MB download, 600 MB on disk)
  4. The program is `<PROGRAMS>/msys64/ucrt64/bin/whisper-cli.exe`.
- **macOS**: `brew install whisper-cpp`. The program is `whisper-cli` (find it with `which whisper-cli`).
- **Linux**: build the latest release tag of https://github.com/ggml-org/whisper.cpp with `cmake -B build -DGGML_VULKAN=1` (or `-DGGML_CUDA=1` for NVIDIA), then `cmake --build build -j --config Release`. Vulkan needs the Vulkan headers and `glslc` (distribution packages, or the LunarG Vulkan SDK). The program is `build/bin/whisper-cli`.

Model download, any system: `curl -L --fail -o "<MODELS>/<model file>" https://huggingface.co/ggerganov/whisper.cpp/resolve/main/<model file>`

## 4. Check and save
When the user says it is done:
1. Run `"<whisper-cli>" --version` and confirm the model file exists with the size from the table.
2. Write `"asr": "auto"`, `"whispercpp_bin"` and `"whispercpp_model"` (full paths, forward slashes) into `~/.claude/video-learn.json`.
3. On the first video, read the `ASR:` line. A backend name such as `(Vulkan)`, `(CUDA)` or `(MTL)` means the GPU was used. `(CPU)` after `whisper.cpp` means whisper.cpp found no GPU: it still works, but slowly. Tell the user, and suggest checking the graphics driver.
