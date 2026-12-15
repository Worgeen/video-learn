"""Read-only graphics card check for video-learn: which engine and speech models fit.

Run only after the user agreed. Standard library only; it installs, downloads and
changes nothing. Prints the card(s), the approach, and one OPTION line per model.
The recommendation is a suggestion: the user picks.
Usage: <python> gpu.py [--vendor nvidia|amd|intel|apple --vram-gb N]   (manual, if not detected)
"""
import argparse
import glob
import os
import platform
import re
import shutil
import subprocess

RESERVE_GB = 0.8  # kept for the desktop and other programs

# (model, download GB, GPU memory needed in GB, note), best quality first.
# Memory needs are estimates: model size plus working memory and a margin.
GGML = [
    ("ggml-large-v3.bin", 3.10, 4.5, "largest model, slowest"),
    ("ggml-large-v3-q5_0.bin", 1.08, 2.0, "large model, compressed"),
    ("ggml-medium.bin", 1.53, 2.5, "balanced"),
    ("ggml-large-v3-turbo-q5_0.bin", 0.57, 1.3, "fastest; weaker on rare names"),
]
CUDA = [
    ("large-v3", 3.09, 4.0, "largest model, slowest"),
    ("medium", 1.53, 2.5, "balanced"),
    ("large-v3-turbo", 1.62, 2.5, "fast; weaker on rare names"),
    ("small", 0.48, 1.5, "smallest"),
]
# Recommended first choice; the compressed large model stays an option, not a default.
PREFER = {"vulkan": ["ggml-large-v3.bin", "ggml-medium.bin", "ggml-large-v3-turbo-q5_0.bin"],
          "cuda": ["large-v3", "medium", "small"]}
PREFER["metal"] = PREFER["vulkan"]
APPROACH = {
    "cuda": "cuda (NVIDIA: faster-whisper on the GPU)",
    "vulkan": "whispercpp (whisper.cpp with Vulkan)",
    "metal": "whispercpp (Apple Silicon: whisper.cpp with Metal)",
}


def run(*cmd):
    exe = shutil.which(cmd[0])
    if not exe:
        return ""
    try:
        p = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return p.stdout if p.returncode == 0 else ""


def parse_nvidia(text):
    """Lines of 'name, total MiB, free MiB'."""
    cards = []
    for line in text.splitlines():
        parts = [x.strip() for x in line.rsplit(",", 2)]
        if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
            cards.append({"name": parts[0], "kind": "cuda",
                          "total": int(parts[1]) / 1024, "free": int(parts[2]) / 1024})
    return cards


def parse_vulkan(text):
    """Cards in a full vulkaninfo report. Software renderers are ignored."""
    cards = []
    for block in re.split(r"(?m)^GPU\d+:\s*$", text)[1:]:
        name = re.search(r"deviceName\s*=\s*(.+)", block)
        dtype = re.search(r"deviceType\s*=\s*\S*?(DISCRETE|INTEGRATED|VIRTUAL)_GPU", block)
        vendor = re.search(r"vendorID\s*=\s*(0x[0-9a-fA-F]+)", block)
        if not name or not dtype:
            continue
        best = (0, 0)
        for heap in re.split(r"memoryHeaps\[\d+\]:", block)[1:]:
            heap = heap.split("memoryTypes", 1)[0]
            size = re.search(r"size\s*=\s*(\d+)", heap)
            budget = re.search(r"budget\s*=\s*(\d+)", heap)
            if size and "DEVICE_LOCAL" in heap:
                total = int(size.group(1))
                best = max(best, (total, int(budget.group(1)) if budget else total))
        cards.append({"name": name.group(1).strip(), "kind": "vulkan",
                      "total": best[0] / 2**30, "free": best[1] / 2**30,
                      "shared": dtype.group(1) == "INTEGRATED",
                      "nvidia": bool(vendor) and int(vendor.group(1), 16) == 0x10DE})
    return cards


def windows_cards():
    """Name and memory from the display drivers in the registry (read-only)."""
    import winreg
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    cards = []
    for n in range(16):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{base}\{n:04d}") as k:
                name = winreg.QueryValueEx(k, "DriverDesc")[0]
                size = winreg.QueryValueEx(k, "HardwareInformation.qwMemorySize")[0]
        except OSError:
            continue
        cards.append({"name": name, "kind": "vulkan", "total": size / 2**30,
                      "nvidia": "nvidia" in name.lower(),
                      "shared": "intel" in name.lower() and "arc" not in name.lower()})
    return cards


def linux_cards():
    """AMD cards report their memory in /sys (read-only)."""
    cards = []
    for path in glob.glob("/sys/class/drm/card*/device/mem_info_vram_total"):
        try:
            with open(path) as f:
                cards.append({"name": "AMD graphics card", "kind": "vulkan", "total": int(f.read()) / 2**30})
        except (OSError, ValueError):
            pass
    return cards


def detect():
    if platform.system() == "Darwin":
        mem = run("sysctl", "-n", "hw.memsize").strip()
        if platform.machine() == "arm64" and mem.isdigit():
            return [{"name": run("sysctl", "-n", "machdep.cpu.brand_string").strip() or "Apple Silicon",
                     "kind": "metal", "total": int(mem) / 2**30, "shared": True}]
        return []
    nvidia = parse_nvidia(run("nvidia-smi", "--query-gpu=name,memory.total,memory.free",
                              "--format=csv,noheader,nounits"))
    others = parse_vulkan(run("vulkaninfo"))
    if not others:  # vulkaninfo is missing or failed
        others = windows_cards() if os.name == "nt" else linux_cards()
    if nvidia:  # the same card also shows up in the other list
        others = [c for c in others if not c.get("nvidia")]
    return nvidia + others


def usable_gb(card):
    """Memory a model can count on. Based on the total, not on what is free at this moment."""
    if card["kind"] == "metal":
        return card["total"] / 2  # shared with the whole system
    return max(card["total"] - RESERVE_GB, 0)


def best_card(cards):
    """A dedicated card (or Apple Silicon) beats integrated graphics; then the most memory."""
    return max(cards, key=lambda c: (c["kind"] == "metal" or not c.get("shared"), usable_gb(c)), default=None)


def options(card):
    """[(model, download, need, note, state)] for this card, best quality first."""
    table = CUDA if card["kind"] == "cuda" else GGML
    room = usable_gb(card)
    fits = [m for m, _, need, _ in table if need <= room]
    prefer = PREFER[card["kind"]]
    if card.get("shared") and card["kind"] == "vulkan":
        prefer = prefer[-1:]  # integrated graphics: plenty of memory, but too slow for big models
    pick = next((m for m in prefer if m in fits), None)
    return [(m, dl, need, note, "RECOMMENDED" if m == pick else "fits" if m in fits else "does not fit")
            for m, dl, need, note in table]


def report(cards):
    lines = []
    for c in cards:
        lines.append(f"GPU: {c['name']} | {c['total']:.1f} GB"
                     + (f" | {c['free']:.1f} GB free now" if "free" in c else "")
                     + (" | shared with the system" if c.get("shared") else ""))
    best = best_card(cards)
    if not best:
        lines.append("GPU: none found")
    rows = options(best) if best else []
    if any(r[4] == "RECOMMENDED" for r in rows):
        lines += [f"USING: {best['name']}", f"APPROACH: {APPROACH[best['kind']]}"]
        lines += [f"OPTION: {m} | download {dl:.2f} GB | needs about {need:.1f} GB | {note} | {state}"
                  for m, dl, need, note, state in rows]
        need = next(r[2] for r in rows if r[4] == "RECOMMENDED")
        if best.get("free", need) < need:
            lines.append("NOTE: other programs are using the card now; close them if transcription fails or is slow")
        cpu = ""
    else:
        lines.append("APPROACH: faster-whisper (no graphics card with enough memory)")
        cpu = " | RECOMMENDED"
    lines.append("OPTION: CPU only | faster-whisper small | download 0.48 GB | works on any computer, slower" + cpu)
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vendor", choices=["nvidia", "amd", "intel", "apple"])
    ap.add_argument("--vram-gb", type=float)
    a = ap.parse_args()
    if a.vendor and a.vram_gb is None:
        ap.error("--vendor needs --vram-gb")
    if a.vendor:
        kind = {"nvidia": "cuda", "apple": "metal"}.get(a.vendor, "vulkan")
        cards = [{"name": f"{a.vendor} (given by the user)", "kind": kind, "total": a.vram_gb}]
    else:
        cards = detect()
    print("\n".join(report(cards)))


if __name__ == "__main__":
    main()
