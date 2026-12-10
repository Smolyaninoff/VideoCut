"""Последовательная сборка MP4 из локальных фото, клипов и музыки."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

from .ffmpeg import CPU, FPS, HARDWARE, HDR_FILTERS, FFmpeg, FFmpegError, encoder_args

from .photos import PHOTO_FORMATS, live_id, normalize_photo, photo_live_id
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
    live: UUID | None = None
    video_filters: str = ""
    unsupported: str = ""
    captured: datetime | None = None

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
    if path.suffix.lower() in PHOTO_FORMATS:
        path, _ = local_input(path, PHOTO_FORMATS)
        return Media(path, "png_pipe", 0, 105, photo=True, live=photo_live_id(path))
    path, demuxer = local_input(path, VIDEO_FORMATS)
    info = ff.probe(path, demuxer)
    stream = next((
        stream for stream in info.get("streams", [])
        if stream["codec_type"] == "video" and not stream.get("disposition", {}).get("attached_pic")
    ), None)
    if not stream or not stream.get("width") or not stream.get("height"):
        raise FFmpegError("Видеокадры не найдены.")
    tags = info.get("format", {}).get("tags", {})
    identifier = live_id(tags.get("com.apple.quicktime.content.identifier"))
    try:
        captured = datetime.fromisoformat(tags.get("com.apple.quicktime.creationdate", ""))
        if captured.utcoffset() is None:
            captured = None
    except ValueError:
        captured = None
    unsupported = ""
    if stream.get("codec_name") not in {"h264", "hevc"}:
        unsupported = "Поддерживается видео H.264 или HEVC."
    if stream["width"] * stream["height"] > 64_000_000:
        unsupported = "Видео превышает 64 Мп на кадр."
    transfer = stream.get("color_transfer")
    hdr = transfer in {"smpte2084", "arib-std-b67"}
    dovi = next((
        item for item in stream.get("side_data_list", []) if "DOVI" in item["side_data_type"]
    ), None)
    if dovi and (not hdr or dovi.get("dv_profile") != 8 or
                 dovi.get("dv_bl_signal_compatibility_id") != {"smpte2084": 1, "arib-std-b67": 4}[transfer]):
        unsupported = "Профиль Dolby Vision не содержит поддерживаемого базового слоя PQ/HLG."
    if hdr and (stream.get("color_primaries"), stream.get("color_space")) != ("bt2020", "bt2020nc"):
        unsupported = "Для HDR-видео требуются метки цветового пространства BT.2020."
    if hdr and not unsupported:
        unsupported = ff.hdr_error(transfer) or ""
    filters = HDR_FILTERS + "," if hdr and not unsupported else ""
    try:
        duration = Fraction(stream.get("duration") or info["format"]["duration"])
    except (ValueError, KeyError) as exc:
        raise FFmpegError("Не удалось определить длительность видео.") from exc
    if duration <= 0:
        raise FFmpegError("Длительность видео должна быть больше нуля.")
    return Media(
        path, demuxer, stream["index"], max(1, round(duration * FPS)),
        live=identifier, video_filters=filters, unsupported=unsupported, captured=captured,
    )


def live_scenes(media: list[Media]) -> list[tuple[Media, ...]]:
    by_id: dict[UUID, list[int]] = {}
    for index, item in enumerate(media):
        if item.live:
            by_id.setdefault(item.live, []).append(index)
    pairs = {}
    consumed = set()
    for indices in by_id.values():
        if len(indices) != 2:
            continue
        first, second = indices
        if media[first].photo != media[second].photo:
            pairs[first] = tuple(sorted((media[first], media[second]), key=lambda item: item.photo))
            consumed.add(second)
    return [pairs.get(index, (item,)) for index, item in enumerate(media) if index not in consumed]


def read_music(ff: FFmpeg, path: Path) -> Media:
    path, demuxer = local_input(path, MUSIC_FORMATS)
    for stream in ff.probe(path, demuxer)["streams"]:
        if stream["codec_type"] == "audio":
            return Media(path, demuxer, stream["index"], 0)
    raise FFmpegError("Аудиодорожка не найдена.")


def render_scene(
    ff: FFmpeg, media: Media, output: Path, frames: int, size: tuple[int, int],
    encoder: str, threads: int, *, sidebar=None, sidebar_image=None, source_start_frame=0,
) -> None:
    if media.unsupported:
        raise FFmpegError(media.unsupported)
    if media.photo:
        normalized = output.with_suffix(".png")
        primaries, transfer = normalize_photo(media.path, normalized, size)
        media = replace(media, path=normalized, video_filters=(
            f"setparams=color_primaries={primaries}:color_trc={transfer},"
        ))
    width, height = size
    padding = "stop=-1" if media.photo else "stop_duration=0.1"
    trim = f"trim=start_frame={source_start_frame},setpts=PTS-STARTPTS," if source_start_frame else ""
    if sidebar is None:
        filters = (
            f"fps={FPS}:start_time=0:eof_action=pass,{trim}{media.video_filters}"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease:"
            "force_divisible_by=2:reset_sar=1:out_primaries=bt709:out_transfer=bt709:"
            "out_color_matrix=bt709:out_range=tv,"
            "format=yuv420p,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x20232b,"
            f"tpad=stop_mode=clone:{padding}"
        )
        inputs = [*media.input_args()]
        mapping = ["-map", f"0:{media.stream}", "-vf", filters]
    else:
        from .sidebar import geometry
        left, top, window_width, window_height = geometry(sidebar, size)
        color = "0x" + sidebar.config["background"][1:]
        filters = (
            f"[0:{media.stream}]fps={FPS}:start_time=0:eof_action=pass,{trim}{media.video_filters}"
            f"scale={window_width}:{window_height}:force_original_aspect_ratio=decrease:"
            "force_divisible_by=2:reset_sar=1:out_primaries=bt709:out_transfer=bt709:"
            "out_color_matrix=bt709:out_range=tv,format=yuv420p,"
            f"pad={window_width}:{window_height}:(ow-iw)/2:(oh-ih)/2:color={color},"
            f"pad={width}:{height}:{left}:{top}:color={color},"
            f"tpad=stop_mode=clone:{padding}[base];"
            "[base][1:v:0]overlay=0:0:shortest=1:format=auto,format=yuv420p[video]"
        )
        inputs = [*media.input_args(), "-loop", "1", "-framerate", str(FPS),
                  "-protocol_whitelist", "file", "-f", "image2", "-i", sidebar_image]
        mapping = ["-filter_complex", filters, "-map", "[video]"]
    ff.encode(
        "-y", "-filter_threads", str(threads), "-filter_complex_threads", str(threads),
        "-threads", str(threads), *inputs, *mapping, "-an",
        "-frames:v", str(frames), *encoder_args(encoder, size, threads),
        *COLOR, "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
        "-movie_timescale", "90000", output, timeout=max(300, frames // FPS * 30),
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
    size: tuple[int, int], target: int | None, encoder: str, threads: int,
    warn: Callable[[str], None], *, duration_mode: str = "auto", sidebar=None, overlap_detector=None,
    overlap_status="disabled", animations_path=None, effects_intensity='off', effects_seed=0, allow_video_effects=False,
) -> RenderResult:
    with TemporaryDirectory(prefix=".kidscut-", dir=output.parent) as tmp:
        work = Path(tmp)
        sidebar_image = None
        used_assets = []
        font_info = {}
        if sidebar is not None:
            from .sidebar import build_overlay
            sidebar_image = work / "sidebar.png"
            if sidebar.design and (sidebar.design['missing_assets'] or sidebar.design['unfilled_required_slots']):
                warn("Некоторые иллюстрации отсутствуют или повреждены; доступное оформление сохранено.")
            build_overlay(sidebar, size, sidebar_image, warn=warn, used_assets=used_assets, font_info=font_info)
        segments = []
        scenes = []
        overlap_events = []
        previous_video = None
        previous_start = 0
        remaining = target
        for candidates in live_scenes(media):
            segment = work / f"scene_{len(segments):03d}.mp4"
            for item in candidates:
                decision = None
                if overlap_detector is not None and previous_video is not None and not item.photo:
                    try:
                        decision = overlap_detector.compare(previous_video, item, previous_start)
                    except (FFmpegError, ValueError) as exc:
                        warn(f"Не удалось проверить перекрытие «{item.path.name}»: {exc}. Клип сохранён целиком.")
                source_start = decision.frames if decision else 0
                if source_start >= item.frames:
                    with item.path.open("rb") as source:
                        source_id = hashlib.file_digest(source, "sha256").hexdigest()
                    overlap_events.append({
                        "media_id": source_id, "removed_entire_clip": True,
                        "source_start": source_start / FPS, "source_end": item.frames / FPS,
                        "overlap_seconds": source_start / FPS,
                        "confidence": decision.confidence, "reason": decision.reason,
                        "mae": decision.mae, "dhash": decision.dhash,
                        "capture_gap_seconds": decision.capture_gap_seconds,
                    })
                    break
                available = item.frames - source_start
                frames = available if remaining is None else min(available, remaining)
                try:
                    render_scene(ff, item, segment, frames, size, encoder, threads,
                                 sidebar=sidebar, sidebar_image=sidebar_image,
                                 source_start_frame=source_start)
                except FFmpegError as exc:
                    if encoder != CPU:
                        raise
                    warn(f"Пропущен файл «{item.path.name}»: {exc}")
                    continue
                try:
                    with item.path.open("rb") as source:
                        source_id = hashlib.file_digest(source, "sha256").hexdigest()
                except OSError as exc:
                    raise FFmpegError(f"Не удалось прочитать исходник: {exc}") from exc
                start = sum(scene["duration_frames"] for scene in scenes)
                scenes.append({
                    "media_id": source_id, "kind": "photo" if item.photo else "video",
                    "order": len(scenes), "source_start_frame": source_start,
                    "source_end_frame": source_start + frames,
                    "timeline_start_frame": start, "timeline_end_frame": start + frames,
                    "source_start_seconds": source_start / FPS,
                    "source_end_seconds": (source_start + frames) / FPS,
                    "timeline_start_seconds": start / FPS, "timeline_end_seconds": (start + frames) / FPS,
                    "duration_frames": frames, "duration_seconds": frames / FPS,
                    "overlap_seconds": source_start / FPS,
                    "overlap_confidence": decision.confidence if decision else None,
                    "overlap_reason": decision.reason if decision else overlap_status,
                    "overlap_mae": decision.mae if decision else None,
                    "overlap_dhash": decision.dhash if decision else None,
                    "capture_gap_seconds": decision.capture_gap_seconds if decision else None,
                    "transition": None, "overlays": [],
                })
                segments.append(segment.name)
                previous_video = None if item.photo else item
                previous_start = source_start
                if remaining is not None:
                    remaining -= frames
                break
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
        frames = sum(scene["duration_frames"] for scene in scenes)
        from .animations import prepare_layers, render_layers
        layers = prepare_layers(animations_path, sidebar, effects_intensity, effects_seed, frames / FPS,
                                warn, allow_video=allow_video_effects)
        animation_status = 'off' if effects_intensity == 'off' else 'no_layers'
        if layers:
            try:
                animated = work / 'animated.mp4'
                render_layers(ff, manifest, animated, frames, size, layers, sidebar, effects_intensity, encoder, threads)
                manifest = work / 'animated.ffconcat'
                manifest.write_text('ffconcat version 1.0\nfile animated.mp4\n', encoding='ascii')
                animation_status = 'applied'
            except FFmpegError as exc:
                warn(f'Анимации недоступны: {exc}. Монтаж сохранён без эффектов.')
                layers = []
                animation_status = 'failed'
        try:
            mux(ff, manifest, result, frames, music)
        except FFmpegError as exc:
            if not music:
                raise
            warn(f"Музыку не удалось добавить: {exc}. Экспорт с тишиной.")
            music = None
            mux(ff, manifest, result, frames, music)
        verify(ff, result, size, frames)
        plan = {
            "version": 1, "fps": FPS, "width": size[0], "height": size[1],
            "duration_mode": "target" if target is not None else duration_mode, "target_frames": target,
            "duration_frames": frames, "duration_seconds": frames / FPS, "audio_mode": "music" if music else "silence",
            "scenes": scenes, "overlays": [], "overlap_status": overlap_status,
            "removed_overlaps": overlap_events,
            "animations": [layer.spec for layer in layers], "animation_status": animation_status,
            "effects_intensity": effects_intensity, "effects_seed": effects_seed,
        }
        if sidebar is not None:
            plan["layout"] = {"config": sidebar.config, "title": sidebar.title,
                              "title_orientation": sidebar.orientation, "assets": used_assets}
            if sidebar.design:
                plan["layout"].update(sidebar.design)
                plan["layout"]["font"] = font_info
        plan_path = output.with_suffix(".plan.json")
        staged_plan = work / "plan.json"
        staged_plan.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        previous_plan = None
        if plan_path.exists():
            previous_plan = plan_path.read_bytes()
        staged_plan.replace(plan_path)
        try:
            result.replace(output)
        except OSError:
            if previous_plan is None:
                plan_path.unlink(missing_ok=True)
            else:
                backup = work / "previous-plan.json"
                backup.write_bytes(previous_plan)
                backup.replace(plan_path)
            raise

    if remaining is not None and remaining > 0:
        warn(f"Материала хватило на {frames / FPS:.2f} с из {target / FPS:.0f} с.")
    return RenderResult(frames, len(segments), encoder, music is not None)


def render(
    ff: FFmpeg, inputs: list[Path], music_path: Path | None, output: Path,
    size: tuple[int, int], seconds: float | None, mode: str, threads: int,
    warn: Callable[[str], None], *, order: str = "input", duration_mode: str = "auto",
    sidebar=None, detect_overlap: bool = True, animations_path: Path | None = None,
    effects_intensity: str = 'subtle', effects_seed: int = 0, allow_video_effects: bool = False,
) -> RenderResult:
    if duration_mode not in {"auto", "full"}:
        raise FFmpegError("Неизвестный режим длительности.")
    if seconds is not None and (not math.isfinite(seconds) or seconds <= 0):
        raise FFmpegError("Длительность должна быть положительным конечным числом.")
    if seconds is not None and duration_mode == "full":
        raise FFmpegError("Режим full нельзя совмещать с целевой длительностью.")
    target = max(1, round(seconds * FPS)) if seconds is not None else None
    if output.suffix.lower() != ".mp4":
        raise FFmpegError("Укажите выходной файл с расширением .mp4.")
    output = output.absolute()
    sources = [*inputs, music_path] if music_path else inputs
    if any(source.resolve() in {output.resolve(), output.with_suffix(".plan.json").resolve()} for source in sources):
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
    if order == "capture":
        if any(item.captured is None for item in media):
            warn("Время съёмки доступно не для всех клипов. Используется порядок имён файлов.")
            media.sort(key=lambda item: (item.path.name.casefold(), item.path.name, str(item.path)))
        else:
            media.sort(key=lambda item: (item.captured, item.path.name.casefold(), str(item.path)))
    music = None
    if music_path:
        try:
            music = read_music(ff, music_path)
        except FFmpegError as exc:
            warn(f"Музыку не удалось открыть: {exc}")
    if music is None:
        warn("Экспорт с тишиной.")

    overlap_detector = None
    overlap_status = "отключено пользователем" if not detect_overlap else "полный режим"
    if detect_overlap and duration_mode != "full":
        try:
            from .overlap import OverlapDetector
            overlap_detector = OverlapDetector(ff)
            overlap_status = "включено"
        except ImportError:
            overlap_status = "недоступны OpenCV или NumPy"
            warn("OpenCV или NumPy недоступны; перекрытия сохраняются. Установите requirements-ml.txt.")
    output.parent.mkdir(parents=True, exist_ok=True)
    if mode == "auto":
        hardware = HARDWARE.get(sys.platform)
        if hardware:
            try:
                ff.check_encoder(hardware, size, threads)
                return assemble(ff, media, music, output, size, target, hardware, threads, warn, duration_mode=duration_mode, sidebar=sidebar,
                                overlap_detector=overlap_detector, overlap_status=overlap_status, animations_path=animations_path,
                                effects_intensity=effects_intensity, effects_seed=effects_seed, allow_video_effects=allow_video_effects)
            except FFmpegError as exc:
                warn(f"{hardware} недоступен или рендер завершился ошибкой: {exc}. Повтор на CPU.")
    return assemble(ff, media, music, output, size, target, CPU, threads, warn, duration_mode=duration_mode, sidebar=sidebar,
                    overlap_detector=overlap_detector, overlap_status=overlap_status, animations_path=animations_path,
                    effects_intensity=effects_intensity, effects_seed=effects_seed, allow_video_effects=allow_video_effects)
