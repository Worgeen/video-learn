"""Read-only requirements check for video-learn.

Uses only the standard library and never installs, downloads or changes anything.
Prints one KEY: value line per item, then STATUS: ok or STATUS: missing.
Usage: <python> check.py [--ffmpeg <path to ffmpeg>]
"""
import importlib.util
import shutil
import sys

MIN_PY = (3, 9)
# pip package name -> import names that must all be present
PACKAGES = {
    "faster-whisper": ["faster_whisper"],
    "scenedetect[opencv]": ["scenedetect", "cv2"],
    "rapidocr-onnxruntime": ["rapidocr_onnxruntime"],
    "pillow": ["PIL"],
    "yt-dlp": ["yt_dlp"],
}


def main():
    ffmpeg_arg = None
    if "--ffmpeg" in sys.argv:
        i = sys.argv.index("--ffmpeg")
        ffmpeg_arg = sys.argv[i + 1] if i + 1 < len(sys.argv) else None

    missing = []
    ver = sys.version_info
    py_ok = ver[:2] >= MIN_PY
    print(f"PYTHON: {sys.executable} ({ver.major}.{ver.minor}.{ver.micro})"
          + ("" if py_ok else f" -- too old, needs {MIN_PY[0]}.{MIN_PY[1]}+"))
    if not py_ok:
        missing.append(f"Python {MIN_PY[0]}.{MIN_PY[1]}+")

    for pip_name, mods in PACKAGES.items():
        found = all(importlib.util.find_spec(m) is not None for m in mods)
        print(f"PACKAGE {pip_name}: {'ok' if found else 'MISSING'}")
        if not found:
            missing.append(pip_name)

    ffmpeg = ffmpeg_arg if ffmpeg_arg and shutil.which(ffmpeg_arg) else shutil.which("ffmpeg")
    print(f"FFMPEG: {ffmpeg or 'MISSING'}")
    if not ffmpeg:
        missing.append("ffmpeg")

    if missing:
        print("MISSING: " + ", ".join(missing))
        pkgs = [p for p in PACKAGES if p in missing]
        if pkgs:
            print("SUGGEST_PIP: " + f'"{sys.executable}" -m pip install ' + " ".join(f'"{p}"' for p in pkgs))
        print("STATUS: missing")
    else:
        print("STATUS: ok")


if __name__ == "__main__":
    main()
