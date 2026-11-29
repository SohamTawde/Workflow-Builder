"""Build and distribute the portable Windows x64 archive."""

import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

VERSION = "0.8.0"
ARCHIVE_NAME = f"Workflow-Builder-{VERSION}-Windows-x64.zip"
PREVIOUS_RELEASE = re.compile(r"Workflow-Builder-\d+\.\d+\.\d+-Windows-x64\.zip(?:\.sha256)?")
RUNTIME_SHA256 = "3c01d7cfc666f746a6f064f60fb2156ab0ec464d3d738ab796371a46a9bb24a2"
PDF_SHA256 = "5edb9b033dd55cecead9303370e6854c1a3b979669bde1c46024cde0228405b1"
PROJECT = Path(__file__).resolve().parents[1]
MODULES = (
    "condition_prompt.py", "describe.py", "documents.py", "engine.py", "execution.py", "file_conditions.py",
    "graph.py", "path_policy.py", "portable.py", "route_review.py", "sample.py", "server.py", "watchers.py",
    "windows_notifications.py", "windows_tray.py",
)
LAUNCHER = """@echo off
setlocal
cd /d "%~dp0"
"runtime\\python.exe" -B "app\\server.py" --open --data-dir "%~dp0.workflow-builder"
if errorlevel 1 pause
"""
TRAY_LAUNCHER = """@echo off
setlocal
start "" "%~dp0runtime\\pythonw.exe" -B "%~dp0app\\server.py" --tray --open --data-dir "%~dp0.workflow-builder"
"""


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prune_previous(directory):
    keep = {ARCHIVE_NAME, ARCHIVE_NAME + ".sha256"}
    for entry in directory.glob("Workflow-Builder-*-Windows-x64.zip*"):
        if (entry.name not in keep and PREVIOUS_RELEASE.fullmatch(entry.name)
                and not entry.is_symlink() and entry.is_file()):
            entry.unlink()
            print(f"Removed previous release {entry}")


def mirror_release(archive, destination, digest):
    if not destination.is_dir():
        raise ValueError(f"The second-copy folder does not exist: {destination}")
    if destination.resolve() == archive.parent.resolve():
        return
    target = destination / archive.name
    with TemporaryDirectory(prefix=".workflow-release-", dir=destination) as staging:
        staged = Path(staging) / archive.name
        shutil.copyfile(archive, staged)
        if sha256(staged) != digest:
            raise ValueError("The second copy did not match the original archive.")
        staged.replace(target)
    print(f"Copied {target}")
    prune_previous(destination)


def package(runtime, target, pdf_wheel, copy_to=None):
    if target.name != ARCHIVE_NAME:
        raise ValueError(f"Use {ARCHIVE_NAME} as the release filename.")
    if sha256(runtime) != RUNTIME_SHA256:
        raise ValueError("The runtime must match the official Python 3.14.9 Windows x64 embeddable ZIP.")
    if sha256(pdf_wheel) != PDF_SHA256:
        raise ValueError("The wheel must match the official pypdf 7.2.0 package.")
    web = PROJECT / "web" / "dist"
    if not (web / "index.html").is_file():
        raise ValueError("Build the frontend with npm run build before packaging.")

    target.parent.mkdir(exist_ok=True, parents=True)
    root = f"Workflow Builder {VERSION}"
    with TemporaryDirectory(prefix=".workflow-release-", dir=target.parent) as staging:
        archive = Path(staging) / target.name
        with ZipFile(runtime) as python, ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=6) as release:
            for member in python.namelist():
                if member.endswith("/"):
                    continue
                data = python.read(member)
                if member.endswith("._pth"):
                    data = data.rstrip() + b"\r\n..\\app\r\n"
                release.writestr(f"{root}/runtime/{member}", data)
            with ZipFile(pdf_wheel) as dependency:
                for member in dependency.namelist():
                    if member.startswith(("pypdf/", "pypdf-7.2.0.dist-info/")) and not member.endswith("/"):
                        release.writestr(f"{root}/app/{member}", dependency.read(member))
            for name in MODULES:
                release.write(PROJECT / name, f"{root}/app/{name}")
            for source in sorted(web.rglob("*")):
                if source.is_file():
                    release.write(source, f"{root}/app/web/dist/{source.relative_to(web).as_posix()}")
            release.write(PROJECT / "docs" / "Quick start.txt", f"{root}/Quick start.txt")
            release.writestr(f"{root}/Start Workflow Builder.cmd", LAUNCHER.replace("\n", "\r\n"))
            release.writestr(f"{root}/Start Workflow Builder in tray.cmd", TRAY_LAUNCHER.replace("\n", "\r\n"))
        with ZipFile(archive) as release:
            if invalid := release.testzip():
                raise ValueError(f"Archive verification failed at {invalid}.")
        digest = sha256(archive)
        checksum = archive.with_suffix(".zip.sha256")
        checksum.write_text(f"{digest}  {target.name}\n", encoding="ascii")
        archive.replace(target)
        checksum.replace(target.with_suffix(".zip.sha256"))

    print(f"Created {target} ({target.stat().st_size:,} bytes)")
    prune_previous(target.parent)
    if copy_to is not None:
        mirror_release(target, copy_to, digest)


def configured_copy_folder():
    config = PROJECT / ".release-local.json"
    if not config.is_file():
        return None
    settings = json.loads(config.read_text(encoding="utf-8"))
    value = settings.get("copy_to") if isinstance(settings, dict) else None
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("Set an absolute copy_to folder in .release-local.json.")
    return Path(value)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pdf-wheel", type=Path, required=True, help="Official pypdf 7.2.0 wheel")
    copies = parser.add_mutually_exclusive_group()
    copies.add_argument("--copy-to", type=Path, metavar="DIRECTORY", help="Keep a second copy here")
    copies.add_argument("--local-only", action="store_true", help="Build without the configured second copy")
    args = parser.parse_args()
    try:
        copy_to = None if args.local_only else args.copy_to or configured_copy_folder()
        package(args.runtime, args.output, args.pdf_wheel, copy_to)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
