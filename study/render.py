"""Stream mono audio to disk, caching complete tracks only."""
import hashlib
import json
import shutil
import subprocess
import tempfile
import wave
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from .config import REVISIONS
from .engine import Engine


class Cancelled(Exception):
    pass


def ffmpeg():
    import imageio_ffmpeg
    try:
        binary = imageio_ffmpeg.get_ffmpeg_exe()
        run([binary, "-version"])
        return binary
    except Exception as exc:
        raise RuntimeError("FFmpeg не найден. Переустановите imageio-ffmpeg или выберите WAV и темп 1.0.") from exc


def run(cmd, data=None):
    result = subprocess.run(cmd, input=data, capture_output=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError("FFmpeg — " + result.stderr.decode(errors="replace")[-600:])
    return result.stdout


def pcm(audio, speed, binary):
    data, rate = audio
    if not data or len(data) % 2 or rate < 1:
        raise ValueError("Некорректный звук от TTS.")
    if speed != 1:
        data = run([binary, "-loglevel", "error", "-f", "s16le", "-ar", str(rate),
                    "-ac", "1", "-i", "-", "-af", f"atempo={speed}", "-f", "s16le", "-"], data)
    if not data:
        raise ValueError("Пустой звуковой фрагмент.")
    return data, rate


def write_track(path, track, engine: Engine, speed, binary, tick, check):
    rate = None
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 24000, 0, "NONE", ""))  # Keep the original error if the first call fails.
        for i, segment in enumerate(track.segments):
            check()
            tick(i)
            data, sr = pcm(engine.synth(segment.text, segment.lang), speed, binary)
            if rate is None:
                rate = sr
                out.setparams((1, 2, sr, 0, "NONE", ""))
            if rate != sr:
                raise ValueError("Разные частоты звука.")
            check()
            out.writeframesraw(bytes(2 * round(rate * segment.pause / 1000)))
            out.writeframesraw(data)


def join(sources, target, delay, check):
    rate = None
    with wave.open(str(target), "wb") as out:
        out.setparams((1, 2, 24000, 0, "NONE", ""))
        for source in sources:
            with wave.open(str(source), "rb") as src:
                if rate is None:
                    rate = src.getframerate()
                    out.setparams((1, 2, rate, 0, "NONE", ""))
                else:
                    out.writeframesraw(bytes(2 * round(rate * delay / 1000)))
                if (src.getframerate(), src.getnchannels(), src.getsampwidth()) != (rate, 1, 2):
                    raise ValueError("Несовместимый формат WAV.")
                while data := src.readframes(65536):
                    check()
                    out.writeframesraw(data)


def names(track):
    item = track.item
    if not item.module:
        return Path(f"part_{item.number:03}"), Path("text")
    parent = Path(f"module_{item.module:02}")
    if item.block:
        parent /= f"block_{item.block:02}"
    number = item.number.replace(".", "_") if isinstance(item.number, str) else f"{item.number:03}"
    return parent / f"question_{number}", parent / parent.name


def modes(cfg):
    o = cfg.output
    return (o.question_files, o.block_files) if cfg.scenario == "exam_material" else (o.plain_parts, o.plain_join)


def extensions(cfg):
    return ["wav", "mp3"] if cfg.output.format == "both" else [cfg.output.format]


def conflicts(cfg, tracks, dest):
    for track in tracks:
        for enabled, base in zip(modes(cfg), names(track)):
            if enabled and any((dest / base).with_suffix("." + ext).exists() for ext in extensions(cfg)):
                return True
    return False


def duration(path):
    with wave.open(str(path), "rb") as f:
        return f.getnframes() / f.getframerate()


def cache_key(track, cfg):
    values = [2, REVISIONS[cfg.tts.model_variant], cfg.tts.model_dump(),
              [asdict(s) for s in track.segments]]
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def render(cfg, tracks, dest, get_engine, stop, event, replace=False, test=False):
    """Call event(kind, value) on the worker thread."""
    def check():
        if stop.is_set():
            raise Cancelled()

    singles, groups = modes(cfg)
    o = cfg.output
    formats = ["wav"] if test else extensions(cfg)
    binary = ffmpeg() if cfg.tts.speed != 1 or "mp3" in formats else None
    dest.mkdir(parents=True, exist_ok=True)
    if not test and not replace and conflicts(cfg, tracks, dest):
        raise FileExistsError("Файлы уже существуют. Выберите другую папку.")
    cache = dest.parent / ".study_cache"
    if o.cache and not test:
        cache.mkdir(exist_ok=True)
    grouped = {}
    total = sum(len(t.segments) for t in tracks)
    done = 0

    def publish(source, base):
        check()
        seconds = duration(source)
        target = dest / base
        target.parent.mkdir(parents=True, exist_ok=True)
        for ext in formats:
            path = target.with_suffix("." + ext)
            pending = path.with_name("." + uuid4().hex + "." + ext)
            try:
                if ext == "wav":
                    shutil.copyfile(source, pending)
                else:
                    run([binary, "-loglevel", "error", "-nostdin", "-i", str(source),
                         "-c:a", "libmp3lame", "-b:a", "128k", str(pending)])
                check()
                if not replace and path.exists():
                    raise FileExistsError(f"Файл уже существует — {path}")
                pending.replace(path)
                event("file", (path, seconds))
            finally:
                pending.unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        for i, track in enumerate(tracks):
            check()
            single, block = names(track)
            source = Path(tmp) / f"{i}.wav"
            cached = cache / (cache_key(track, cfg) + ".wav")
            use_cache = o.cache and not test
            if use_cache and cached.exists():
                source = cached
                event("info", f"{single} · из кэша")
            else:
                def tick(index):
                    event("progress", ((done + index) / total, f"{single}   ·   {index+1} / {len(track.segments)}"))
                tick(0)
                engine = get_engine(cfg.tts)
                check()
                write_track(source, track, engine, cfg.tts.speed, binary, tick, check)
                if use_cache:
                    source.replace(cached)
                    source = cached
            done += len(track.segments)
            if test:
                publish(source, Path("preview"))
            elif singles:
                publish(source, single)
            if groups and not test:
                grouped.setdefault(block, []).append(source)
            event("progress", (done / total, str(single)))
        for block, sources in grouped.items():
            check()
            event("info", f"Сборка {block}")
            combined = Path(tmp) / "combined.wav"
            join(sources, combined, cfg.pauses.between_questions_ms, check)
            publish(combined, block)
