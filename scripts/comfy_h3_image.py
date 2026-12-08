"""Call local ComfyUI MiniMax-H3-Image workflow via HTTP API (stdlib only)."""
from __future__ import annotations

import argparse
import json
import mimetypes
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path


def upload_image(base_url: str, image_path: Path) -> str:
    """Upload a local reference image to ComfyUI input/ and return its server filename."""
    boundary = f"----ComfyBoundary{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
    data = image_path.read_bytes()
    parts = [
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{image_path.name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n".encode("utf-8"),
        data,
        f"\r\n--{boundary}\r\n"
        f'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue'
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    name = res.get("name") or image_path.name
    sub = res.get("subfolder") or ""
    return f"{sub}/{name}" if sub else name


def build_workflow(
    prompt: str,
    width: int,
    height: int,
    seed: int,
    prefix: str,
    unet_name: str,
    clip_name: str,
    vae_name: str,
    ref_names: list[str],
) -> dict:
    """Build the 12-node MiniMax H3 Image API prompt graph."""
    cond_inputs: dict = {
        "clip": ["2", 0],
        "vae": ["3", 0],
        "prompt": prompt,
        "width": width,
        "height": height,
    }
    graph: dict = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet_name, "weight_dtype": "default"},
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip_name, "type": "minimax", "device": "default"},
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": vae_name},
        },
        "4": {
            "class_type": "MiniMaxH3ImageConditioning",
            "inputs": cond_inputs,
        },
        "5": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["4", 0]},
        },
        "6": {
            "class_type": "CFGGuider",
            "inputs": {
                "model": ["1", 0],
                "positive": ["4", 0],
                "negative": ["5", 0],
                "cfg": 1.0,
            },
        },
        "7": {
            "class_type": "BasicScheduler",
            "inputs": {
                "model": ["1", 0],
                "scheduler": "simple",
                "steps": 6,
                "denoise": 1.0,
            },
        },
        "8": {
            "class_type": "SamplerLCM",
            "inputs": {"s_noise": 1.1, "s_noise_end": 0.9, "noise_clip_std": 0.0},
        },
        "9": {
            "class_type": "RandomNoise",
            "inputs": {"noise_seed": seed},
        },
        "10": {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {
                "noise": ["9", 0],
                "guider": ["6", 0],
                "sampler": ["8", 0],
                "sigmas": ["7", 0],
                "latent_image": ["4", 1],
            },
        },
        "11": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["10", 0], "vae": ["3", 0]},
        },
        "12": {
            "class_type": "SaveImage",
            "inputs": {"images": ["11", 0], "filename_prefix": prefix},
        },
    }
    for idx, server_name in enumerate(ref_names, start=1):
        node_id = str(20 + idx)
        graph[node_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": server_name},
        }
        cond_inputs[f"images.image_{idx}"] = [node_id, 0]
    return graph


def http_json(url: str, payload: dict | None = None, timeout: int = 30) -> dict:
    """Perform a GET or JSON POST request and parse the JSON response."""
    if payload is not None:
        raw = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url, data=raw, headers={"Content-Type": "application/json"}, method="POST"
        )
    else:
        req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc


def wait_and_download(
    base_url: str, prompt_id: str, out_path: Path, timeout_sec: int
) -> tuple[float, int]:
    """Poll ComfyUI /history until output image is ready and save it locally."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_sec:
        hist = http_json(f"{base_url.rstrip('/')}/history/{prompt_id}", timeout=15)
        entry = hist.get(prompt_id)
        if entry:
            status = entry.get("status") or {}
            if status.get("status_str") == "error":
                raise RuntimeError(f"ComfyUI node error: {json.dumps(status, ensure_ascii=False)}")
            outputs = entry.get("outputs") or {}
            images = (outputs.get("12") or {}).get("images") or []
            if images:
                info = images[0]
                qs = urllib.parse.urlencode(
                    {
                        "filename": info["filename"],
                        "subfolder": info.get("subfolder", ""),
                        "type": info.get("type", "output"),
                    }
                )
                with urllib.request.urlopen(f"{base_url.rstrip('/')}/view?{qs}", timeout=60) as resp:
                    img_bytes = resp.read()
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(img_bytes)
                return time.monotonic() - t0, len(img_bytes)
            if status.get("completed"):
                raise RuntimeError(
                    f"Task completed without SaveImage output: {json.dumps(entry, ensure_ascii=False)}"
                )
        time.sleep(2)
    raise TimeoutError(f"Timed out after {timeout_sec}s waiting for prompt_id={prompt_id}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--base-url", default="http://127.0.0.1:8188")
    ap.add_argument("--width", type=int, default=1536)
    ap.add_argument("--height", type=int, default=2720)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--prefix", default="h3_image/shot")
    ap.add_argument("--unet", default="minimax_h3_image_pruned_w4a8.safetensors")
    ap.add_argument("--clip", default="qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors")
    ap.add_argument("--vae", default="minimax_h3_image_vae_fp16.safetensors")
    ap.add_argument("--ref", action="append", default=[], type=Path)
    ap.add_argument("--timeout", type=int, default=420)
    args = ap.parse_args()

    ref_names = [upload_image(args.base_url, p.resolve(strict=True)) for p in args.ref]
    workflow = build_workflow(
        prompt=args.prompt,
        width=args.width,
        height=args.height,
        seed=args.seed,
        prefix=args.prefix,
        unet_name=args.unet,
        clip_name=args.clip,
        vae_name=args.vae,
        ref_names=ref_names,
    )
    t_submit = time.monotonic()
    resp = http_json(
        f"{args.base_url.rstrip('/')}/prompt",
        payload={"prompt": workflow, "client_id": uuid.uuid4().hex},
        timeout=30,
    )
    prompt_id = resp["prompt_id"]
    print(f"Submitted prompt_id={prompt_id} ({args.width}x{args.height}, unet={args.unet})", flush=True)
    elapsed, nbytes = wait_and_download(args.base_url, prompt_id, args.out.resolve(), args.timeout)
    total_sec = time.monotonic() - t_submit
    print(f"Saved {args.out.resolve()} ({nbytes} bytes) in {total_sec:.1f}s (poll={elapsed:.1f}s)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
