"""Оценка размеченных границ для сохранённого эксперимента."""

import argparse
import csv
import json
from pathlib import Path

from experiments.agglomerative import boundary_metrics


def evaluate(report_path, label_path, method):
    report = json.loads(report_path.read_text(encoding="utf-8"))
    expected = {}
    predicted = {}
    for lesson_id, modes in report["lessons"].items():
        groups = modes[method]
        for group_index, group in enumerate(groups):
            for index, clip_id in enumerate(group):
                if group_index == 0 and index == 0:
                    previous = clip_id
                    continue
                key = (lesson_id, previous, clip_id)
                if key in expected:
                    raise ValueError("Повторная граница в эксперименте.")
                expected[key] = True
                predicted[key] = int(index == 0)
                previous = clip_id
    marks = {}
    with label_path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (row["lesson_id"], row["previous_clip_id"], row["next_clip_id"])
            if key not in expected or key in marks:
                raise ValueError("Неизвестная или повторная граница в таблице.")
            raw = row["boundary"].strip()
            if raw not in ("", "0", "1"):
                raise ValueError("Разметка должна содержать 0, 1 или пустую ячейку.")
            marks[key] = int(raw) if raw else None
    if marks.keys() != expected.keys():
        raise ValueError("Таблица не содержит все границы эксперимента.")
    return boundary_metrics([predicted[key] for key in expected], [marks[key] for key in expected])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("method", help="Например agglomerative_0.5")
    args = parser.parse_args()
    print(json.dumps(evaluate(args.report, args.labels, args.method), ensure_ascii=False))
