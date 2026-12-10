"""Консервативный поиск совпадающих последовательностей на стыках видео."""

from dataclasses import dataclass
import subprocess

import cv2
import numpy as np

from .ffmpeg import FPS, FFmpegError

RATE = 15
WINDOW_SECONDS = 4


@dataclass(frozen=True)
class Overlap:
    frames: int
    confidence: float
    reason: str
    mae: float | None = None
    dhash: float | None = None
    capture_gap_seconds: float | None = None


def _dhash(frame):
    reduced = cv2.resize(frame, (9, 8), interpolation=cv2.INTER_AREA)
    return reduced[:, 1:] > reduced[:, :-1]


def compare_sequences(previous, current, previous_frames, current_frames, capture_gap=None):
    """Сравнивает суффикс и префикс на общей временной сетке RATE fps."""
    limit = min(len(previous), len(current), previous_frames * RATE // FPS,
                current_frames * RATE // FPS)
    candidates = []
    for count in range(6, limit + 1):
        a = previous[-count:].astype(np.float32)
        b = current[:count].astype(np.float32)
        errors = np.abs(a - b).mean(axis=(1, 2))
        mean = float(errors.mean())
        if mean > 6 or float(np.percentile(errors, 90)) > 15:
            continue
        hashes = [int(np.count_nonzero(_dhash(x) != _dhash(y))) for x, y in zip(a, b)]
        median_hash = float(np.median(hashes))
        if median_hash > 6 or np.mean(np.asarray(hashes) <= 12) < 0.8:
            continue
        motion = float(np.abs(np.diff(b, axis=0)).mean())
        if motion < 2:
            continue
        alternatives = []
        for shift in (1, 2):
            alternatives.append(float(np.abs(a[shift:] - b[:-shift]).mean()))
            alternatives.append(float(np.abs(a[:-shift] - b[shift:]).mean()))
        if min(alternatives) < mean + max(2.0, mean * 0.5):
            continue
        candidates.append((count, mean, median_hash, motion))
    if not candidates:
        return Overlap(0, 0.0, "совпадение последовательности не подтверждено",
                       capture_gap_seconds=capture_gap)
    count, mae, dhash, _ = max(candidates, key=lambda row: row[0])
    frames = min(count * FPS // RATE, previous_frames, current_frames)
    # Score is a deterministic similarity heuristic, not a calibrated probability.
    confidence = round(max(0.0, min(1.0, 1 - mae / 15)), 3)
    return Overlap(frames, confidence, "совпадающая движущаяся последовательность",
                   round(mae, 3), dhash, capture_gap)


class OverlapDetector:
    def __init__(self, ff):
        self.ff = ff
        self.cache = {}

    def sample(self, media, tail):
        duration = media.frames / FPS
        start = max(0.0, duration - WINDOW_SECONDS) if tail else 0.0
        length = min(duration, WINDOW_SECONDS)
        key = (media.path, start, length)
        if key in self.cache:
            return self.cache[key]
        filters = (
            f"fps={RATE}:start_time=0:eof_action=pass,{media.video_filters}"
            "scale=96:96:force_original_aspect_ratio=decrease:force_divisible_by=2:"
            "reset_sar=1:out_primaries=bt709:out_transfer=bt709:"
            "out_color_matrix=bt709:out_range=tv,"
            "pad=96:96:(ow-iw)/2:(oh-ih)/2,format=gray"
        )
        try:
            result = subprocess.run(
                [str(self.ff.ffmpeg), "-hide_banner", "-loglevel", "error", "-xerror",
                 "-nostdin", "-ss", str(start), "-protocol_whitelist", "file",
                 "-f", media.demuxer, "-i", str(media.path), "-map", f"0:{media.stream}",
                 "-an", "-t", str(length), "-vf", filters, "-pix_fmt", "gray",
                 "-f", "rawvideo", "-"],
                stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=120,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise FFmpegError("не удалось выполнить анализ последовательности кадров") from exc
        if len(result.stdout) % (96 * 96):
            raise FFmpegError("некорректный объём кадров анализа")
        frames = np.frombuffer(result.stdout, dtype=np.uint8).reshape((-1, 96, 96))
        frames = frames[:, ::2, ::2].copy()
        self.cache[key] = frames
        return frames

    def compare(self, previous, current, previous_start=0):
        gap = None
        if previous.captured and current.captured:
            gap = round((current.captured - previous.captured).total_seconds(), 3)
        if gap is not None and abs(gap) > max(10.0, (previous.frames + current.frames) / FPS + 5.0):
            return Overlap(0, 0.0, "временной интервал слишком велик для уверенного совпадения",
                           capture_gap_seconds=gap)
        return compare_sequences(
            self.sample(previous, True), self.sample(current, False),
            previous.frames - previous_start, current.frames, gap,
        )
