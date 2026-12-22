"""汇总同一听测的匿名评分。每名听者应只提供一份完整文件。"""
import argparse
import csv
import json
from statistics import mean
from pathlib import Path

from vits_data import STYLES


def summarize(folder, ratings):
    info = json.loads((folder/"set.json").read_text(encoding="utf8"))
    with (folder/"key.csv").open(encoding="utf-8-sig") as f:
        key = {row["sample"]:row for row in csv.DictReader(f)}
    votes = []
    if not ratings or len({p.resolve() for p in ratings}) != len(ratings):
        raise ValueError("请为每名听者指定一份不同的评分文件")
    for path in ratings:
        payload = json.loads(path.read_text(encoding="utf8"))
        items = payload["entries"]
        if (payload["survey"] != info["survey"] or len(items) != len(key)
                or {r["sample"] for r in items} != set(key)):
            raise ValueError(f"{path} 不属于本次听测或评分不完整")
        for row in items:
            if row["style"] not in STYLES or any(str(row[n]) not in list("12345") for n in ("natural","similar")):
                raise ValueError(f"{path} 评分不合法")
            item = key[row["sample"]]
            votes.append((item["version"], int(row["natural"]), int(row["similar"]), row["style"]==item["style"]))
    result=[]
    for version in ("base","tuned"):
        rows=[v for v in votes if v[0]==version]
        measures=[r for r in key.values() if r["version"]==version]
        result.append(dict(version=version, listeners=len(ratings), clips=len(measures),
                           naturalness=round(mean(r[1] for r in rows),3),
                           similarity=round(mean(r[2] for r in rows),3),
                           style_accuracy=round(mean(r[3] for r in rows),4),
                           mean_ms=round(mean(float(r["ms"]) for r in measures),1),
                           mean_rtf=round(mean(float(r["rtf"]) for r in measures),4)))
    return result


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("folder",type=Path)
    p.add_argument("ratings",type=Path,nargs="+")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    rows=summarize(args.folder,args.ratings)
    for r in rows:print(r)
    if args.out:
        with args.out.open("x",encoding="utf-8-sig",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
