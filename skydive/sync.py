"""Copy the engine from the SkyDive project, rebuild the bridge, and keep the old engine if that fails.

Usage: python skydive/sync.py [path to SkyDive]      Only reads from the SkyDive project.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CRATES = ("core", "windows", "local")


def build() -> bool:
    # Tests run too, because these crates decide what may be clicked.
    for command in (["cargo", "test", "--release", "--quiet"], ["cargo", "build", "--release"]):
        if subprocess.run(command, cwd=HERE).returncode:
            return False
    (HERE / "bin").mkdir(exist_ok=True)
    shutil.copy2(HERE / "target" / "release" / "skydive-bridge.exe", HERE / "bin")
    return True


def main() -> int:
    if sys.argv[1:] == ["--build-only"]:
        return 0 if build() else 1
    source = Path(sys.argv[1] if len(sys.argv) > 1 else HERE.parent.parent / "SkyDive") / "crates"
    if not all((source / c / "Cargo.toml").is_file() for c in CRATES):
        print(f"No SkyDive project found at {source.parent}")
        return 1
    with tempfile.TemporaryDirectory() as saved:
        shutil.copytree(HERE / "crates", Path(saved) / "crates")
        for crate in CRATES:
            shutil.rmtree(HERE / "crates" / crate, ignore_errors=True)
            shutil.copytree(source / crate, HERE / "crates" / crate, ignore=shutil.ignore_patterns("target"))
        if build():
            print("SkyDive's engine is up to date.")
            return 0
        shutil.rmtree(HERE / "crates")
        shutil.copytree(Path(saved) / "crates", HERE / "crates")
        print("The new version didn't build or failed its tests, so the previous engine was kept.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
