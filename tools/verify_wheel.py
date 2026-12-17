"""Build only tracked sources, inspect the wheel and smoke-test a clean install."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import venv
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ("a01", "a02", "a03", "a04", "a06", "e03", "e04")
WHEEL = "instagram_toolkit-1.0.0-py3-none-any.whl"


def verify(work: Path) -> None:
    source = work / "source"
    files = subprocess.check_output(
        ["git", "ls-files", "--", "instagram_toolkit"], cwd=ROOT, text=True
    ).splitlines()
    modules = {name for name in files if name.endswith(".py")}
    for name in sorted(modules | {"README.md", "pyproject.toml"}):
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)

    pip = [sys.executable, "-I", "-m", "pip", "--disable-pip-version-check"]
    subprocess.run([*pip, "wheel", "--no-deps", "--wheel-dir", str(work), "."],
                   cwd=source, check=True)
    wheel = work / WHEEL
    info = "instagram_toolkit-1.0.0.dist-info/"
    with ZipFile(wheel) as archive:
        metadata = BytesParser().parsebytes(archive.read(info + "METADATA"))
        if (metadata["Name"] != "instagram-toolkit" or metadata["Version"] != "1.0.0"
                or metadata.get_all("Requires-Dist")):
            raise ValueError("incorrect package metadata or runtime dependencies")
        expected = modules | {info + n for n in ("METADATA", "WHEEL", "RECORD",
                                                "top_level.txt")}
        entries = set(archive.namelist())
        required = expected - {info + "top_level.txt"}
        if not required <= entries <= expected or archive.testzip() is not None:
            raise ValueError("unexpected wheel contents or damaged archive")

    env = work / "clean"
    venv.EnvBuilder(with_pip=False).create(env)
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    subprocess.run([*pip, "--python", str(python), "install", "--no-index",
                    "--no-deps", str(wheel)], cwd=work, check=True)
    for agent in AGENTS:
        result = subprocess.run(
            [str(python), "-I", "-m", "instagram_toolkit.agents." + agent, "--help"],
            cwd=work, check=True, stdout=subprocess.PIPE, timeout=30,
        )
        if agent.upper().encode() not in result.stdout or b"--log-level" not in result.stdout:
            raise ValueError(f"incorrect help for {agent}")
        print(f"PASS: installed {agent.upper()} CLI")
    destination = ROOT / "dist" / WHEEL
    destination.parent.mkdir(exist_ok=True)
    if destination.exists():
        raise FileExistsError("Move the prior wheel before building another copy.")
    with destination.open("xb") as stream:
        stream.write(wheel.read_bytes())
    print("Verified wheel:", destination.name)
    print("SHA256:", hashlib.sha256(destination.read_bytes()).hexdigest())


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        verify(Path(folder))
