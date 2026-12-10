# KidsCut

Локальный монтаж вертикальных роликов из фото и коротких видео. Для монтажа используйте командную строку. Этап A принят на macOS Intel. Проверки Windows и Linux запланированы при появлении полноценного MVP. Актуальные требования и статус приёмки описаны в [SPEC.md](SPEC.md) и [PROGRESS.md](PROGRESS.md).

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

## Ручная проверка Live Photo на iPhone

Понадобятся iPhone и Mac в одной доверенной Wi‑Fi сети. Сделайте Live Photo неодушевлённого предмета. Запишите модель iPhone и версию iOS. Следующая проверка показывает, какие файлы Safari получил от системного выбора, и выполняет чтение в браузере.

На Mac создайте временный каталог, вставьте команды и подставьте локальный IP Mac из «Системные настройки → Wi‑Fi → Подробнее → TCP/IP».

```sh
check_dir="$(mktemp -d)"
cat > "$check_dir/index.html" <<'HTML'
<!doctype html>
<html lang="ru">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Проверка Live Photo</title>
<label>Выберите фото или видео
  <input id="files" type="file" accept="image/*,video/*" multiple>
</label>
<pre id="result"></pre>
<script>
const files = document.querySelector('#files');
const result = document.querySelector('#result');
files.addEventListener('change', async () => {
  const lines = await Promise.all([...files.files].map(async file => {
    const bytes = new Uint8Array(await file.slice(0, 16).arrayBuffer());
    const header = [...bytes].map(byte => byte.toString(16).padStart(2, '0')).join(' ');
    return [file.name, file.type, file.size + ' B', header].join('\n');
  }));
  result.textContent = lines.join('\n\n');
});
</script>
</html>
HTML
mac_ip="192.168.1.23" # Замените на IP вашего Mac.
python3 -m http.server 8765 --bind "$mac_ip" --directory "$check_dir"
```

1. В Safari откройте `http://IP_MAC:8765/` и выберите Live Photo через медиатеку. Сохраните число файлов, расширения и MIME, размер и заголовок из страницы.
2. В «Фото» откройте Live Photo и выберите «Сохранить как видео», если команда доступна. Выберите полученный клип на той же странице и запишите поля.
3. Если доступен экспорт оригиналов в «Файлы» с отдельными JPEG/HEIC и MOV, выберите их через «Выбрать файлы» и запишите поля. Если экспорт пары недоступен, запишите использованный способ и какой компонент получен.
4. При наличии файлов, переданных на Mac, проверьте каждый через `ffprobe -v error -show_format -show_streams -of json 'путь-к-файлу'`. Запишите типы потоков, кодеки и наличие идентификаторов Live Photo, если инструмент их показывает. Смонтируйте фото и клип по инструкции ниже. Остановите временный сервер клавишами Ctrl+C.

Если доступны оригиналы, для пары запустите следующие команды с фактическими путями. Переименуйте локальную копию MOV перед запуском, чтобы проверить связь по метаданным.

```sh
exiftool -G1 -s -ContentIdentifier inputs/PHOTO.HEIC inputs/CLIP.MOV
python3 -m kidscut render --quality preview -o outputs/live-pair.mp4 inputs/PHOTO.HEIC inputs/CLIP.MOV
python3 -m kidscut render --quality preview -o outputs/live-still.mp4 inputs/PHOTO.HEIC
```

При одинаковом уникальном Apple ContentIdentifier ожидается одна движущаяся сцена, а при запуске с одним HEIC — одна неподвижная. При отсутствующих или неоднозначных идентификаторах компоненты монтируются отдельно. Запишите модель, экспорт и число полученных сцен. Для HEVC HDR снимите короткое видео с яркими и тёмными деталями. Смонтируйте его отдельно. Проверьте ориентацию при съёмке вертикально и горизонтально и сохранение деталей на светлых участках. В выводе ffprobe ожидаются `h264`, `yuv420p` и `bt709` для матрицы, передаточной функции и первичных цветов.

```sh
python3 -m kidscut render --quality preview -o outputs/iphone-sdr.mp4 inputs/IPHONE-HDR.MOV
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,pix_fmt,color_space,color_transfer,color_primaries -of json outputs/iphone-sdr.mp4
```
