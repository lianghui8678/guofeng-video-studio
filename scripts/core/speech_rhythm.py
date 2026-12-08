"""Plan Mandarin narration and join synthesized phrases with measured pauses."""
import json
from pathlib import Path
import re
import subprocess
from uuid import uuid4
import wave

BREAKS = re.compile(r'(?:\r?\n)+|[，,、；;：:。｡！？!?…⋯—.]+[”’」』》）】)"\']*')
PAUSE = {
    "、": 90, "，": 170, ",": 170, "；": 270, ";": 270, "：": 250, ":": 250,
    "。": 340, "｡": 340, ".": 340, "！": 370, "!": 370, "？": 415, "?": 415,
    "…": 520, "⋯": 520, "—": 320,
}
SOFT = {"、", "，", ","}
RATE = {"提问": .96, "转折": .96, "强调": .93, "举例": 1.04, "陈述": 1.0}
MARKERS = (
    ("转折", ("但是", "不过", "然而", "可是", "可真正", "其实", "问题在于")),
    ("强调", ("记住", "最重要", "关键是", "真正的", "最后一句", "别忘了")),
    ("举例", ("比如", "例如", "举个例子")),
)


def pause_for(mark):
    if "\n" in mark:
        return 590 if mark.count("\n") > 1 else 440
    return max((PAUSE.get(c, 0) for c in mark), default=0)


def punctuated_clauses(text):
    """Preserve each original span, including paired punctuation and whitespace."""
    clauses = []
    start = 0
    for match in BREAKS.finditer(text):
        mark = match.group()
        left = text[match.start() - 1:match.start()]
        right = text[match.end():match.end() + 1]
        if mark in {".", ",", ":"} and left and right and left.isascii() and right.isascii():
            if (left.isdigit() and right.isdigit()) or (mark == "." and left.isalnum() and right.isalnum()):
                continue
        span = text[start:match.end()]
        if re.search(r"\w", span):
            clauses.append({"text": span, "boundary": mark, "pause_ms": pause_for(mark)})
        elif clauses:
            last = clauses[-1]
            last["text"] += span
            last["boundary"] += mark
            last["pause_ms"] = max(last["pause_ms"], pause_for(mark))
        else:
            continue
        start = match.end()
    tail = text[start:]
    if re.search(r"\w", tail):
        clauses.append({"text": tail, "boundary": "", "pause_ms": 260})
    elif tail and clauses:
        clauses[-1]["text"] += tail
    if not clauses or not any(re.search(r"\w", clause["text"]) for clause in clauses):
        raise ValueError("文案没有可朗读的文字")
    assert "".join(clause["text"] for clause in clauses) == text
    return clauses


def classify(text, delimiter):
    if "？" in delimiter or "?" in delimiter:
        return "提问"
    for style, prefixes in MARKERS:
        if text.strip(" \t\n“‘「『").startswith(prefixes):
            return style
    return "陈述"


def make_plan(text, overrides):
    clauses = punctuated_clauses(text)
    units = []
    pending = ""
    first = 0
    for i, clause in enumerate(clauses):
        pending += clause["text"]
        boundary = clause["boundary"]
        # Link fragments such as “比如，” to their phrase and keep list intonation.
        short = len(re.findall(r"\w", pending)) <= 6
        if i + 1 < len(clauses) and (boundary == "、" or (boundary in SOFT and short)) and len(pending) < 70:
            continue
        delivery = classify(pending, boundary)
        pause = clause["pause_ms"] + (65 if delivery == "转折" else 35 if delivery == "强调" else 0)
        units.append(dict(index=len(units) + 1, first_clause=first + 1, last_clause=i + 1,
                          text=pending.strip(), delivery=delivery, pace=RATE[delivery], pause_ms=pause))
        first = i + 1
        pending = ""
    for key, settings in overrides.items():
        index = int(key)
        if not 1 <= index <= len(units) or set(settings) - {"pace", "pause_ms"}:
            raise ValueError(f"无效的节奏覆盖条目：{key}")
        units[index - 1].update(settings)
    for item in units:
        if not .85 <= item["pace"] <= 1.15 or not 0 <= item["pause_ms"] <= 1500:
            raise ValueError(f"第 {item['index']} 段的语速或停顿超出范围")
    return dict(revision=1, clauses=clauses, units=units)


def atomic_json(path, value):
    temporary = path.with_name(f".{path.name}.{uuid4().hex}")
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def prepare(text, output, profile):
    override_file = output.with_suffix(".rhythm-overrides.json")
    overrides = json.loads(override_file.read_text(encoding="utf-8-sig")) if override_file.exists() else {}
    plan = make_plan(text, overrides)
    plan["voice"] = profile
    destination = output.with_suffix(".rhythm.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and json.loads(destination.read_text(encoding="utf-8")) != plan:
        if output.exists() or output.with_suffix(".phrases").exists():
            raise ValueError("此输出路径已对应另一份文案或节奏，请为新版本换一个文件名。")
    atomic_json(destination, plan)
    return plan


def assemble(parts, output):
    rate = 24000
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}.wav")
    timing = []
    cursor = 0
    trim = ("silenceremove=start_periods=1:start_duration=0.018:start_threshold=-56dB:"
            "start_silence=0.020:detection=peak:window=0.012")
    try:
        with wave.open(str(temporary), "wb") as result:
            result.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            for unit, wav, generation in parts:
                filters = f"{trim},areverse,{trim},areverse,atempo={unit['pace']:.4f}"
                pcm = subprocess.check_output([
                    "ffmpeg", "-nostdin", "-v", "error", "-i", str(wav), "-af", filters,
                    "-ar", str(rate), "-ac", "1", "-f", "s16le", "pipe:1",
                ])
                if len(pcm) < 2 * rate * .04:
                    raise ValueError(f"第 {unit['index']} 段未检测到有效声音")
                result.writeframesraw(pcm)
                end = cursor + len(pcm) // 2
                silence = round(rate * unit["pause_ms"] / 1000)
                result.writeframesraw(bytes(2 * silence))
                timing.append(dict(index=unit["index"], generation_id=generation, start=cursor / rate,
                                   end=end / rate, pause_ms=1000 * silence / rate))
                cursor = end + silence
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    atomic_json(output.with_suffix(".rhythm-timing.json"), timing)
    return cursor / rate

