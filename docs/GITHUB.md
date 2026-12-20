# Как опубликовать StudyAudio на GitHub

StudyAudio запускается локально на Windows. На GitHub будут храниться исходники, документация и архивы версий. GitHub Pages для запуска Tkinter и CUDA не подходит. Сервер, домен и облачный GPU не требуются.

## 1. Карточка репозитория

Предлагаемое имя — **study-audio**. В GitHub откройте **About → Edit** и вставьте краткое описание в поле Description.

> Локальная озвучка учебных материалов на Windows с Qwen3-TTS. Импорт PDF, DOCX и Markdown, русский и английский языки, экспорт вопросов и блоков в WAV и MP3.

Темы для поля Topics можно добавить по одной.

~~~text
python tkinter text-to-speech qwen3-tts offline-tts windows markdown education audio
~~~

README отображается на главной странице автоматически. Видимость выберите при создании репозитория. Если ещё проверяете материалы, начните с Private. Условия лицензирования собственного кода определяет автор. Лицензия весов автоматически на ваш код не распространяется.

## 2. Подготовка

1. Установите [Git for Windows](https://git-scm.com/download/win) и [GitHub CLI](https://cli.github.com/). Откройте новое окно PowerShell.
2. Распакуйте чистый архив проекта. В Проводнике откройте папку, где находятся `app.py`, `README.md` и `.gitignore`. В адресной строке наберите `powershell` и нажмите Enter.
3. Проверьте инструменты и войдите в свой аккаунт. В мастере выберите GitHub.com, HTTPS и вход через браузер.

~~~powershell
git --version
gh --version
gh auth login
gh auth status
gh auth setup-git
git config --get user.name
git config --get user.email
~~~

Если имя или почта не заданы, после `git init` настройте их в этом проекте командами `git config user.name "Ваше имя"` и `git config user.email "Ваш адрес"`. Для приватности можно взять адрес noreply в GitHub → Settings → Emails.

## 3. Первый коммит

Для нового проекта выполните команды в корне распакованного архива.

~~~powershell
git init -b main
git add .gitignore .gitattributes README.md Guide.html Ryan.wav docs prepared study tests
git add app.py check.py download.py config.yaml manifest.json requirements.txt
git add install.bat start.bat check.bat fallback.bat
git diff --cached --stat
git diff --cached -- config.yaml prepared
git status --short
~~~

Проверьте, что в списке только исходники, инструкции и демонстрационные материалы. В комплекте один демонстрационный WAV, пять входных примеров и снимок окна. `Guide.html` тоже содержит встроенную копию демо. Для его удаления из публикации потребуется исключить и HTML.

`.gitignore` исключает веса, окружение, кэш, папку `private` и новые файлы в `prepared`. Он не защищает изменения уже отслеживаемых примеров или `config.yaml`. Храните личные данные в `private/` и `user.local.yaml`. Если случайно добавили новый файл до первого коммита, выполните `git rm --cached -- "путь-к-файлу"` и ещё раз проверьте список. Файл останется на диске.

~~~powershell
git commit -m "Initial release of StudyAudio"
~~~

## 4. Отправка на GitHub

Выберите один из вариантов.

### Новый репозиторий через GitHub CLI

Эта команда создаст приватный репозиторий в текущем аккаунте и сразу отправит коммит. Для публичной публикации замените `--private` на `--public` до выполнения.

~~~powershell
gh repo create study-audio --private --source=. --remote=origin --push --description "Локальная озвучка учебных материалов на Windows с Qwen3-TTS. PDF, DOCX, Markdown, экспорт WAV и MP3."
gh repo edit --add-topic python --add-topic tkinter --add-topic qwen3-tts --add-topic text-to-speech --add-topic education
gh repo view --web
~~~

### Пустой репозиторий, созданный в браузере

На [github.com/new](https://github.com/new) создайте `study-audio`. Оставьте автоматическое добавление README, лицензии и .gitignore выключенным. Скопируйте HTTPS-адрес из Quick setup.

~~~powershell
$url = Read-Host "Вставьте HTTPS-адрес репозитория"
git remote add origin $url
git push -u origin main
~~~

Если история уже есть, сначала клонируйте репозиторий в отдельную папку, перенесите в неё нужные файлы и проверьте различия. Избегайте принудительной перезаписи истории.

## 5. Проверка и выпуск версии

Откройте репозиторий и проверьте README, снимок окна, ссылку на WAV и раздел docs. Выполните `git status` и `git remote -v`. Скачайте проект через Code → Download ZIP в чистую папку. Выполните [установку](INSTALL.md), затем проверьте короткую пробу и создание блока.

Для первого предварительного выпуска предлагается версия `v0.1.0`. Выполняйте следующие команды в исходной папке Git после отправки всех изменений. Архив составляется из текущего коммита и не включает локальные веса.

~~~powershell
git status
git rev-parse HEAD
git ls-remote origin refs/heads/main
~~~

Убедитесь, что рабочее дерево чистое и хеши локального и удалённого коммитов совпадают. Затем выполните команды по очереди.

~~~powershell
git archive --format=zip --prefix=StudyAudio/ -o ../StudyAudio-v0.1.0.zip HEAD
gh release create v0.1.0 ../StudyAudio-v0.1.0.zip --target main --prerelease --title "StudyAudio v0.1.0" --notes "Первая версия для Windows 11. Распакуйте архив, откройте Guide.html и запустите install.bat. Веса Qwen3-TTS скачиваются отдельно."
gh release view v0.1.0 --web
~~~

Для последующих обновлений добавляйте изменённые файлы явно, проверяйте `git diff --cached`, затем выполняйте `git commit` и `git push`. Для нового выпуска используйте новый номер версии во всех командах.

## Частые проблемы

- **gh не найден** — перезапустите PowerShell после установки GitHub CLI.
- **remote origin already exists** — проверьте `git remote -v`. Если адрес верный, переходите к отправке.
- **403** — проверьте активный аккаунт через `gh auth status` и права записи в выбранный репозиторий.
- **Отклонён большой файл** — проверьте, не попали ли веса в историю. Удаление файла только из рабочей папки не очищает старый коммит. Для ещё не опубликованного проекта проще начать с чистого архива в новой папке.
