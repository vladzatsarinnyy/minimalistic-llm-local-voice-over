# Настройки и устройство программы

Рабочий пример — [config.yaml](../config.yaml). В интерфейсе откройте **Настройки → Править YAML**. Сохраните изменения в UTF-8 и нажмите **Перечитать**. Для личных настроек сохраните `user.local.yaml` рядом с исходным конфигом и выберите его через **Открыть YAML**. При следующем запуске по умолчанию снова читается `config.yaml`.

## Параметры

| Путь в YAML | Допустимые значения и смысл |
| --- | --- |
| `scenario` | `exam_material` для вопросов или `plain_text` для текста |
| `input.prepared_file` | Путь к TXT или MD относительно YAML либо абсолютный путь |
| `input.extraction.formats` | Список разрешённых расширений для извлечения из `pdf, docx, txt, md` |
| `input.extraction.pdf_ocr` | Только `false` |
| `tts.backend` | `qwen3` |
| `tts.model_variant` | `1.7B-CustomVoice` или `0.6B-CustomVoice` |
| `tts.speaker_id` | `ryan`, `aiden`, `serena`, `vivian`, `uncle_fu`, `ono_anna`, `sohee`, `eric`, `dylan` |
| `tts.language` | `auto`, `ru`, `en`. Номер модуля и вопроса читается по-русски |
| `tts.style` | Текстовая инструкция для 1.7B |
| `tts.speed` | Число от 0.75 до 1.35, в YAML используйте точку |
| `tts.device` | `cuda` или `cpu` |
| `output.directory` | Каталог результатов относительно YAML либо абсолютный путь |
| `output.format` | `wav`, `mp3`, `both` |
| `output.question_files` и `output.block_files` | Запись вопросов и сборок. Включите хотя бы одну для `exam_material` |
| `output.plain_parts` и `output.plain_join` | Части и общий файл. Включите хотя бы один вариант для `plain_text` |
| `output.overwrite` | `ask` — спросить, `new` — новая папка при конфликте, `stop` — остановить, `replace` — заменить без диалога |
| `output.cache` | `true` для повторного использования WAV. Кэш хранится рядом с каталогом результатов |

В Windows пути удобно записывать как `'C:\StudyAudio\private\lesson.md'` в одинарных кавычках. Неизвестные параметры вызывают ошибку валидации.

## Нумерация вопросов

У заголовков Markdown и у старого формата поддерживаются целые и составные номера. Например, `### Вопрос 2.3.1. Формулировка` даёт фразу «Вопрос два точка три точка один» и файл `question_2_3_1.wav`. Части номера сохраняются как записаны, поэтому `1.01` и `1.1` считаются разными номерами. Повтор одного номера внутри блока считается ошибкой.

## Паузы и замены

Значения пауз — целые числа от 0 до 30000 мс. Это фрагмент существующего YAML. Замените соответствующие разделы целиком.

~~~yaml
pauses:
  after_module_question_header_ms: 400
  after_question_text_ms: 500
  between_paragraphs_ms: 250
  between_questions_ms: 900
  explicit_ms: 650
pronunciation_replacements:
  - source: SQL
    spoken: эс кью эл
    language: ru
    case_sensitive: false
~~~

`<!-- pause -->` вставляет паузу между фразами. Пустая строка отделяет абзацы. Метки `<!-- lang:ru -->`, `<!-- lang:en -->` и `<!-- lang:auto -->` меняют язык до следующей метки или конца текущего поля. Для словаря в автоматическом режиме наличие кириллицы означает русский контекст. Первое подходящее правило имеет приоритет, замены не каскадируют. Для отключения правил укажите `pronunciation_replacements: []`.

Старый формат включается через `legacy_format.enabled`. Поля `module_label` и `question_label` определяют исходные названия, `map_module_label_to_spoken_label` — произносимое название первого уровня, `separator` — границу записей. Образец приведён в [примерах](EXAMPLES.md).

## Карта проекта

| Файл | Назначение |
| --- | --- |
| [app.py](../app.py) | Интерфейс Tkinter, фоновый поток, отмена и воспроизведение |
| [study/config.py](../study/config.py) | Схема YAML, голоса и ревизии моделей |
| [study/extract.py](../study/extract.py) | Извлечение и создание редактируемой копии |
| [study/parse.py](../study/parse.py) | Разбор структуры, проверка номеров, старый формат |
| [study/speech.py](../study/speech.py) | Подготовка фраз, языковые метки, паузы и замены |
| [study/engine.py](../study/engine.py) | Интерфейс синтеза, локальная загрузка и управление памятью |
| [study/render.py](../study/render.py) | Кэш, изменение темпа, сборка WAV и экспорт MP3 |
| [download.py](../download.py) | Отдельная загрузка модели с проверкой размеров и контрольных сумм по [manifest.json](../manifest.json) |

## Тестирование

После установки выполните из корня проекта в PowerShell.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

[Тесты](../tests/test_app.py) используют короткий сигнал вместо нейросети. Они проверяют обработку документов, структуру, замену слов, аудиосборку, кэш и ошибки. Для проверки реальной модели выполните `check.bat` и озвучьте [тестовый набор](../prepared/check.md).
