"""Create a consistent code/database/media snapshot without dependencies or secrets."""
import argparse
from contextlib import closing
import sqlite3
import subprocess
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
    ).decode().split("\0")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        database = Path(temp) / "active_health.db"
        if (ROOT / "active_health.db").exists():
            with closing(sqlite3.connect(ROOT / "active_health.db")) as src, closing(sqlite3.connect(database)) as dst:
                src.backup(dst)
        with tarfile.open(args.output, "w:gz") as archive:
            for name in sorted(set(files)):
                if name and (ROOT / name).is_file():
                    archive.add(ROOT / name, arcname=name)
            if database.exists():
                archive.add(database, arcname="active_health.db")
            for directory in (ROOT / "uploads", ROOT / "data/demo_videos", ROOT / "frontend/public/models"):
                for path in directory.rglob("*"):
                    if path.is_file():
                        archive.add(path, arcname=path.relative_to(ROOT))
    print(args.output.resolve(), args.output.stat().st_size)


if __name__ == "__main__":
    main()
