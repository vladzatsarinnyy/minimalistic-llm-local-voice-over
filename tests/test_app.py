import tempfile
import threading
import unittest
import wave
from pathlib import Path

from docx import Document
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from study.config import ROOT, Rule, SpokenHeader, load, validate
from study.engine import verify
from study.extract import extract, save_copy
from study.render import Cancelled, duration, render
from study.speech import prepare, chunks


class Tone:
    def __init__(self):
        self.calls = []

    def synth(self, text, lang):
        self.calls.append((text, lang))
        return b"\x10\x00" * 2400, 24000


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.dest = self.base / "output"
        self.cfg = load(ROOT / "config.yaml")
        self.cfg.spoken_header = SpokenHeader()
        self.cfg.pronunciation_replacements = [Rule(source="SQL", spoken="эс кью эл", language="ru")]
        self.tone = Tone()
        self.events = []
        self.stop = threading.Event()
        self.content = "# Модуль 1\n## Блок 2\n### Вопрос 3. Что такое SQL?\nОтвет.\n\n1. Один.\n2. Два.\n### Вопрос 1. Где?\nЗдесь."

    def prep(self, text=None):
        return prepare(self.content if text is None else text, self.cfg)[0]

    def render(self, tracks, **opts):
        render(self.cfg, tracks, self.dest, lambda _: self.tone, self.stop,
               lambda k, v: self.events.append((k, v)), **opts)

    def test_validation(self):
        for key, value in [("speaker_id", "TO_BE_SELECTED"), ("speed", 0.1), ("language", "xx")]:
            data = self.cfg.model_dump()
            data["tts"][key] = value
            with self.assertRaisesRegex(ValueError, "tts." + key):
                validate(data)
        with self.assertRaisesRegex(ValueError, "pauses.explicit_ms"):
            validate({**self.cfg.model_dump(), "pauses": {"explicit_ms": -2}})

    def test_parser(self):
        a, b = self.prep()
        self.assertEqual(a.item.header, "Модуль один. Блок два. Вопрос третий.")
        self.assertEqual(b.item.number, 1)
        self.assertEqual(a.segments[1].text, "Что такое эс кью эл?")
        self.assertEqual([s.pause for s in a.segments], [0, 400, 500, 250])
        self.assertIn("SQL", a.item.title)

    def test_dotted_question_numbers(self):
        tracks = self.prep(
            "# Модуль 1\n## Блок 1\n"
            "### Вопрос 1.1. Первая тема\nОтвет.\n"
            "### Вопрос 1.2.1. Вторая тема\nОтвет.\n"
            "### Вопрос 1.01. Третья тема\nОтвет."
        )
        self.assertEqual([t.item.number for t in tracks], ["1.1", "1.2.1", "1.01"])
        self.assertEqual(tracks[1].item.header, "Модуль один. Блок один. Вопрос один точка два точка один.")
        self.assertEqual(tracks[2].item.header, "Модуль один. Блок один. Вопрос один точка ноль один.")
        self.assertEqual(tracks[1].item.title, "Вторая тема")
        self.render(tracks)
        block = self.dest / "module_01/block_01"
        self.assertEqual(
            {path.name for path in block.glob("*.wav")},
            {"question_1_1.wav", "question_1_2_1.wav", "question_1_01.wav", "block_01.wav"},
        )
        with self.assertRaises(FileExistsError):
            self.render(tracks)

    def test_bad_dotted_numbers(self):
        for heading in ("1.2", "1..2. Тема", "0.0. Тема"):
            with self.subTest(heading=heading), self.assertRaises(ValueError):
                self.prep(f"# Модуль 1\n### Вопрос {heading}\nОтвет.")
        with self.assertRaisesRegex(ValueError, "повтор"):
            self.prep("# Модуль 1\n### Вопрос 1.2. Тема\nОтвет.\n### Вопрос 1.2. Другая тема\nОтвет.")

    def test_dotted_number_in_legacy(self):
        self.cfg.legacy_format.enabled = True
        track, = self.prep("Блок 1. Вопрос 2.3. Тема\nОтвет.")
        self.assertEqual(track.item.number, "2.3")
        self.assertEqual(track.item.header, "Блок один. Вопрос два точка три.")

    def test_spoken_header_options(self):
        from itertools import product
        parts = ["Модуль один.", "Блок два.", "Вопрос третий."]
        for flags in product((False, True), repeat=3):
            with self.subTest(flags=flags):
                for key, enabled in zip(("module", "block", "question"), flags):
                    setattr(self.cfg.spoken_header, key, enabled)
                track = self.prep()[0]
                header = " ".join(part for part, enabled in zip(parts, flags) if enabled)
                self.assertEqual(track.item.header, header)
                title = track.segments[int(any(flags))]
                self.assertEqual(title.text, "Что такое эс кью эл?")
                self.assertEqual(title.pause, 400 if header else 0)

    def test_bad_material(self):
        for bad in ["### Вопрос 1. Тема\nТекст", "# Модуль 1\n### Вопрос 1.\nОтвет",
                    self.content + "\n### Вопрос 8. Пусто\n<!-- photo -->",
                    self.content + "\n### Вопрос 1. Повтор\nОтвет", "# Модуль 1\n## Блок x"]:
            with self.assertRaises(ValueError):
                self.prep(bad)

    def test_replacements(self):
        self.cfg.scenario = "plain_text"
        self.cfg.pronunciation_replacements.append(Rule(source="эс", spoken="повторная замена"))
        a, = self.prep("Язык SQL и sql, MySQL. <!-- pause --> <!-- lang:en --> SQL.")
        self.assertEqual(a.segments[0].text, "Язык эс кью эл и эс кью эл, MySQL.")
        self.assertEqual(a.segments[1].lang, "en")
        self.assertEqual(a.segments[1].text, "SQL.")
        self.assertEqual(a.segments[1].pause, 650)

    def test_long(self):
        text = "Сложное предложение. " * 120
        parts = list(chunks(text))
        self.assertTrue(all(len(x) <= 280 for x in parts))
        self.assertEqual(" ".join(parts), text.strip())

    def test_legacy(self):
        self.cfg.legacy_format.enabled = True
        text = (ROOT / "prepared/legacy.md").read_text(encoding="utf-8")
        a, b = self.prep(text)
        self.assertEqual(a.item.header, "Блок один. Вопрос первый.")
        self.assertIn("На схеме", a.preview())
        self.assertNotIn("photo", a.preview())
        self.assertNotIn("абзац.", a.preview())
        self.cfg.legacy_format.map_module_label_to_spoken_label = "Модуль"
        self.assertIn("Модуль", self.prep(text)[0].item.header)

    def test_wav_join_and_cache(self):
        tracks = self.prep()
        self.render(tracks)
        block = self.dest / "module_01/block_02"
        a = block / "question_003.wav"
        b = block / "question_001.wav"
        ab = block / "block_02.wav"
        self.assertAlmostEqual(duration(a), 1.55)
        self.assertAlmostEqual(duration(ab), duration(a) + duration(b) + 0.9)
        self.assertEqual(len(self.tone.calls), 7)
        with self.assertRaises(FileExistsError):
            self.render(tracks)
        self.render(tracks, replace=True)
        self.assertEqual(len(self.tone.calls), 7)
        self.render(self.prep(self.content + " Ещё."), replace=True)
        self.assertEqual(len(self.tone.calls), 10)
        self.assertTrue(self.tone.calls[-1][0].endswith("Ещё."))

    def test_cancel(self):
        self.stop.set()
        with self.assertRaises(Cancelled):
            self.render(self.prep())
        self.assertFalse(list(self.dest.rglob("*.wav")))

    def test_plain_mp3(self):
        self.cfg.scenario = "plain_text"
        self.cfg.output.format = "both"
        self.cfg.tts.speed = 1.1
        self.render(self.prep("Раз. <!-- next audio --> Два."))
        self.assertEqual(len(self.tone.calls), 2)
        self.assertGreater((self.dest / "text.mp3").stat().st_size, 200)
        self.assertTrue(0.9 < duration(self.dest / "text.wav") < 1.2)
        self.assertFalse((self.dest / "part_001.wav").exists())

    def test_no_block(self):
        self.cfg.output.question_files = False
        self.render(self.prep("# Модуль 2\n### Вопрос 3. Тема\nОтвет"))
        self.assertTrue((self.dest / "module_02/module_02.wav").exists())
        self.assertEqual(len(list(self.dest.rglob("*.wav"))), 1)

    def test_missing_model(self):
        with self.assertRaisesRegex(ValueError, "не готова"):
            verify(self.cfg.tts.model_variant, self.base)

    def test_docx(self):
        d = Document()
        d.add_paragraph("Сначала")
        d.add_table(1, 1).cell(0, 0).text = "Ячейка"
        d.add_paragraph("Конец")
        path = self.base / "учёба.docx"
        d.save(path)
        text, warnings = extract(path)
        self.assertEqual(text, "Сначала\n\nЯчейка\n\nКонец")
        self.assertTrue(warnings)

    def test_txt(self):
        path = self.base / "test.txt"
        path.write_text("Русский. English.", encoding="utf-8-sig")
        a, _ = save_copy(path, self.base)
        b, _ = save_copy(path, self.base)
        self.assertNotEqual(a, b)
        self.assertEqual(extract(a)[0], "Русский. English.")
        path.write_bytes(b"\xff")
        with self.assertRaisesRegex(ValueError, "test.txt"):
            extract(path)

    def test_pdf(self):
        path = self.base / "file.pdf"
        writer = PdfWriter()
        writer.add_blank_page(200, 200)
        writer.write(path)
        with self.assertRaisesRegex(ValueError, "OCR"):
            extract(path)
        page = writer.add_blank_page(200, 200)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"):
            DictionaryObject({NameObject("/F1"): font})})
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 14 Tf 10 50 Td (Audio) Tj ET")
        page[NameObject("/Contents")] = stream
        writer.write(path)
        text, warnings = extract(path)
        self.assertIn("Audio", text)
        self.assertIn("Страница 2", text)
        self.assertIn("Страница 1", warnings[0])
        writer.encrypt("protected")
        writer.write(path)
        with self.assertRaisesRegex(ValueError, "паролем"):
            extract(path)


if __name__ == "__main__":
    unittest.main()
