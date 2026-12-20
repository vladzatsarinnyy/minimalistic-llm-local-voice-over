import re
import textwrap
from dataclasses import dataclass

from .parse import parse, Item


@dataclass(frozen=True)
class Segment:
    text: str
    lang: str
    pause: int


@dataclass
class Track:
    item: Item
    segments: list[Segment]
    changes: list[str]

    def preview(self):
        lines = [self.item.label]
        if self.changes:
            lines.append("Замены    " + "   ·   ".join(dict.fromkeys(self.changes)))
        for s in self.segments:
            if s.pause:
                lines.append(f"   {s.pause} мс тишины")
            lines.append(f"[{s.lang}]  {s.text}")
        return "\n".join(lines)


def clean(text):
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}\s+|>\s*|[-*+]\s+)", "", text)
    text = re.sub(r"(\*\*|__|~~|\x60|\*)(.+?)\1", r"\2", text)
    return " ".join(text.split())


def replace(text, lang, rules, changes):
    applicable = [r for r in rules if r.language in ("auto", lang)]
    if not applicable:
        return text
    terms = [r"(?<!\w)(" + ("(?:" if r.case_sensitive else "(?i:") +
             re.escape(r.source) + r"))(?!\w)" for r in applicable]

    def apply(m):
        rule = applicable[m.lastindex - 1]
        changes.append(f"{m[0]} → {rule.spoken}")
        return rule.spoken

    return re.sub("|".join(terms), apply, text)


def chunks(text, limit=280):
    piece = ""
    for sentence in re.split(r"(?<=[.!?…])\s+(?=[^\d])", text):
        if len(piece) + len(sentence) + 1 <= limit:
            piece = (piece + " " + sentence).strip()
            continue
        if piece:
            yield piece
        parts = textwrap.wrap(sentence, limit, break_on_hyphens=False)
        yield from parts[:-1]
        piece = parts[-1]
    if piece:
        yield piece


def prepare(text, cfg):
    items, warnings = parse(text, cfg)
    if cfg.tts.model_variant.startswith("0.6") and cfg.tts.style:
        warnings.append("0.6B не поддерживает инструкцию стиля. Она будет отключена.")
    if "![" in text or "<!-- photo" in text:
        warnings.append("Проверьте описания изображений. Графика не озвучивается.")
    tracks = []
    p = cfg.pauses
    for item in items:
        segments, changes = [], []

        def append(raw, gap, preferred, name):
            initial = len(segments)
            lang = preferred
            pending = gap
            marked = re.split(r"(<!--.*?-->|\n[ \t]*\n+)", raw, flags=re.S)
            for part in marked:
                if part.startswith("<!--"):
                    tag = part[4:-3].strip().lower()
                    if tag == "pause":
                        pending = p.explicit_ms
                    elif tag.startswith("lang"):
                        if tag not in ("lang:ru", "lang:en", "lang:auto"):
                            raise ValueError(f"{item.label} — неизвестная метка {part}")
                        lang = tag[5:]
                    continue
                if not part.strip() and "\n" in part:
                    if len(segments) > initial and pending == 0:
                        pending = p.between_paragraphs_ms
                    continue
                phrase = clean(part)
                if not re.search(r"\w", phrase):
                    continue
                context = lang if lang != "auto" else ("ru" if re.search("[А-Яа-яЁё]", phrase) else "en")
                phrase = replace(phrase, context, cfg.pronunciation_replacements, changes)
                for chunk in chunks(phrase):
                    segments.append(Segment(chunk, lang, pending if segments else 0))
                    pending = 0
            if len(segments) == initial:
                raise ValueError(f"{item.label} — {name}. Проверьте материал до озвучки.")

        if item.module:
            if item.header:
                append(item.header, 0, "ru", "нет номера")
            append(item.title, p.after_module_question_header_ms, cfg.tts.language, "пустая формулировка")
        append(item.body, p.after_question_text_ms if item.module else 0, cfg.tts.language, "нет текста ответа" if item.module else "пустой текст")
        tracks.append(Track(item, segments, changes))
    return tracks, warnings
