"""Verify SHA256 manifest and install guofeng-video-studio into a project or chosen target."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
NAME = "guofeng-video-studio"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(root: Path, manifest: dict) -> int:
    for row in manifest["files"]:
        relative = Path(row["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Unsafe manifest path")
        path = root / relative
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("Manifest path escapes skill directory")
        if not path.is_file() or path.stat().st_size != row["bytes"] or sha256_file(path) != row["sha256"]:
            raise ValueError("Manifest mismatch: " + row["path"])
    return len(manifest["files"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-root", type=Path)
    ap.add_argument("--target", type=Path)
    ap.add_argument("--verify-only", action="store_true")
    a = ap.parse_args()

    if a.project_root and a.target:
        raise ValueError("Choose --project-root OR --target")
    manifest = json.loads((SOURCE / "SHA256SUMS.json").read_text(encoding="utf-8"))
    count = verify(SOURCE, manifest)
    if a.verify_only:
        print(json.dumps({"verified": True, "files": count, "source": str(SOURCE)}, ensure_ascii=False))
        return 0
    if not (a.project_root or a.target):
        raise ValueError("Specify --project-root or --target")

    target = (
        a.target.expanduser() if a.target else a.project_root.expanduser() / ".agents/skills" / NAME
    ).resolve()
    if target == SOURCE:
        print("Already installed in this project: " + str(target))
        return 0

    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        try:
            verify(target, manifest)
        except Exception as error:
            raise FileExistsError(
                "Target contains another revision. Preserve it and choose a new target: " + str(target)
            ) from error
        print("Identical skill already installed: " + str(target))
        return 0

    staging = parent / ("." + NAME + "-install-" + uuid.uuid4().hex)
    staging.mkdir()
    for row in manifest["files"] + [{"path": "SHA256SUMS.json"}]:
        source = SOURCE / row["path"]
        dest = staging / row["path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
    verify(staging, manifest)
    for folder in (staging, target):
        if not folder.resolve().is_relative_to(parent.resolve()):
            raise ValueError("Install directory escaped selected target parent")
    os.replace(staging, target)
    print(
        json.dumps(
            {
                "installed": True,
                "skill": str(target),
                "files": count,
                "invocation": f"${NAME}",
                "note": "Refresh or reopen the host Agent session if skill discovery is cached. No account, application, model or voice was installed.",
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
