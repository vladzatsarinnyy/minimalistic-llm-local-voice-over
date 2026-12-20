import sys
from study.config import ROOT, REVISIONS, load
from study.engine import offline, verify, folder
from study.render import ffmpeg

offline()
import torch

print("Python", sys.version)
print("PyTorch", torch.__version__, "CUDA", torch.version.cuda)
print("FFmpeg", ffmpeg())
if torch.cuda.is_available():
    props = torch.cuda.get_device_properties(0)
    print(props.name, f"{props.total_memory / 2**30:.1f} GiB")
    x = torch.ones(8, device="cuda", dtype=torch.bfloat16)
    print("Тест CUDA", (x * 2).sum().item(), "(ожидается 16)")
else:
    print("CUDA недоступна. Проверьте драйвер NVIDIA и версию PyTorch.")
print("Настройки", load(ROOT / "config.yaml").tts)
for variant in REVISIONS:
    path = folder(variant)
    if path.exists():
        verify(variant, path, hashes=True)
        if (path / "revision.txt").read_text().strip() != REVISIONS[variant]:
            raise ValueError(f"{variant} — обновите файлы модели.")
        print(variant, "OK")
    else:
        print(variant, "не загружена")
from qwen_tts import Qwen3TTSModel
print("Импорт Qwen3-TTS выполнен.")
