# KidsCut

Локальный монтаж квадратных и вертикальных роликов из фото и коротких видео. Для монтажа используйте командную строку. Этап A принят на macOS Intel. Проверки Windows и Linux запланированы при появлении полноценного MVP. Актуальные требования и статус приёмки описаны в [SPEC.md](SPEC.md) и [PROGRESS.md](PROGRESS.md).

## Планируемый сценарий

Пользователь предоставляет видео и краткое описание занятия; необязательно задаёт название, стиль, композицию, музыкальное настроение и длительность. Описание является главным источником темы, а обязательное определение образовательной темы по кадрам исключено. Ближайшая цель — первый автоматически оформленный ролик из видео и описания с локальной библиотекой разрешённых ассетов и нейтральным fallback.

Это новое продуктовое решение, а не уже реализованный сценарий: обработчик описания и сквозная связка с локальной библиотекой ещё не созданы. Текущий CLI, монтаж и существующие исследования сохранены. План и критерии следующего этапа находятся в [SPEC.md](SPEC.md) и [ML_ROADMAP.md](ML_ROADMAP.md). Расширенный датасет не обрабатывается без отдельного задания.

## Требования

Python 3.11 или новее, FFmpeg и ffprobe из одной сборки с `libx264`, AAC и поддержкой `scale=reset_sar=1`. Проверенная версия FFmpeg — 8.1. Установите Pillow и pillow-heif из `requirements.txt`. Монтаж работает локально. Для чтения идентификатора Live Photo из фотографии нужен необязательный ExifTool в PATH. [ExifTool](https://exiftool.org/) Команды ниже запускаются из корня проекта.

### macOS Intel (Ventura)

1. Проверьте `python3 --version`, `ffmpeg -version` и `ffprobe -version`. На Mac разработки уже доступны Python 3.12.7 и FFmpeg/ffprobe 8.1.
2. Если Python отсутствует, установите совместимый macOS Universal2 с сайта Python. Если FFmpeg отсутствует, возьмите Intel-сборку FFmpeg и ffprobe из раздела macOS на странице загрузок FFmpeg. Разместите оба файла, например, в `$HOME/bin` и проверьте, что выбранная сборка запускается на Ventura. [Python для macOS](https://www.python.org/downloads/macos/) · [Загрузки FFmpeg](https://ffmpeg.org/download.html#build-mac)
3. Если поместили бинарники в `$HOME/bin`, укажите их для текущей сессии.

   ```sh
   chmod u+x "$HOME/bin/ffmpeg" "$HOME/bin/ffprobe"
   export FFMPEG_PATH="$HOME/bin/ffmpeg"
   export FFPROBE_PATH="$HOME/bin/ffprobe"
   ```

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python3 -m kidscut doctor --quality preview
python3 -m unittest discover -v
python3 -m tests.fixtures inputs/demo
python3 -m kidscut render --quality preview --music 'inputs/demo/фон.wav' \
  -o 'outputs/проба.mp4' 'inputs/demo/01 фото.jpg' \
  "inputs/demo/02 square's photo.png" 'inputs/demo/03 клип.mov'
open 'outputs/проба.mp4'
```

### Windows 10 x64

1. Установите Python 3.11+ x64 для текущего пользователя с сайта Python. В новом PowerShell проверьте `py -3 --version` или `python --version`. Достаточно одного доступного способа запуска. [Python для Windows](https://www.python.org/downloads/windows/)
2. Скачайте ZIP со сборкой FFmpeg для Windows x64, например release essentials с Gyan. Распакуйте в свою папку, например `$env:LOCALAPPDATA\ffmpeg`, чтобы `ffmpeg.exe` и `ffprobe.exe` оказались в `bin` внутри неё. Обновите пути в командах ниже, если распаковщик создал дополнительную вложенную папку. [Загрузки FFmpeg](https://ffmpeg.org/download.html#build-windows) · [Сборки Windows](https://www.gyan.dev/ffmpeg/builds/#release-builds)

```powershell
$env:FFMPEG_PATH = Join-Path $env:LOCALAPPDATA 'ffmpeg\bin\ffmpeg.exe'
$env:FFPROBE_PATH = Join-Path $env:LOCALAPPDATA 'ffmpeg\bin\ffprobe.exe'

.\scripts\setup.ps1
.\scripts\doctor.ps1 --quality full
py -3 -m pip install -r requirements.txt
py -3 -m unittest discover -v
py -3 -m tests.fixtures .\inputs\demo

$inputs = @(
    '.\inputs\demo\01 фото.jpg'
    ".\inputs\demo\02 square's photo.png"
    '.\inputs\demo\03 клип.mov'
)
.\scripts\start.ps1 render --quality preview --music '.\inputs\demo\фон.wav' -o '.\outputs\проба.mp4' @inputs
.\scripts\start.ps1 render --quality full --encoder cpu --music '.\inputs\demo\фон.wav' -o '.\outputs\полное.mp4' @inputs
.\scripts\start.ps1 render --quality preview --encoder auto -o '.\outputs\авто.mp4' @inputs
Invoke-Item '.\outputs\проба.mp4'
Invoke-Item '.\outputs\полное.mp4'
```

Если политика PowerShell запрещает запуск `.ps1`, замените `.\scripts\start.ps1` на `py -3 -m kidscut`, `.\scripts\doctor.ps1` на `py -3 -m kidscut doctor`, а `.\scripts\setup.ps1` на `py -3 -m kidscut doctor --quality preview`. Если доступна команда `python` вместо `py`, замените во всех командах `py -3` на `python`.

Для приёмки MVP на Windows сохраните вывод `doctor` и тестов. В обоих роликах с `--music` проверьте порядок трёх сцен, отсутствие растяжения и наличие фонового тона. Видео длится 9,13 с, потому что fixtures короткие. В ролике `авто.mp4` ожидается тишина. Запишите, выбрался ли `h264_amf` или CPU. Если Windows-плеер не открыл MP4, запишите название плеера и ошибку. Успешный вывод тестов и результаты воспроизведения нужны для записи в PROGRESS.md.

### Linux

Установите Python 3.11+ и FFmpeg с libx264 из пакетов дистрибутива или из подходящей сборки по ссылкам проекта FFmpeg. Укажите `FFMPEG_PATH` и `FFPROBE_PATH`, если бинарники находятся вне PATH. Используйте команды macOS до `open`, затем откройте результат штатным плеером. [Загрузки FFmpeg](https://ffmpeg.org/download.html#build-linux)

## Параметры монтажа

- Входы указываются в порядке монтажа. Поддерживаются JPEG/PNG, HEIC/HEIF и H.264/HEVC в MOV/MP4. При импорте применяются ориентация фото и матрица поворота видео. Нормализация выполняется локально перед сборкой. Фото показывается до 3,5 с, из клипа берутся первые до 4 с. Кадр вписывается целиком на тёмный фон. При нехватке материалов CLI сообщает фактическую длительность.
- HDR-видео PQ и HLG с метками BT.2020 преобразуется в SDR BT.709 через фильтр FFmpeg `scale=intent=perceptual`. `doctor` пробует оба преобразования. Dolby Vision Profile 8 обрабатывается через совместимый базовый слой PQ/HLG. Динамические метаданные Dolby Vision при этом не применяются. Для неподдерживаемых профилей CLI сообщает причину пропуска. HEIF с основным HDR-изображением PQ/HLG требует предварительного экспорта SDR-копии. Для HEIF с SDR-основой используется сама SDR-основа.
- `--quality preview` даёт 540×960. `--quality full` по умолчанию даёт 1080×1920. Оба режима экспортируют H.264, 30 fps, SDR BT.709 и AAC-LC stereo 48 kHz в MP4.
- `--seconds 30|45|60` задаёт целевую длительность, по умолчанию 45 с. `--threads` управляет числом потоков FFmpeg для видео и фильтров, по умолчанию 6.
- `--music путь` принимает локальный WAV, MP3, M4A, FLAC или OGG. Короткий трек зацикливается. Используйте музыку с разрешением на синхронизацию и предполагаемую публикацию. Без доступного трека экспортируется тишина с предупреждением. Выход содержит одну аудиодорожку, собранную отдельно от исходного видео.
- `--encoder cpu` по умолчанию использует libx264. `--encoder auto` пробует VideoToolbox или AMF на соответствующей платформе и повторяет на CPU при сбое. `doctor --quality full` проверяет кодировщики на полном разрешении.
- Передайте `-o outputs/имя.mp4` для записи результата. Каталог создаётся автоматически. При повторном запуске успешный результат заменяет файл с таким именем. При ошибке имеющийся файл сохраняется. `python3 -m kidscut render --help` показывает параметры.

## Перенос кода через Git

Для переноса на Windows понадобится Git для Windows. [Установка Git](https://git-scm.com/install/windows)

Копируйте только Git-историю. Храните личные файлы в `inputs/`, `music/`, `outputs/` или `storage/`. Перед коммитом проверьте `git status --short` и `git diff --cached --name-only`. Для переноса без сервера создайте на Mac файл `git bundle create kidscut.bundle --all`, перенесите его на Windows и выполните `git clone kidscut.bundle KidsCut`. Bundle создаётся из локальных коммитов и ссылок Git. Храните файл вне рабочей копии или удалите после переноса. При наличии собственного закрытого Git-репозитория можно использовать обычные `git push` и `git clone`.

## Монтаж видеокомпонентов Live Photos

Поместите экспортированные MOV в локальную папку внутри `inputs/`. Команды создают ролики с тишиной. Для экспорта укажите фактический путь к вашему каталогу. Храните исходники и полученные ролики локально.

```sh
clips_dir=inputs/real_lesson_01
python3 -m kidscut render --order capture --quality preview -o outputs/real_lesson_01_preview.mp4 "$clips_dir"/*.MOV
python3 -m kidscut render --order capture --quality full -o outputs/real_lesson_01_full.mp4 "$clips_dir"/*.MOV
```

`--order capture` сортирует по времени съёмки QuickTime с указанным часовым поясом. Если метка отсутствует или неоднозначна хотя бы у одного входа, применяется порядок имён файлов и выводится предупреждение. При одинаковом времени порядок определяется именем. По умолчанию действует `--order input` и порядок переданных аргументов.

Поддержка фото сохранена. Доработки HDR-фото, HEIF-ориентации и связывания компонентов Live Photo отложены. Для этого сценария достаточно MOV.


## Исследование ML/CV

Исследовательская часть работает отдельно от монтажёра. Требования описаны в [ML_SPEC.md](ML_SPEC.md), правила данных — в [DATASET.md](DATASET.md), методика — в [EXPERIMENTS.md](EXPERIMENTS.md), программа обучения — в [ML_STUDY.md](ML_STUDY.md).

Для локальной инвентаризации и трёх кадров на клип достаточно Python 3.11+ и FFmpeg/ffprobe.

```sh
python3 -m venv .venv-ml-isolated
.venv-ml-isolated/bin/python -m experiments.eda inputs/real_lesson_01 storage/ml/real_lesson_01 --count 3
```

Укажите фактический каталог входных MOV. Manifest с именами, временем съёмки и хешами, а также кадры являются конфиденциальными. Храните их в `storage/`. При выборе пяти кадров используйте `--count 5`.

Для признаков B2.1 установите опциональные зависимости в отдельное окружение и выполните повторную выборку кадров.

```sh
.venv-ml-isolated/bin/python -m pip install -r requirements-ml.txt
.venv-ml-isolated/bin/python -m experiments.eda inputs/real_lesson_01 storage/ml/real_lesson_01 --count 3
.venv-ml-isolated/bin/python -m experiments.features storage/ml/real_lesson_01/manifest.json storage/ml/real_lesson_01/features
```

Признаки рассчитываются на изображениях 256×256. Гистограмма HSV нормирована до единицы, яркость, контраст и межкадровое изменение отнесены к диапазону 0–1. Последнее измеряет изменение между выбранными кадрами и зависит от движения объектов и камеры. Кеш зависит от содержимого кадров, времени выборки, версий библиотек и параметров. Результаты конфиденциальны.

## Статические тематические пресеты

Для квадратного sidebar доступны созданные для KidsCut нейтральный, зимний и осенний примеры. Например:

```sh
python3 -m kidscut render --quality preview --template kidscut/presets/sidebar_winter.json \
  --title 'Занятие' -o outputs/winter.mp4 inputs/demo/*.MOV
```

Другие конфигурации: `sidebar_neutral.json` и `sidebar_autumn.json` в той же папке. Для собственного оформления скопируйте JSON и разместите PNG рядом с ним или в его подпапках. `assets` — массив объектов с `kind` (`background`, `frame` или `sticker`), относительным `path`, `rect: [x,y,w,h]` в долях холста, `rotation` в градусах против часовой стрелки, `opacity` от 0 до 1 и `z`: большие значения располагаются выше. Размеры задают ограничивающий прямоугольник; PNG вписывается с сохранением пропорций. Защитные зоны видео и заголовка всегда исключаются из ассетов. Указывайте только локальные изображения, права на которые допускают публикацию. Поддерживаются статические PNG до 32 МиБ и 16 Мп, максимум 32 элемента. Ошибочные или отсутствующие изображения пропускаются с предупреждением. План рядом с MP4 содержит данные реально использованных ассетов и их SHA-256; план конфиденциален. Статические пресеты поддерживаются без изменений.

## Библиотека композиций и тем

Выберите композицию независимо от темы: `sidebar_vertical`, `sidebar_top`, `sidebar_center`, `festive_frame`, `sidebar_minimal` или `sidebar_collage`. Темы: `neutral`, `winter`, `autumn`, `halloween`, `drawing`, `english`, `animals`, `mother_day`.

```sh
python3 -m kidscut render --layout sidebar_top --theme winter \
  --title 'Развивающее занятие' --subtitle '2–3 года' --quality preview \
  -o outputs/lesson.mp4 inputs/demo/*.MOV
python3 -m kidscut render --layout auto --theme animals --seed 42 \
  --topic 'животные' --title 'Занятие' --quality preview \
  -o outputs/auto.mp4 inputs/demo/*.MOV
python3 -m scripts.design_previews --output-dir outputs/design_previews
```

Скрипт создаёт контактные листы композиций и тем на одном синтетическом кадре; `--image путь` позволяет использовать локальное изображение. Результаты с персональными материалами храните локально. Автовыбор — прозрачные правила; с заданным seed случайный выбор из близких вариантов воспроизводим. Без seed выбор детерминирован. В плане сохраняются геометрия, идентификаторы, обоснование, текст, шрифт и использованные PNG. Исходные старые конфигурации `--template` и вызовы `--layout sidebar` продолжают работать; старый `--template` не совмещается с библиотекой тем. `sidebar_minimal` не требует иллюстраций.

Геометрия хранится в `kidscut/presets/layouts`, цвета и содержимое — в `kidscut/presets/themes`, собственные простые PNG генерируются скриптом `scripts/generate_theme_art.py`. Слоты иллюстраций не пересекаются с видео или заголовком; если изображения недоступны, оформление продолжается с предупреждением. Текстовая зона получает однотонный фон с проверкой контраста. Шрифты ищутся по списку темы: Noto Sans Bold, DejaVu Sans Bold, затем системные Arial Bold. Их наличие зависит от системы. [Noto Sans](https://github.com/google/fonts/blob/main/ofl/notosans/METADATA.pb) распространяется по SIL OFL; [DejaVu](https://dejavu-fonts.github.io/License.html) — по свободной лицензии Bitstream Vera/DejaVu с условиями сохранения уведомлений при распространении. Сами шрифты в проект не включены; для других установленных шрифтов проверяйте их лицензии. При отсутствии подходящей кириллической гарнитуры установите лицензированный шрифт и укажите его имя в теме.


## Анимации и эффекты

Для тематических композиций доступны потоковые анимации `--effects off|subtle|normal`; по умолчанию `subtle`. Поддерживаются локальные GIF, анимированные WebP при доступном декодере и последовательности PNG. Для быстрого просмотра без исходников выполните `python3 -m scripts.animation_previews`. Настройка слоёв, seed, временных границ и защитных зон описана в [ANIMATIONS.md](ANIMATIONS.md). Доступ к видео для эффектов выключен до отдельного `--allow-video-effects`.

## Эксперимент CLIP

Изолированное исследование ранжирования ассетов и ограничения описаны в [EXPERIMENTS.md](EXPERIMENTS.md). Оно не подключено к монтажёру; стандартное окружение не требует CLIP.

## Исследовательский интерфейс ML-ранжирования

`kidscut.preference_ranking.rank_candidates` принимает `Candidate(asset_id, embedding, semantic, style, colorfulness)`, стратегию `clip`, `preference` или `hybrid`, необязательный уже загруженный доверенный estimator с `decision_function` и `clip_weight`. Embedding — 512 чисел, извлекаемых локально совместимым CLIP; при preference/hybrid estimator принимает 514 признаков: embedding, semantic, style. Возвращаются `(список RankedCandidate, предупреждение)`. Поле `reasons` перечисляет предварительные причины недопуска; вызывающая сторона обязана не выбирать такие результаты. При отсутствии или сбое estimator весь вызов возвращает CLIP fallback и предупреждение. Нет автоматического скачивания, загрузки моделей, сохранения решений или подключения к рендеру.

Результаты не подтверждают релевантность, безопасность, качество или права на публикацию. Sigmoid margin не калиброван как вероятность. Ранжирование в отчёте C1.2d использовало сырые scores без учёта приоритета фильтра допуска; интерфейс сортирует допущенные результаты выше отклонённых, поэтому его порядок может отличаться. Подробности и экспериментальные параметры — в [EXPERIMENTS.md](EXPERIMENTS.md).

Пример вызова, когда вызывающая сторона уже получила локальные признаки:

```python
from kidscut.preference_ranking import Candidate, rank_candidates

# embedding, semantic, style и colorfulness получены локально для этого файла.
candidates = [Candidate('asset-1', embedding, semantic, style, colorfulness)]
ranked, warning = rank_candidates(candidates, strategy='clip')
eligible = [item for item in ranked if not item.reasons]
```

Для `preference` или `hybrid` передайте `estimator=...`; контракт модели и ограничения результата описаны выше. Списки пустых кандидатов допустимы. Не используйте идентификаторы детей или приватные данные в идентификаторах ассетов и логах.

## Локальная библиотека ассетов

Инструкции импорта, документирования происхождения и лицензий, поиска отдельных объектов и проверки разбиения листов находятся в [ASSETS.md](ASSETS.md). Локальный каталог не подключён к рендерингу; изображения с непроверенными правами остаются кандидатами и исключены из обычного поиска.

Для наборов иллюстраций C1.3.1 поддерживает разделение листа 3×3/4×4, manifest с подписями, пакетный импорт и контактный лист. Фактическое разрешение и прозрачность проверяются отдельно; права подтверждаются пользователем. Примеры команд и ограничения — в разделе C1.3.1 документа [ASSETS.md](ASSETS.md).

C1.3.2 добавляет предварительные размеры по назначению, проверку слота, гибридный поиск и пакетное создание кандидатов из нескольких листов. Визуальная приёмка и подтверждение прав — отдельные явные действия. Команды и ограничения описаны в [ASSETS.md](ASSETS.md#c132--наполнение-нескольких-наборов).
