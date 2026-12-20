"""Explicit network step. Receives only a model ID, never a document."""
import argparse
import os

from study.config import REVISIONS
from study.engine import MANIFEST, folder, verify


def download(variant, force=False):
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_XET"] = "1"
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "120")
    from huggingface_hub import hf_hub_download
    path = folder(variant)
    revision = REVISIONS[variant]
    for name in MANIFEST[variant]:
        print(name, flush=True)
        hf_hub_download(repo_id=f"Qwen/Qwen3-TTS-12Hz-{variant}", revision=revision,
                        filename=name, local_dir=path, force_download=force, token=False)
    verify(variant, path, hashes=True)
    (path / "revision.txt").write_text(revision)
    print("OK", path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("variant", choices=REVISIONS, nargs="?", default="1.7B-CustomVoice")
    parser.add_argument("--force", action="store_true")
    options = parser.parse_args()
    download(options.variant, options.force)
