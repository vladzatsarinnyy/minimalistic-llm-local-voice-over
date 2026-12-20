from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

ROOT = Path(__file__).resolve().parents[1]
REVISIONS = {
    "1.7B-CustomVoice": "0c0e3051f131929182e2c023b9537f8b1c68adfe",
    "0.6B-CustomVoice": "85e237c12c027371202489a0ec509ded67b5e4b5",
}
VOICES = ("ryan", "aiden", "serena", "vivian", "uncle_fu", "ono_anna", "sohee", "eric", "dylan")
LANGS = {"auto": "Auto", "ru": "Russian", "en": "English"}
Lang = Literal["auto", "ru", "en"]
Delay = Annotated[int, Field(ge=0, le=30000)]
Text = Annotated[str, Field(min_length=1)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def filled(cls, value):
        if isinstance(value, str) and value.startswith("TO_BE_"):
            raise ValueError("заполните поле")
        return value


class Extraction(Schema):
    formats: list[Literal["pdf", "docx", "txt", "md"]] = Field(
        default_factory=lambda: ["pdf", "docx", "txt", "md"], min_length=1)
    pdf_ocr: Literal[False] = False


class Source(Schema):
    prepared_file: Text
    extraction: Extraction = Extraction()


class Voice(Schema):
    backend: Literal["qwen3"] = "qwen3"
    model_variant: Literal["1.7B-CustomVoice", "0.6B-CustomVoice"]
    speaker_id: Text
    language: Lang = "auto"
    style: str = "Read clearly in a neutral lecture style."
    speed: float = Field(1.0, ge=0.75, le=1.35)
    device: Literal["cuda", "cpu"] = "cuda"

    @field_validator("speaker_id")
    @classmethod
    def supported(cls, value):
        if value.lower() not in VOICES:
            raise ValueError("доступные голоса — " + ", ".join(VOICES))
        return value.lower()


class Pauses(Schema):
    after_module_question_header_ms: Delay = 400
    after_question_text_ms: Delay = 500
    between_paragraphs_ms: Delay = 250
    between_questions_ms: Delay = 900
    explicit_ms: Delay = 650


class Output(Schema):
    directory: Text
    format: Literal["wav", "mp3", "both"] = "wav"
    question_files: bool = True
    block_files: bool = True
    plain_parts: bool = False
    plain_join: bool = True
    overwrite: Literal["ask", "new", "stop", "replace"] = "ask"
    cache: bool = True


class Rule(Schema):
    source: Text
    spoken: Text
    language: Lang = "auto"
    case_sensitive: bool = False


class Legacy(Schema):
    enabled: bool = False
    module_label: Text = "Блок"
    question_label: Text = "Вопрос"
    map_module_label_to_spoken_label: Text = "Блок"
    separator: Text = "<!-- next audio -->"


class SpokenHeader(Schema):
    module: bool = True
    block: bool = True
    question: bool = True


class Config(Schema):
    spoken_header: SpokenHeader = Field(default_factory=SpokenHeader)
    scenario: Literal["exam_material", "plain_text"]
    input: Source
    tts: Voice
    pauses: Pauses = Pauses()
    output: Output
    pronunciation_replacements: list[Rule] = Field(default_factory=list)
    legacy_format: Legacy = Legacy()


def validate(data):
    try:
        c = Config.model_validate(data)
    except ValidationError as exc:
        lines = []
        for err in exc.errors():
            key = ".".join(map(str, err["loc"])) or "YAML"
            lines.append(f"{key} — {err['msg']}")
        raise ValueError("\n".join(lines)) from exc
    o = c.output
    if c.scenario == "exam_material" and not (o.question_files or o.block_files):
        raise ValueError("output.question_files / output.block_files — включите хотя бы один вариант.")
    if c.scenario == "plain_text" and not (o.plain_parts or o.plain_join):
        raise ValueError("output.plain_parts / output.plain_join — включите хотя бы один вариант.")
    return c


def load(path):
    try:
        return validate(yaml.safe_load(Path(path).read_text(encoding="utf-8-sig")))
    except Exception as exc:
        raise ValueError(f"{path} — {exc}") from exc


def dump(config):
    return yaml.safe_dump(config.model_dump(), allow_unicode=True, sort_keys=False, width=120)
