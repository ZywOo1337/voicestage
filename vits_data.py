"""以模型使用的带调拼音导出中文语料。保留采集时的语气和划分。"""
import argparse
import hashlib
import json
import re
import shutil
from pathlib import Path

from pypinyin import Style, lazy_pinyin

STYLES = ("自然", "轻快", "提醒")

# 小型课堂词表。只在本合成器内处理多音字，避免改写识别模块共享的拼音词典。
SPECIAL = {
    "重置": "chóngzhì", "重录": "chónglù", "设为": "shèwéi", "调低": "tiáodī",
    "调成": "tiáochéng", "长椅": "chángyǐ", "点长": "diǎncháng", "每行": "měiháng",
    "那行": "nàháng", "说得": "shuōde", "离得": "líde", "录得": "lùde", "差得": "chàde",
    "还书": "huánshū", "空着": "kòngzhe", "尽量": "jǐnliàng",
    "中间的行字": "zhōngjiāndehángzì", "设备今天要还": "shèbèijīntiānyàohuán",
    "那只小狗": "nàzhīxiǎogǒu", "讲得": "jiǎngde", "拍得": "pāide",
    "投得": "tóude", "放得": "fàngde",
}
SEGMENTS = re.compile("(" + "|".join(SPECIAL) + ")")


def digits(match):
    n = int(match.group())
    zh = "零一二三四五六七八九"
    if n < 10:
        return zh[n]
    if n < 100:
        return (zh[n // 10] if n >= 20 else "") + "十" + (zh[n % 10] if n % 10 else "")
    return "".join(zh[int(x)] for x in match.group())


def phones(text):
    text = re.sub(r"[0-9]+", digits, text)
    text = re.sub("ipad", "平板", text, flags=re.I)
    text = re.sub("iphone", "手机", text, flags=re.I)
    text = re.sub("wifi", "无线网络", text, flags=re.I)
    # 保留字间声调，避免把标点或终端返回的非汉字字段当成未知音素。
    text = re.sub(r"[^\u4e00-\u9fff]", " ", text)
    result = "".join(
        SPECIAL[chunk] if chunk in SPECIAL else
        "".join(lazy_pinyin(chunk, style=Style.TONE, tone_sandhi=True, errors="ignore"))
        for chunk in SEGMENTS.split(text) if chunk
    )
    result = result.replace("v", "ü")
    if not result:
        raise ValueError("没有可朗读的中文")
    return result


def check_ledger(source, clips):
    """先核验原稿和音频，再应用与该录音绑定的实读标注。重录后只认新记录。"""
    ledger = source / "clips.jsonl"
    if not ledger.is_file():
        return clips
    latest = {}
    for line in ledger.read_text(encoding="utf8").splitlines():
        if line.strip():
            item = json.loads(line)
            latest[item["key"]] = item
    checked = []
    for r in clips:
        path = source / "wav" / (r["key"] + ".wav")
        if not path.exists():
            continue
        prior = latest.get(r["key"], {})
        if any(prior.get(k) != r[k] for k in ("text", "style", "split")):
            raise ValueError(f"{path.name} 与当前录音清单不匹配，请重录")
        if prior.get("sha256") and hashlib.sha256(path.read_bytes()).hexdigest() != prior["sha256"]:
            raise ValueError(f"{path.name} 自采集后被替换，请核对")
        if prior.get("qa_hold"):
            continue
        if prior.get("spoken_text"):
            if not prior.get("sha256") or r["kind"] != "tts":
                raise ValueError(f"{path.name} 的实读标注缺少音频签名或类型不匹配")
            r = dict(r, script_text=r["text"], text=prior["spoken_text"])
        checked.append(r)
    return checked


def prepare(source, out):
    from catalog import prompts
    clips = [r for r in prompts() if r["kind"] == "tts" and (source / (r["key"]+".wav")).exists()]
    if not clips:
        raise SystemExit("尚未采集音色录音")
    clips = check_ledger(source.parent, clips)
    if not clips:
        raise SystemExit("没有通过复核的合成语料")
    for r in clips:
        r["pinyin"] = phones(r["text"])
    out.mkdir(parents=True, exist_ok=False)
    (out / "wav").mkdir()
    for split in ("train", "val", "test"):
        with (out / (split+".jsonl")).open("w", encoding="utf8") as f:
            for r in clips:
                if r["split"] != split:
                    continue
                name = r["key"]+".wav"
                shutil.copyfile(source / name, out / "wav" / name)
                print(json.dumps(r, ensure_ascii=False), file=f)
    print(f"已导出 {len(clips)} 条本地合成语料，目录为 {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path, default=Path("data/wav"))
    p.add_argument("--out", type=Path, default=Path("voice_data"))
    a = p.parse_args()
    prepare(a.source, a.out)
