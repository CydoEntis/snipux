"""Several runs of the real app in both looks, and the middle of each number.

    python -m tools.speed.compare --out FOLDER [--runs 3]

Every run is a process with a home folder of its own, so none of them sees the
settings of whoever runs this. `FOLDER` gets the pictures of the first run of
each look, `numbers.json`, and `numbers.md`.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_LOOKS = ("qt", "entis")
_LIMIT_S = 120
# What is done, in order. The first use of a thing in a process is the cold
# one, and `rest` is long enough for the helper to have gone.
_SCRIPTS = {
    "snip": "idle,forget,snip,snip,snip,rest,snip,rest,snip,rest",
    "settings": "settings,settings,rest",
    "editor": "editor,editor,rest",
    "recents": "recents,recents",
}
_ONCE = {"working": "bars,video", "profile": "profile"}
_KEPT_MS, _REST_MS, _WATCH_MS = 1500, 3000, 1300


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--runs", type=int, default=3)
    options = parser.parse_args()
    out = options.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    found: dict[str, list] = {}
    for run in range(options.runs):
        for look in _LOOKS:
            for name, script in {**_SCRIPTS, **({} if run else _ONCE)}.items():
                pictures = out / f"{look}-{name}" if run == 0 else None
                key = f"{look} {name}"
                found.setdefault(key, []).append(_run(look, script, pictures, out))
                # Each time, so one that is cut short still has something to say.
                (out / "numbers.json").write_text(json.dumps(found, indent=1))
                (out / "numbers.md").write_text(_table(found))
    print(_table(found))
    return 0


def _run(look: str, script: str, pictures: Path | None, out: Path) -> list[dict]:
    command = [
        sys.executable, "-m", "tools.speed.one", "--do", script,
        "--keep", str(_KEPT_MS), "--rest", str(_REST_MS),
        "--watch", str(_WATCH_MS),
    ]
    if pictures is not None:
        command += ["--pictures", str(pictures)]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        try:
            ran = subprocess.run(
                command, cwd=_ROOT, env=_environment(home, look), capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=_LIMIT_S,
            )
        except subprocess.TimeoutExpired as error:
            return _went_wrong(out, look, script, f"timed out\n{error.stdout}\n{error.stderr}")
        notes = Path(home, ".config", "snipux-trial")
        said = [each.read_text("utf-8", "replace") for each in notes.glob("*.log")]
    answers = [line for line in ran.stdout.splitlines() if line.startswith("[{")]
    looks = {step.get("look") for line in answers for step in json.loads(line)}
    if said or not answers or looks - {None, look}:
        _went_wrong(out, look, script, "\n".join([ran.stdout, ran.stderr, *said]))
    return json.loads(answers[-1]) if answers else []


def _went_wrong(out: Path, look: str, script: str, said: str) -> list:
    with (out / "problems.txt").open("a", encoding="utf-8") as problems:
        problems.write(f"== {look}: {script}\n{said}\n")
    return []


def _environment(home: str, look: str) -> dict[str, str]:
    folders = {
        "HOME": home, "USERPROFILE": home, "APPDATA": str(Path(home, "Roaming")),
        "LOCALAPPDATA": str(Path(home, "Local")), "XDG_CONFIG_HOME": str(Path(home, ".config")),
    }
    for folder in folders.values():
        Path(folder).mkdir(parents=True, exist_ok=True)
    return {
        **os.environ, **folders, "SNIPUX_UI": look, "SNIPUX_TRIAL": "1", "SNIPUX_THROWAWAY": "1",
        "PYTHONFAULTHANDLER": "1", "PYTHONIOENCODING": "utf-8",
    }


def _table(found: dict[str, list]) -> str:
    rows = ["| what | number | runs | median |", "| --- | --- | --- | --- |"]
    for key, runs in found.items():
        steps = max((len(run) for run in runs), default=0)
        for step in range(steps):
            done = [run[step] for run in runs if len(run) > step]
            for number in done[0]:
                values = [each.get(number) for each in done]
                numbers = [each for each in values if isinstance(each, (int, float))]
                if number == "did" or not numbers:
                    continue
                rows.append(
                    f"| {key} {step + 1} {done[0]['did']} | {number} | {values} "
                    f"| {statistics.median(numbers):.0f} |"
                )
    return "\n".join(rows) + "\n"


if __name__ == "__main__":
    sys.exit(main())
