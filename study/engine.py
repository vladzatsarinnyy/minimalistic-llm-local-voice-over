"""The only interface to the neural synthesizer. No downloads in this module."""
import gc
import hashlib
import json
import os
from typing import Protocol

from .config import ROOT, REVISIONS, LANGS

MANIFEST = json.loads((ROOT / "manifest.json").read_text())


def folder(variant):
    return ROOT / "models" / variant


def verify(variant, path, hashes=False):
    for name, (size, digest) in MANIFEST[variant].items():
        f = path / name
        if not f.is_file() or f.stat().st_size != size:
            raise ValueError(f"Модель {variant} не готова. Проверьте {f} и повторите загрузку модели.")
        if hashes and digest:
            with f.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError(f"Ошибка контрольной суммы {f}. Повторите загрузку с --force.")


class Engine(Protocol):
    def synth(self, text: str, language: str) -> tuple[bytes, int]:
        """Return mono PCM16 little endian and sample rate."""
        ...


def offline():
    for key in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_HUB_DISABLE_TELEMETRY",
                "DO_NOT_TRACK", "HF_HUB_DISABLE_IMPLICIT_TOKEN"):
        os.environ[key] = "1"
    os.environ["GRADIO_ANALYTICS_ENABLED"] = "False"


class Qwen:
    def __init__(self, voice):
        offline()
        self.voice = voice
        variant = voice.model_variant
        path = folder(variant)
        verify(variant, path)
        revision = path / "revision.txt"
        if not revision.is_file() or revision.read_text().strip() != REVISIONS[variant]:
            raise ValueError("Версия модели отличается. Повторите загрузку.")
        import torch
        if voice.device == "cuda":
            if not torch.cuda.is_available():
                raise RuntimeError("CUDA недоступна. Проверьте драйвер NVIDIA и запустите check.bat.")
            torch.cuda.reset_peak_memory_stats()
        else:
            torch.set_num_threads(min(6, torch.get_num_threads()))
        import onnxruntime
        onnxruntime.disable_telemetry_events()
        from qwen_tts import Qwen3TTSModel
        self.model = Qwen3TTSModel.from_pretrained(
            str(path), device_map="cuda:0" if voice.device == "cuda" else "cpu",
            dtype=torch.bfloat16, attn_implementation="sdpa", local_files_only=True,
        )
        if voice.speaker_id not in self.model.get_supported_speakers():
            raise ValueError(f"tts.speaker_id — модель не поддерживает {voice.speaker_id}")

    def synth(self, text, language):
        import numpy as np
        import torch
        voice = self.voice
        with torch.inference_mode():
            waves, rate = self.model.generate_custom_voice(
                text=text, language=LANGS[language], speaker=voice.speaker_id,
                instruct=voice.style if voice.model_variant.startswith("1.7") else None,
                max_new_tokens=1536,
            )
        signal = np.asarray(waves[0], dtype=np.float32).reshape(-1)
        if not signal.size or not np.isfinite(signal).all() or np.max(np.abs(signal)) < 1e-5:
            raise ValueError("Модель вернула пустой или повреждённый звук. Повторите фрагмент.")
        if len(signal) / rate > 121:
            raise ValueError("Превышена длина фрагмента. Разделите его маркером <!-- pause -->.")
        return (np.clip(signal, -1, 1) * 32767).astype("<i2").tobytes(), rate

    def stats(self):
        import torch
        import psutil
        p = psutil.Process().memory_info()
        result = f"RAM процесса {getattr(p, 'peak_wset', p.rss) / 2**30:.2f} ГиБ"
        if self.voice.device == "cuda":
            result += f"  ·  пик VRAM PyTorch {torch.cuda.max_memory_allocated() / 2**30:.2f} ГиБ"
        return result


class Session:
    def __init__(self):
        self.engine = None

    def release(self):
        self.engine = None
        gc.collect()
        import sys
        if "torch" in sys.modules:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def get(self, voice):
        if self.engine is None or self.engine.voice != voice:
            self.release()
            self.engine = Qwen(voice)
        return self.engine
