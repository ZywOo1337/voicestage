"""录音质检与运行记录。不把录音交给局域网客户端。"""
import csv
import hashlib
import io
import json
import math
import time
import wave
from collections import deque
from pathlib import Path

import numpy as np
from aiohttp import web


def decode(buf):
    try:
        with wave.open(io.BytesIO(buf)) as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16000):
                raise ValueError
            samples = np.frombuffer(wav.readframes(240001), dtype="<i2").astype(np.float32)/32768
            if not 4800 <= len(samples) <= 240000 or len(samples) != wav.getnframes():
                raise ValueError
            return samples
    except (ValueError, wave.Error, EOFError):
        raise web.HTTPBadRequest(text="请录制 0.3 到 15 秒的单声道语音。")


def inspect_audio(x, line=None):
    """20 ms 分帧。这里只判断信号电平和明显缺陷，不声称能判断口误或音质。"""
    frames = x[:len(x)//320*320].reshape(-1, 320)
    db = 10*np.log10(1e-10+np.mean(frames**2, axis=1))
    peak = float(abs(x).max())
    clip = float(np.mean(abs(x) >= .995))
    rms = float(10*np.log10(1e-10+np.mean(x*x)))
    active = np.flatnonzero(db > max(-50, db.max()-30))
    notes = []
    fail = ""
    if peak < .025 or rms < -51 or len(active) < 6 or x.std() < .001:
        fail = "声音太轻或有效片段太短，请检查麦克风后重录。"
    elif clip > .001:
        fail = "录音出现削波，请离麦克风稍远一些再录。"
    elif rms < -33:
        notes.append("音量偏小")
    if not fail and line and line["kind"] == "tts":
        # 与 VITS 训练时的文本长度、裁剪和帧移一致，避免录完才发现无法对齐。
        from vits_data import phones
        indices = np.flatnonzero(abs(x) > max(.003, .025*peak))
        cropped = x[max(0, indices[0]-1600):indices[-1]+1600]
        required = max(32, 2*len(phones(line["text"]))+1)
        if len(cropped)//256 < required:
            fail = "这段太短，合成训练无法对齐，请放慢语速读完整句。"
    if len(active):
        if active[0] < 2 or len(db)-active[-1] < 3:
            notes.append("检查首尾是否完整")
        if max(active[0], len(db)-active[-1]) > 60:
            notes.append("首尾留白较长")
    return dict(duration=round(len(x)/16000, 3), peak_db=round(20*math.log10(max(peak, 1e-5)), 1),
                rms_db=round(rms, 1), notes=notes, fail=fail)


def rows(path):
    if path.exists():
        with path.open(encoding="utf8") as f:
            for line in f:
                try:
                    row = json.loads(line)
                    if isinstance(row, dict):
                        yield row
                except ValueError:
                    continue


def append(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf8") as f:
        print(json.dumps(dict(time=time.time(), **row), ensure_ascii=False), file=f)


def get_collection(root, lines):
    clips = {}
    for r in rows(root/"clips.jsonl"):
        if r.get("key") in lines:
            clips[r["key"]] = r
    saved, issues, modified = {}, {}, {}
    for path in (root/"wav").glob("*.wav"):
        key = path.stem
        if key not in lines:
            continue
        r = clips.get(key, {})
        stat = path.stat()
        saved[key] = round((stat.st_size-44)/32000, 2)
        modified[key] = stat.st_mtime_ns // 1000000
        if r.get("notes"):
            issues[key] = r["notes"]
        if r.get("qa_hold"):
            issues[key] = [r["qa_hold"] + "，已暂缓使用"]
        if r.get("text", lines[key]["text"]) != lines[key]["text"]:
            issues[key] = ["旧录音与当前台词不符，需重录"]
    return dict(saved=saved, issues=issues, modified=modified)


def save_clip(root, line, buf, retake):
    stats = inspect_audio(decode(buf), line)
    if stats["fail"]:
        raise web.HTTPBadRequest(text=stats["fail"])
    key = line["key"]
    digest = hashlib.sha256(buf).hexdigest()
    path = root/"wav"/(key+".wav")
    path.parent.mkdir(exist_ok=True, parents=True)
    if path.exists():
        old = path.read_bytes()
        if old == buf:
            return stats
        if not retake:
            raise web.HTTPConflict(text="已有录音。请刷新后再重录。")
        backup = root/"retakes"
        backup.mkdir(exist_ok=True)
        (backup/f"{key}_{time.time_ns()}.wav").write_bytes(old)
    # 在同一文件系统写临时文件，避免把写到一半的 WAV 当成完成项。
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(buf)
    tmp.replace(path)
    append(root/"clips.jsonl", dict(**line, **stats, sha256=digest))
    return stats


def history(path):
    # 用任务号关联识别、执行、合成、播放，避免把相邻指令的时间错配。
    records = {}
    for item in deque(rows(path), maxlen=6000):
        obj = item.get("playback", item)
        tid = obj.get("task")
        if not tid:
            continue
        if "command" in item or item.get("id") == -1:
            records[tid] = item
        elif tid in records:
            for field in ("first_ms", "total_ms", "voice", "tts_ms", "first_pcm_ms", "pcm_chunks", "lead_ms", "min_buffer_ms", "interrupted"):
                if field in obj:
                    records[tid][field] = obj[field]
    return list(records.values())[::-1]


def table(columns, items, name):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(columns.values())
    for item in items:
        row = []
        for key in columns:
            value = item.get(key)
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                value = "'"+value
            row.append(value)
        writer.writerow(row)
    return web.Response(body=output.getvalue().encode("utf-8-sig"), content_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


def export_history(records):
    fields = dict(stamp="本机时间", task="任务号", source="来源", model="识别模型", branch="降噪分支", raw="识别原文",
                  match="匹配", command="指令", ok="成功", text="反馈", spoken="播报文本", asr_ms="识别毫秒",
                  pad="平板往返毫秒", phone="手机往返毫秒", tts_ms="合成毫秒",first_pcm_ms="首段合成毫秒",pcm_chunks="分段数",lead_ms="首段前导静音毫秒",min_buffer_ms="最小合成余量毫秒",
                  voice="播报方式", first_ms="结束输入至起播毫秒", total_ms="结束输入至播完毫秒",
                  interrupted="播放中断")
    for item in records:
        item["stamp"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(item["time"]))
        for reply in item.get("replies", []):
            item[reply["device"]] = reply["ms"]
    return table(fields, records, "sessions")
