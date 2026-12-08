"""Crop clean watermark-free single-character anchor images from turnaround sheets or scenes."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_box(raw: str, width: int, height: int) -> tuple[int, int, int, int]:
    parts = [float(x.strip()) for x in raw.split(",")]
    if len(parts) != 4:
        raise ValueError("--box must have 4 comma-separated numbers: x0,y0,x1,y1")
    x0, y0, x1, y1 = parts
    if all(0.0 <= v <= 1.0 for v in parts) and x1 <= 1.0 and y1 <= 1.0 and (x1 > x0 and y1 > y0):
        px0, py0 = round(x0 * width), round(y0 * height)
        px1, py1 = round(x1 * width), round(y1 * height)
    else:
        px0, py0, px1, py1 = round(x0), round(y0), round(x1), round(y1)
    px0 = max(0, min(px0, width - 1))
    py0 = max(0, min(py0, height - 1))
    px1 = max(px0 + 1, min(px1, width))
    py1 = max(py0 + 1, min(py1, height))
    return px0, py0, px1, py1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--box", required=True, help="x0,y0,x1,y1 in normalized [0..1] fractions or pixels")
    ap.add_argument("--max-side", type=int, help="Optional max output side length using LANCZOS")
    ap.add_argument("--quality", type=int, default=95)
    args = ap.parse_args()

    src = args.source.resolve(strict=True)
    out = args.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(src) as im:
        src_size = [im.width, im.height]
        box = parse_box(args.box, im.width, im.height)
        cropped = im.crop(box)
        if args.max_side and max(cropped.width, cropped.height) > args.max_side:
            scale = args.max_side / max(cropped.width, cropped.height)
            cropped = cropped.resize(
                (max(1, round(cropped.width * scale)), max(1, round(cropped.height * scale))),
                Image.Resampling.LANCZOS,
            )
        suffix = out.suffix.lower()
        if suffix in (".jpg", ".jpeg"):
            cropped.convert("RGB").save(out, format="JPEG", quality=args.quality, subsampling=0)
        elif suffix == ".png":
            cropped.save(out, format="PNG")
        else:
            cropped.save(out)
        out_size = [cropped.width, cropped.height]

    report = {
        "source": str(src),
        "out": str(out),
        "source_size": src_size,
        "crop_box": list(box),
        "output_size": out_size,
        "bytes": out.stat().st_size,
        "sha256": sha256_file(out),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
