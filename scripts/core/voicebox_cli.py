"""Generate narration through the installed Voicebox loopback server."""
import argparse
import os
import hashlib
from pathlib import Path
import json
import shutil
import time
import urllib.error
import urllib.request
from uuid import UUID
import wave
from speech_rhythm import assemble, atomic_json, prepare

BASE = os.environ.get("FOREST_VOICEBOX_URL", "http://127.0.0.1:17493").rstrip("/")
PROFILE = Path(os.environ.get("FOREST_VOICEBOX_CONFIG", str(Path(__file__).with_name("voicebox.example.json"))))


def open_request(path, payload=None):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(BASE + path, data=body,
                                     headers={"Content-Type": "application/json; charset=utf-8"})
    # Use the actual loopback listener even on Windows systems with a global proxy.
    return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=20)


def read_json(path, payload=None):
    try:
        with open_request(path, payload) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Voicebox {path} 返回 HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError("Voicebox 本机接口暂时不可达，请核对应用和 CUDA 服务状态。") from error


def export_generation(generation_id, output, timeout, profile_id):
    generation_id = str(UUID(generation_id))
    deadline = time.monotonic() + timeout
    while True:
        record = read_json(f"/history/{generation_id}")
        status = record["status"]
        if status == "completed":
            break
        if status in {"failed", "cancelled", "canceled"}:
            raise RuntimeError(f"Voicebox 任务 {generation_id} 已停止：{record.get('error') or status}")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Voicebox 任务 {generation_id} 仍在处理，使用同一输出路径可继续查询。")
        time.sleep(2)
    if record.get("profile_id") != profile_id:
        raise ValueError(f"任务 {generation_id} 的音色与当前指定档案不一致")
    partial = output.with_suffix(".partial.wav")
    with open_request(f"/audio/{generation_id}") as response, partial.open("wb") as file:
        shutil.copyfileobj(response, file)
    with wave.open(str(partial), "rb") as audio:
        if not audio.getnframes() or not audio.getframerate():
            raise ValueError("Voicebox 导出的 WAV 无音频帧")
    partial.replace(output)
    return record


def generate_single(script, output, timeout, generation_id=None):
    config = json.loads(PROFILE.read_text(encoding="utf-8"))
    if not config.get("profile_id"): raise ValueError("Set your own authorized Voicebox profile_id in --config before synthesis")
    text = script.read_text(encoding="utf-8-sig").strip()
    if not 1 <= len(text) <= 50000:
        raise ValueError("Voicebox 单次接受 1 至 50000 个字符")
    payload = {key: config[key] for key in ("profile_id", "language", "engine", "max_chunk_chars")}
    payload.update(text=text, personality=False, normalize=True)
    state_file = output.with_suffix(".voicebox.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists() and not state_file.exists():
        raise FileExistsError(output)
    if state_file.exists():
        state = json.loads(state_file.read_text(encoding="utf-8"))
        if state["request"] != payload:
            raise ValueError("此输出路径已对应另一份文案或配置，请使用新文件名。")
        if state.get("generation_id"):
            if generation_id and generation_id != state["generation_id"]:
                raise ValueError("指定的任务 ID 与已保存记录不符")
            generation_id = state["generation_id"]
        elif not generation_id:
            raise RuntimeError("上次提交结果待核对，可从 Voicebox 历史取任务 ID 后继续。")
    if generation_id:
        generation_id = str(UUID(generation_id))
        existing = read_json(f"/history/{generation_id}")
        if existing.get("profile_id") != config["profile_id"] or existing.get("text") != text:
            raise ValueError("既有任务的音色或文案与当前请求不符")
    if not state_file.exists():
        if not generation_id:
            read_json("/health")
        with state_file.open("x", encoding="utf-8") as file:
            json.dump({"request": payload, "generation_id": generation_id}, file, ensure_ascii=False)
    if not generation_id:
        read = read_json("/generate", payload)
        generation_id = str(UUID(read["id"]))
    pending_state = state_file.with_suffix(".pending.json")
    pending_state.write_text(json.dumps({"request": payload, "generation_id": generation_id},
                                        ensure_ascii=False, indent=2), encoding="utf-8")
    pending_state.replace(state_file)
    record = export_generation(generation_id, output, timeout, config["profile_id"])
    return dict(engine="Voicebox local", profile=config["profile"], profile_id=config["profile_id"],
                model=record.get("engine"), generation_id=generation_id,
                duration_seconds=record.get("duration"), file=output.name)


def speech_for_units(output, units):
    """Apply explicit pronunciation spellings only to the text sent to synthesis."""
    source = output.with_suffix(".pronunciations.json")
    spoken = {str(unit["index"]): unit["text"] for unit in units}
    if not source.exists():
        return spoken
    changes = json.loads(source.read_text(encoding="utf-8-sig"))
    for index, entries in changes.items():
        if index not in spoken:
            raise ValueError(f"读音修正引用了未知段落：{index}")
        for entry in entries:
            written, phonetic = entry["source"], entry["spoken"]
            if not written.strip() or not phonetic.strip() or spoken[index].count(written) != 1:
                raise ValueError(f"第 {index} 段的替换词须明确定位。可附上相邻文字区分同字。")
            spoken[index] = spoken[index].replace(written, phonetic, 1)
    return spoken


def generate(script, output, timeout, generation_id=None):
    if generation_id or output.with_suffix(".voicebox.json").exists():
        if output.with_suffix(".pronunciations.json").exists():
            raise ValueError("这份文件使用旧的整稿任务。请为分段补录指定新的 WAV 文件名。")
        return generate_single(script, output, timeout, generation_id)
    if output.exists() and not output.with_suffix(".rhythm.json").exists():
        raise FileExistsError(output)
    config = json.loads(PROFILE.read_text(encoding="utf-8"))
    text = script.read_text(encoding="utf-8-sig").strip()
    if not 1 <= len(text) <= 50000:
        raise ValueError("Voicebox 单次文案接受 1 至 50000 个字符")
    plan = prepare(text, output, config)
    spoken = speech_for_units(output, plan["units"])
    phrase_dir = output.with_suffix(".phrases")
    phrase_dir.mkdir(exist_ok=True)
    deadline = time.monotonic() + timeout
    parts = []
    corrections = []
    for unit in plan["units"]:
        index = unit["index"]
        synthesis_text = spoken[str(index)]
        corrected = synthesis_text != unit["text"]
        stem = f"{index:03d}"
        if corrected:
            digest = hashlib.sha256(synthesis_text.encode("utf-8")).hexdigest()[:12]
            stem += f"-pron-{digest}"
        phrase = phrase_dir / (stem + ".txt")
        wav = phrase.with_suffix(".wav")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("配音仍未完成，用同一输出路径可继续。")
        phrase.write_text(synthesis_text, encoding="utf-8")
        take = generate_single(phrase, wav, timeout=remaining)
        if take["profile_id"] != config["profile_id"]:
            raise ValueError("合成期间 Voicebox 默认音色发生变化，无法拼接为同一音色。")
        parts.append((unit, wav, take["generation_id"]))
        if corrected:
            corrections.append(dict(index=index, original=unit["text"], spoken=synthesis_text,
                                    generation_id=take["generation_id"], profile_id=take["profile_id"]))
    seconds = assemble(parts, output)
    audit = output.with_suffix(".pronunciations-applied.json")
    if corrections or audit.exists():
        atomic_json(audit, corrections)
    return dict(engine="Voicebox local", profile=config["profile"], profile_id=config["profile_id"],
                model=config["engine"], duration_seconds=seconds, file=output.name,
                rhythm_plan=output.with_suffix(".rhythm.json").name, units=len(parts),
                pronunciation_corrections=len(corrections))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("script", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--generation-id", help="继续已提交且与文案、音色一致的任务")
    parser.add_argument("--plan-only", action="store_true", help="先查看分句和节奏，暂不合成")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".wav":
        parser.error("output 必须使用 .wav 后缀")
    if args.timeout <= 0:
        parser.error("--timeout 必须为正数")
    if args.plan_only:
        if args.generation_id:
            parser.error("--plan-only 与 --generation-id 不能同时使用")
        config = json.loads(PROFILE.read_text(encoding="utf-8"))
        text = args.script.read_text(encoding="utf-8-sig").strip()
        result = prepare(text, args.output.resolve(), config)
    else:
        result = generate(args.script.resolve(), args.output.resolve(), args.timeout, args.generation_id)
    print(json.dumps(result, ensure_ascii=False))

