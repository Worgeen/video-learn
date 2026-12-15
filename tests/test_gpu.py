"""Simulated computers: is the card detected, and does the recommendation match it?
Run: python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "video-learn" / "scripts"))
import gpu  # noqa: E402

AMD, INTEL, NVIDIA = "0x1002", "0x8086", "0x10de"


def vk(*cards):
    """A vulkaninfo report. Each card: (name, vendor, type, GB)."""
    out = "Vulkan Instance Version: 1.4\nDevice Properties and Extensions:\n"
    for i, (name, vendor, kind, gb) in enumerate(cards):
        out += (f"GPU{i}:\nVkPhysicalDeviceProperties:\n\tvendorID          = {vendor}\n"
                f"\tdeviceType        = PHYSICAL_DEVICE_TYPE_{kind}\n\tdeviceName        = {name}\n"
                "VkPhysicalDeviceMemoryProperties:\nmemoryHeaps: count = 2\n"
                f"\tmemoryHeaps[0]:\n\t\tsize   = {int(gb * 2**30)} (0x0)\n\t\tbudget = {int(gb * 0.9 * 2**30)} (0x0)\n"
                "\t\tflags: count = 1\n\t\t\tMEMORY_HEAP_DEVICE_LOCAL_BIT\n"
                f"\tmemoryHeaps[1]:\n\t\tsize   = {64 * 2**30} (0x0)\n\t\tbudget = {60 * 2**30} (0x0)\n"
                "\t\tflags:\n\t\t\tNone\nmemoryTypes: count = 1\n")
    return out


def analyze(smi="", vulkan="", system="Linux", machine="x86_64", sysctl=None, fallback=()):
    def fake_run(*cmd):
        return {"nvidia-smi": smi, "vulkaninfo": vulkan}.get(cmd[0]) or (sysctl or {}).get(cmd[-1], "")
    with mock.patch.object(gpu, "run", fake_run), \
            mock.patch.object(gpu.platform, "system", lambda: system), \
            mock.patch.object(gpu.platform, "machine", lambda: machine), \
            mock.patch.object(gpu, "windows_cards", lambda: list(fallback)), \
            mock.patch.object(gpu, "linux_cards", lambda: list(fallback)):
        lines = gpu.report(gpu.detect())
    get = lambda key: next((l.split(": ", 1)[1] for l in lines if l.startswith(key)), "")
    picks = [l.split(": ", 1)[1].split(" | ")[0] for l in lines if l.endswith("RECOMMENDED")]
    assert len(picks) == 1, lines  # always exactly one recommendation
    return get("APPROACH").split(" ")[0], picks[0], get("USING"), lines


BIG, MED, TURBO = "ggml-large-v3.bin", "ggml-medium.bin", "ggml-large-v3-turbo-q5_0.bin"
CPU = ("faster-whisper", "CPU only")

COMPUTERS = [
    # (computer, simulated hardware, expected engine and model)
    ("RTX 4090 24 GB", dict(smi="NVIDIA GeForce RTX 4090, 24564, 23000"), ("cuda", "large-v3")),
    ("RTX 4060 8 GB", dict(smi="NVIDIA GeForce RTX 4060, 8188, 7500"), ("cuda", "large-v3")),
    ("RTX 2060 6 GB", dict(smi="NVIDIA GeForce RTX 2060, 6144, 5500"), ("cuda", "large-v3")),
    ("GTX 1650 4 GB", dict(smi="NVIDIA GeForce GTX 1650, 4096, 3500"), ("cuda", "medium")),
    ("GTX 1060 3 GB", dict(smi="NVIDIA GeForce GTX 1060 3GB, 3072, 2800"), ("cuda", "small")),
    ("MX 2 GB", dict(smi="NVIDIA GeForce MX150, 2048, 1900"), CPU),
    ("RX 7900 XTX 24 GB", dict(vulkan=vk(("Radeon RX 7900 XTX", AMD, "DISCRETE_GPU", 23.9))), ("whispercpp", BIG)),
    ("RX 6600 8 GB", dict(vulkan=vk(("Radeon RX 6600", AMD, "DISCRETE_GPU", 7.9))), ("whispercpp", BIG)),
    ("RX 570 4 GB", dict(vulkan=vk(("Radeon RX 570", AMD, "DISCRETE_GPU", 3.75))), ("whispercpp", MED)),
    ("RX 550 2 GB", dict(vulkan=vk(("Radeon RX 550", AMD, "DISCRETE_GPU", 1.9))), CPU),
    ("Arc A770 16 GB", dict(vulkan=vk(("Intel(R) Arc(TM) A770", INTEL, "DISCRETE_GPU", 15.9))), ("whispercpp", BIG)),
    ("Intel integrated, 16 GB shared", dict(vulkan=vk(("Intel(R) Iris(R) Xe", INTEL, "INTEGRATED_GPU", 15.8))), ("whispercpp", TURBO)),
    ("Apple M1 8 GB", dict(system="Darwin", machine="arm64", sysctl={"hw.memsize": str(8 * 2**30)}), ("whispercpp", MED)),
    ("Apple M3 Pro 18 GB", dict(system="Darwin", machine="arm64", sysctl={"hw.memsize": str(18 * 2**30)}), ("whispercpp", BIG)),
    ("Intel Mac", dict(system="Darwin", sysctl={"hw.memsize": str(16 * 2**30)}), CPU),
    ("No graphics card", dict(), CPU),
    ("Software renderer only", dict(vulkan=vk(("llvmpipe", "0x10005", "CPU", 31))), CPU),
    ("AMD without vulkaninfo", dict(fallback=[{"name": "Radeon RX 6700", "kind": "vulkan", "total": 10.0}]), ("whispercpp", BIG)),
]


class Recommendation(unittest.TestCase):
    def test_computers(self):
        for name, hardware, expected in COMPUTERS:
            with self.subTest(name):
                engine, model, _, _ = analyze(**hardware)
                print(f"{name:32} -> {engine:15} {model}")
                self.assertEqual((engine, model), expected)

    def test_laptop_uses_the_dedicated_card(self):
        _, model, using, lines = analyze(
            smi="NVIDIA GeForce RTX 3050, 4096, 3900",
            vulkan=vk(("Intel(R) UHD", INTEL, "INTEGRATED_GPU", 16), ("NVIDIA GeForce RTX 3050", NVIDIA, "DISCRETE_GPU", 4)))
        self.assertEqual((using, model), ("NVIDIA GeForce RTX 3050", "medium"))
        self.assertEqual(sum(l.startswith("GPU:") for l in lines), 2)  # NVIDIA is listed once

    def test_stronger_amd_beats_weak_nvidia(self):
        engine, model, using, _ = analyze(
            smi="NVIDIA GeForce GT 1030, 2048, 1900", vulkan=vk(("Radeon RX 6800", AMD, "DISCRETE_GPU", 16)))
        self.assertEqual((engine, model, using), ("whispercpp", BIG, "Radeon RX 6800"))

    def test_busy_card_keeps_recommendation_and_warns(self):
        _, model, _, lines = analyze(smi="NVIDIA GeForce RTX 3060, 12288, 900")
        self.assertEqual(model, "large-v3")
        self.assertTrue(any(l.startswith("NOTE:") for l in lines))


if __name__ == "__main__":
    unittest.main()
