"""Последовательная сборка MP4 из локальных фото, клипов и музыки."""

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .ffmpeg import CPU, FPS, HARDWARE, FFmpeg, FFmpegError, encoder_args

PHOTO_FORMATS = {".jpg": "jpeg_pipe", ".jpeg": "jpeg_pipe", ".png": "png_pipe"}
VIDEO_FORMATS = {".mov": "mov", ".mp4": "mov"}
MUSIC_FORMATS = {
    ".wav": "wav", ".mp3": "mp3", ".m4a": "mov", ".flac": "flac", ".ogg": "ogg",
}
COLOR = [
    "-color_primaries", "bt709", "-color_trc", "bt709",
    "-colorspace", "bt709", "-color_range", "tv",
]


@dataclass(frozen=True)
class Media:
    path: Path
    demuxer: str
    stream: int
    frames: int
    photo: bool = False

    def input_args(self) -> list:
        return ["-protocol_whitelist", "file", "-f", self.demuxer, "-i", self.path]


@dataclass(frozen=True)
class RenderResult:
    frames: int
    scenes: int
    encoder: str
    music: bool


def local_input(path: Path, formats: dict[str, str]) -> tuple[Path, str]:
    demuxer = formats.get(path.suffix.lower())
    if not demuxer:
        raise FFmpegError(f"Формат {path.suffix or 'без расширения'} не поддерживается.")
    if not path.is_file():
        raise FFmpegError("Файл не найден.")
    return path.resolve(), demuxer


def read_media(ff: FFmpeg, path: Path) -> Media:
    path, demuxer = local_input(path, PHOTO_FORMATS | VIDEO_FORMATS)
    info = ff.probe(path, demuxer)
    stream = next((
        stream for stream in info["streams"]
        if stream["codec_type"] == "video" and not stream.get("disposition", {}).get("attached_pic")
    ), None)
    if not stream or not stream.get("width") or not stream.get("height"):
        raise FFmpegError("Видеокадры не найдены.")
    if demuxer != "mov":
        return Media(path, demuxer, stream["index"], 105, photo=True)
    if stream.get("codec_name") != "h264":
        raise FFmpegError("На этапе A видео должно быть в H.264.")
    hdr = stream.get("color_transfer") in {"smpte2084", "arib-std-b67"}
    if hdr or any("DOVI" in item["side_data_type"] for item in stream.get("side_data_list", [])):
        raise FFmpegError("На этапе A поддерживается только SDR-видео.")
    try:
        duration = Fraction(stream.get("duration") or info["format"]["duration"])
    except (ValueError, KeyError) as exc:
        raise FFmpegError("Не удалось определить длительность видео.") from exc
    if duration <= 0:
        raise FFmpegError("Длительность видео должна быть больше нуля.")
    return Media(path, demuxer, stream["index"], max(1, min(4 * FPS, round(duration * FPS))))


def read_music(ff: FFmpeg, path: Path) -> Media:
    path, demuxer = local_input(path, MUSIC_FORMATS)
    for stream in ff.probe(path, demuxer)["streams"]:
        if stream["codec_type"] == "audio":
            return Media(path, demuxer, stream["index"], 0)
    raise FFmpegError("Аудиодорожка не найдена.")


def render_scene(
    ff: FFmpeg, media: Media, output: Path, frames: int, size: tuple[int, int],
    encoder: str, threads: int,
) -> None:
    width, height = size
    padding = "stop=-1" if media.photo else "stop_duration=0.1"
    filters = (
        f"fps={FPS}:start_time=0:eof_action=pass,"
        f"scale={width}:{height}:force_original_aspect_ratio=decrease:"
        "force_divisible_by=2:reset_sar=1:out_color_matrix=bt709:out_range=tv,"
        "format=yuv420p,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x20232b,"
        f"tpad=stop_mode=clone:{padding}"
    )
    ff.encode(
        "-y", "-filter_threads", str(threads), "-threads", str(threads),
        *media.input_args(), "-map", f"0:{media.stream}", "-an", "-vf", filters,
        "-frames:v", str(frames), *encoder_args(encoder, size, threads),
        *COLOR, "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
        "-movie_timescale", "90000", output,
    )
    video = ff.probe(output)["streams"][0]
    if int(video.get("nb_frames", "0")) != frames:
        raise FFmpegError("Число кадров сцены отличается от плана.")


def mux(ff: FFmpeg, files: Path, output: Path, frames: int, music: Media | None) -> None:
    duration = frames / FPS
    fade = min(0.75, duration / 2)
    if music:
        audio_input = ["-stream_loop", "-1", *music.input_args()]
        audio_map = f"1:{music.stream}"
        audio_filter = (
            f"asetpts=PTS-STARTPTS,afade=t=in:d={fade:.9f},"
            f"afade=t=out:st={duration - fade:.9f}:d={fade:.9f}"
        )
    else:
        audio_input = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        audio_map = "1:a:0"
        audio_filter = "anull"
    ff.encode(
        "-y", "-f", "concat", "-safe", "1", "-protocol_whitelist", "file", "-i", files,
        *audio_input, "-map", "0:v:0", "-map", audio_map,
        "-t", f"{duration:.9f}", "-c:v", "copy", "-c:a", "aac", "-profile:a", "aac_low",
        "-ac", "2", "-ar", "48000", "-b:a", "192k", "-af", audio_filter,
        "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1", *COLOR, "-movflags", "+faststart+write_colr", output,
    )


def verify(ff: FFmpeg, output: Path, size: tuple[int, int], frames: int) -> None:
    data = ff.probe(output)
    streams = data.get("streams", [])
    if len(streams) != 2:
        raise FFmpegError("Ожидались одна видеодорожка и одна аудиодорожка.")
    video, audio = streams
    video_ok = (
        video["codec_name"] == "h264"
        and (video["width"], video["height"]) == size
        and video["pix_fmt"] == "yuv420p"
        and all(video.get(field) == "bt709" for field in ("color_space", "color_transfer", "color_primaries"))
        and video.get("sample_aspect_ratio") == "1:1"
        and Fraction(video["avg_frame_rate"]) == FPS
        and video.get("nb_frames") == str(frames)
    )
    audio_ok = (
        audio["codec_name"] == "aac" and audio.get("profile") == "LC"
        and audio["sample_rate"] == "48000" and audio["channels"] == 2
        and abs(float(audio["duration"]) - frames / FPS) <= 0.05
    )
    if not (video_ok and audio_ok and abs(float(data["format"]["duration"]) - frames / FPS) <= 0.05):
        raise FFmpegError("Проверка формата или длительности экспортированного MP4 не прошла.")


def assemble(
    ff: FFmpeg, media: list[Media], music: Media | None, output: Path,
    size: tuple[int, int], target: int, encoder: str, threads: int,
    warn: Callable[[str], None],
) -> RenderResult:
    with TemporaryDirectory(prefix=".kidscut-", dir=output.parent) as tmp:
        work = Path(tmp)
        segments = []
        remaining = target
        for item in media:
            frames = min(item.frames, remaining)
            segment = work / f"scene_{len(segments):03d}.mp4"
            try:
                render_scene(ff, item, segment, frames, size, encoder, threads)
            except FFmpegError as exc:
                if encoder != CPU:
                    raise
                warn(f"Пропущен файл «{item.path.name}»: {exc}")
                continue
            segments.append(segment.name)
            remaining -= frames
            if remaining == 0:
                break
        if not segments:
            raise FFmpegError("Ни один исходник не удалось смонтировать.")

        manifest = work / "scenes.ffconcat"
        manifest.write_text(
            "ffconcat version 1.0\n" + "".join(f"file {segment}\n" for segment in segments),
            encoding="ascii",
        )
        result = work / "result.mp4"
        frames = target - remaining
        try:
            mux(ff, manifest, result, frames, music)
        except FFmpegError as exc:
            if not music:
                raise
            warn(f"Музыку не удалось добавить: {exc}. Экспорт с тишиной.")
            music = None
            mux(ff, manifest, result, frames, music)
        verify(ff, result, size, frames)
        result.replace(output)

    if remaining:
        warn(f"Материала хватило на {frames / FPS:.2f} с из {target / FPS:.0f} с.")
    return RenderResult(frames, len(segments), encoder, music is not None)


def render(
    ff: FFmpeg, inputs: list[Path], music_path: Path | None, output: Path,
    size: tuple[int, int], seconds: int, mode: str, threads: int,
    warn: Callable[[str], None],
) -> RenderResult:
    if output.suffix.lower() != ".mp4":
        raise FFmpegError("Укажите выходной файл с расширением .mp4.")
    output = output.absolute()
    sources = [*inputs, music_path] if music_path else inputs
    if any(source.resolve() == output.resolve() for source in sources):
        raise FFmpegError("Выходной путь совпадает с исходным файлом.")
    ff.check_encoder(CPU, size, threads)
    media = []
    for path in inputs:
        try:
            media.append(read_media(ff, path))
        except FFmpegError as exc:
            warn(f"Пропущен файл «{path.name}»: {exc}")
    if not media:
        raise FFmpegError("Подходящие фото и видео не найдены.")
    music = None
    if music_path:
        try:
            music = read_music(ff, music_path)
        except FFmpegError as exc:
            warn(f"Музыку не удалось открыть: {exc}")
    if music is None:
        warn("Экспорт с тишиной.")

    output.parent.mkdir(parents=True, exist_ok=True)
    if mode == "auto":
        hardware = HARDWARE.get(sys.platform)
        if hardware:
            try:
                ff.check_encoder(hardware, size, threads)
                return assemble(ff, media, music, output, size, seconds * FPS, hardware, threads, warn)
            except FFmpegError as exc:
                warn(f"{hardware} недоступен или рендер завершился ошибкой: {exc}. Повтор на CPU.")
    return assemble(ff, media, music, output, size, seconds * FPS, CPU, threads, warn)
