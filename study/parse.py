import re
from dataclasses import dataclass

from num2words import num2words


QUESTION_NUMBER = r"([0-9]+(?:\.[0-9]+)*)\.(?![0-9.])"


@dataclass
class Item:
    module: int
    block: int
    number: int | str
    title: str
    body: str
    header: str = ""

    @property
    def label(self):
        if not self.module:
            return f"Часть {self.number}"
        block = f"  /  Блок {self.block}" if self.block else ""
        return f"М{self.module}{block}  /  В{self.number}    {self.title}"


def question_number(raw):
    return raw if "." in raw else int(raw)


def spoken_component(component):
    digits = component.lstrip("0")
    prefix = ["ноль"] * (len(component) - len(digits))
    if digits:
        prefix.append(num2words(int(digits), lang="ru"))
    return " ".join(prefix)


def header(item, options, module_label):
    parts = []
    if options.module:
        parts.append(f"{module_label} {num2words(item.module, lang='ru')}.")
    if item.block and options.block:
        parts.append(f"Блок {num2words(item.block, lang='ru')}.")
    if options.question:
        q = item.number
        if isinstance(q, str):
            spoken = " точка ".join(spoken_component(part) for part in q.split("."))
        else:
            spoken = num2words(q, lang="ru", to="ordinal")
        parts.append(f"Вопрос {spoken}.")
    return " ".join(parts)


def legacy(text, old):
    pattern = (r"(?im)^\s*" + re.escape(old.module_label) + r"\s+(\d+)\.\s*" +
               re.escape(old.question_label) + r"\s+" + QUESTION_NUMBER + r"[ \t]*([^\n]*)$")
    text = re.sub(r"(?im)^\s*абзац\.\s*$", "\n\n", text)
    text = re.sub(r"(?i)(?<!\w)абзац\.(?=\s|$)", "\n\n", text)
    records = []
    for part in text.split(old.separator):
        if not part.strip():
            continue
        matches = list(re.finditer(pattern, part))
        if not matches or part[:matches[0].start()].strip():
            raise ValueError("Старый формат — ожидается «Блок 1. Вопрос 1. Формулировка» в начале каждого фрагмента.")
        for i, match in enumerate(matches):
            end = matches[i+1].start() if i+1 < len(matches) else len(part)
            m, q, title = match.groups()
            records.append(Item(int(m), 0, question_number(q), title.strip(), part[match.end():end].strip()))
    return records


def structured(text):
    m = b = 0
    current = None
    modules, blocks = set(), set()
    items = []
    errors = []
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        module = re.fullmatch(r"#\s+Модуль\s+(\d+)", s, re.I)
        block = re.fullmatch(r"##\s+Блок\s+(\d+)", s, re.I)
        question = re.fullmatch(r"###\s+Вопрос\s+" + QUESTION_NUMBER + r"[ \t]*(.*)", s, re.I)
        if module:
            current, m, b = None, int(module[1]), 0
            if m in modules or not m:
                errors.append(f"Строка {n} — повтор или нулевой номер модуля.")
            modules.add(m)
        elif block:
            current, b = None, int(block[1])
            if not m or not b or (m, b) in blocks:
                errors.append(f"Строка {n} — блок без модуля, повтор или нулевой номер.")
            blocks.add((m, b))
        elif question:
            if not m:
                errors.append(f"Строка {n} — перед вопросом нужен # Модуль N.")
            current = Item(m, b, question_number(question[1]), question[2], "")
            items.append(current)
        elif re.match(r"^#{1,3}(?!#)", s) or re.match(r"^#+\s*(модуль|блок|вопрос)\b", s, re.I):
            errors.append(f"Строка {n} — неверный заголовок «{s[:75]}».")
            current = None
        elif current is not None:
            current.body += line + "\n"
        elif s and not re.fullmatch(r"<!--.*?-->", s):
            errors.append(f"Строка {n} — текст вне вопроса.")
    if errors:
        raise ValueError("\n".join(errors[:20]))
    return items


def parse(text, cfg):
    warnings = []
    if cfg.scenario == "plain_text":
        parts = re.split(r"<!--\s*next audio\s*-->", text, flags=re.I)
        items = [Item(0, 0, i, "", part) for i, part in enumerate(
            (p for p in parts if p.strip()), 1)]
        if not items:
            raise ValueError("Текст пуст.")
        return items, warnings
    old = cfg.legacy_format
    items = legacy(text, old) if old.enabled else structured(text)
    if not items:
        raise ValueError("Вопросов нет. Нужен заголовок «### Вопрос 1. Формулировка».")
    label = old.map_module_label_to_spoken_label if old.enabled else "Модуль"
    seen = set()
    for item in items:
        key = item.module, item.block, item.number
        if key in seen or item.module < 1 or not str(item.number).strip("0."):
            raise ValueError(f"{item.label} — повтор или нулевой номер.")
        seen.add(key)
        item.header = header(item, cfg.spoken_header, label)
        lines = [s for s in item.body.splitlines() if s.strip() and not s.strip().startswith("<!--")]
        if lines and (all(re.match(r"^\s*(?:\d+[.)]|[-*•])\s+", s) for s in lines)
                      or (len(lines) >= 2 and all(len(s) < 85 and not s.endswith((".", "!", "?")) for s in lines))):
            warnings.append(f"{item.label} — возможен список тем. Он прозвучит буквально.")
    if old.enabled:
        example = items[0].header or "сразу формулировка вопроса"
        warnings.insert(0, f"Старый формат. Начало первого вопроса — {example}")
    return items, warnings
