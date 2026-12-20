from pathlib import Path


def read_text(file):
    path = Path(file)
    try:
        if path.suffix.lower() not in (".txt", ".md", ".markdown"):
            raise ValueError("Для озвучки нужен TXT или Markdown. Сначала извлеките текст.")
        text = path.read_text(encoding="utf-8-sig")
        if not text.strip():
            raise ValueError("Файл пуст.")
        return text
    except Exception as exc:
        raise ValueError(f"{path} — {exc}") from exc


def extract(path):
    path = Path(path)
    ext = path.suffix.lower()
    warnings = []
    sections = []
    if ext in (".txt", ".md", ".markdown"):
        return read_text(path), warnings
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            doc = PdfReader(path)
            if doc.is_encrypted and not doc.decrypt(""):
                raise ValueError("PDF защищён паролем. Нужна доступная копия.")
            for n, page in enumerate(doc.pages, 1):
                content = (page.extract_text() or "").strip()
                if not content:
                    warnings.append(f"Страница {n} — текст не найден.")
                else:
                    sections.append(f"<!-- Страница {n} -->\n{content}")
            if not sections:
                raise ValueError("Текстовый слой не найден. OCR не поддерживается в этой версии.")
        elif ext == ".docx":
            from docx import Document
            from docx.table import Table
            for item in Document(path).iter_inner_content():
                if isinstance(item, Table):
                    warnings.append("Проверьте порядок и объединённые ячейки таблицы.")
                    for row in item.rows:
                        sections.append(" | ".join(cell.text for cell in row.cells))
                else:
                    sections.append(item.text)
        else:
            raise ValueError("Допустимы PDF, DOCX, TXT, MD.")
        text = "\n\n".join(sections)
        if not text.strip(" \n\t|"):
            raise ValueError("Не найден текст.")
        return text, warnings
    except Exception as exc:
        raise ValueError(f"{path} — {exc}") from exc


def save_copy(path, directory):
    text, warnings = extract(path)
    directory.mkdir(parents=True, exist_ok=True)
    for i in range(1, 100000):
        suffix = "" if i == 1 else f"_{i}"
        dest = directory / f"{path.stem}{suffix}.md"
        try:
            with dest.open("x", encoding="utf-8") as file:
                file.write(text)
            return dest, warnings
        except FileExistsError:
            continue
    raise ValueError("Не удалось подобрать свободное имя.")
