"""Build shareable ZIP and .skill archives for guofeng-video-studio with reproducible SHA256 inventory."""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
NAME = "guofeng-video-studio"
VERSION = "2.0.0"


def allowed(f: Path) -> bool:
    return (
        f.is_file()
        and not f.is_symlink()
        and not any(x in f.parts for x in ("__pycache__", ".git", ".venv"))
        and f.suffix != ".pyc"
        and f.name not in ("SHA256SUMS.json", ".local.json")
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)

    files = sorted(f for f in SKILL.rglob("*") if allowed(f))
    manifest = {
        "skill": NAME,
        "version": VERSION,
        "files": [
            {
                "path": f.relative_to(SKILL).as_posix(),
                "bytes": f.stat().st_size,
                "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            }
            for f in files
        ],
    }
    (SKILL / "SHA256SUMS.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    files.append(SKILL / "SHA256SUMS.json")

    powershell = f'''param([Parameter(Mandatory=$true)][string]$ProjectRoot,[string]$Python="python")
$ErrorActionPreference="Stop"
& $Python (Join-Path $PSScriptRoot "{NAME}/scripts/install_skill.py") --project-root $ProjectRoot
if($LASTEXITCODE -ne 0){{throw "Skill installation failed"}}
'''
    shell = f'''#!/bin/sh
set -eu
if [ "$#" -ne 1 ]; then echo 'Usage: sh install.sh /path/to/project'; exit 2; fi
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 "$ROOT/{NAME}/scripts/install_skill.py" --project-root "$1"
'''
    outer_readme = (SKILL / "references/installation.md").read_text(encoding="utf-8").replace(
        "](", f"]({NAME}/references/"
    ).replace(f"]({NAME}/references/{NAME}/", f"]({NAME}/")

    archive = output / f"{NAME}-v{VERSION}-安装包.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in files:
            z.write(f, Path(SKILL.name) / f.relative_to(SKILL))
        z.writestr("安装Skill.ps1", powershell.encode("utf-8-sig"))
        z.writestr("install.sh", shell)
        z.writestr("安装与调用说明.md", outer_readme)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None

    standard = output / f"{NAME}-v{VERSION}.skill"
    with zipfile.ZipFile(standard, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in files:
            z.write(f, Path(SKILL.name) / f.relative_to(SKILL))
    with zipfile.ZipFile(standard) as z:
        assert z.testzip() is None

    for f in (archive, standard):
        (output / (f.name + ".sha256")).write_text(
            hashlib.sha256(f.read_bytes()).hexdigest() + "  " + f.name + "\n", encoding="utf-8"
        )

    record = {
        "skill": NAME,
        "version": VERSION,
        "skill_files": len(files),
        "zip": str(archive),
        "skill_archive": str(standard),
        "zip_bytes": archive.stat().st_size,
        "skill_bytes": standard.stat().st_size,
        "personal_voice_or_paths_included": False,
    }
    (output / "打包记录.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
