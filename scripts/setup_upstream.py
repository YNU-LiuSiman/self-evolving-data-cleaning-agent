"""One-command helper to clone upstream repositories & apply minimal patches."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT / "external"

REPOS = [
    ("ai-data-science-team", "https://github.com/business-science/ai-data-science-team.git"),
    ("Uniclean-bench-Result", "https://github.com/qzkinhit/Uniclean-bench-Result.git"),
]


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print(">>", " ".join(cmd))
    subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=True)


def main() -> None:
    EXTERNAL.mkdir(parents=True, exist_ok=True)
    for name, url in REPOS:
        dst = EXTERNAL / name
        if dst.exists():
            print(f"[skip] {dst} already exists")
        else:
            run(["git", "clone", "--depth", "1", url, str(dst)])
    patch_script = ROOT / "patches" / "apply_ai_team_patch.py"
    if patch_script.exists():
        run([sys.executable, str(patch_script)])
    print("Upstream setup complete.")


if __name__ == "__main__":
    main()
