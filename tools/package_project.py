"""Create a source-only project archive without runtime data or secrets."""
from __future__ import annotations

import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "Cinephile-OS-Jarvis.zip"
EXCLUDED_DIRS = {".git", ".next", "__pycache__", "node_modules", ".venv", "venv", "data", "target"}
EXCLUDED_FILES = {".env", ".env.local"}


def main() -> None:
    count = 0
    with ZipFile(OUTPUT, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for current, dirs, filenames in os.walk(ROOT, topdown=True):
            dirs[:] = sorted(name for name in dirs if name not in EXCLUDED_DIRS)
            for filename in filenames:
                path = Path(current) / filename
                relative = path.relative_to(ROOT)
                if path == OUTPUT or filename in EXCLUDED_FILES or filename.endswith((".pyc", ".tsbuildinfo", ".log")):
                    continue
                archive.write(path, relative.as_posix())
                count += 1
    print(f"Created {OUTPUT} with {count} source and project files ({OUTPUT.stat().st_size / 1048576:.2f} MiB).")


if __name__ == "__main__":
    main()
