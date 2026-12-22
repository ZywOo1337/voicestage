"""本机实验入口。每次使用新目录，测试集和训练进程分开。"""
from collections import Counter
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys
import webbrowser

from catalog import prompts

ROOT = Path(__file__).resolve().parent
MODEL = {"asr": Path("models/asr"), "tts": Path("models/vits-tuned")}
RUNS = Path("runs")


def progress():
    count = Counter()
    for r in prompts():
        if (Path("data/wav")/(r["key"]+".wav")).is_file():
            count[r["kind"], r["split"]] += 1
            count[r["kind"], r["split"], r["style"]] += 1
    for k, label, expected in [("asr", "指令", (168,24,48)), ("tts", "音色", (240,18,18))]:
        status = "已部署" if MODEL[k].exists() else "基础模型"
        display = [f"{n} {count[k,s]}/{total}" for s,n,total in zip(
            ["train","val","test"],["训练","验证","测试"],expected)]
        print(label, "   ".join(display), "  ", status)
    return count


def action(task, *params):
    out = RUNS/(task+"_"+datetime.now().strftime("%Y%m%d_%H%M%S_%f"))
    print("\n本机运行，结果保存到",out,flush=True)
    subprocess.run([sys.executable, "-u", *params, "--out", str(out)], check=True)
    print("完成。结果目录", out.resolve())
    return out


def select_model(kind):
    if kind == "asr":
        choices = list(RUNS.glob("*/v[12]/best"))+list(RUNS.glob("*/best"))
        choices = [p for p in choices if (p/"model.safetensors").is_file() and (p/"config.json").is_file()]
    else:
        choices = [p for p in RUNS.glob("*/best") if (p/"adapter.safetensors").is_file() and (p/"adapter.json").is_file()]
    if not choices:
        raise ValueError("未找到训练结果，请先运行对应训练。")
    choices.sort(key=lambda p:p.stat().st_mtime,reverse=True)
    for i,p in enumerate(choices,1):
        print(i, p)
    index = input("输入候选版本序号，直接回车取消 > ").strip()
    if not index.isdecimal() or not 1<=int(index)<=len(choices):
        return
    source=choices[int(index)-1]
    target=MODEL[kind]
    stamp=datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    staged=target.parent/(target.name+"_new_"+stamp)
    shutil.copytree(source,staged)
    if target.exists():
        backup=target.parent/(target.name+"_old_"+stamp)
        target.rename(backup)
        print("原版本保留在", backup)
    try:
        staged.rename(target)
    except OSError:
        if 'backup' in locals() and not target.exists():
            backup.rename(target)
        raise
    (target/"deployment.txt").write_text(str(source),encoding="utf8")
    print("已部署",source,"。重启声台后查看声音设置。")


def handle(option, count):
    if option=="1":
        if count["asr","train"]!=168 or count["asr","val"]!=24:
            raise ValueError("请先录完指令识别第 1 至 8 轮。")
        out=action("asr", "experiment.py","suite")
        print("推荐版本", (out/"recommended.txt").read_text(encoding="utf8"))
        print("核对 comparison.csv 中的实际表现后，用选项 3 部署。")
    elif option=="2":
        if any(not count["tts",s,t] for s in ("train","val") for t in ("自然","轻快","提醒")):
            raise ValueError("需要三种语气的训练与验证录音。试录至少完成本人音色第 1、21、41、241、247、253 条。")
        if count["tts","train"]<240 or count["tts","val"]<18:
            print("采集尚未完成，本次只能作为试训。")
        n=input("训练轮数 1~30，直接回车使用 5 轮 > ").strip() or "5"
        if not n.isdecimal() or not 1<=int(n)<=30:
            raise ValueError("请输入有效轮数。")
        action("tts","-m","tts.train","--epochs",n)
        print("查看 loss.csv。用选项 4 部署后试听。")
    elif option in ("3","4"):
        select_model("asr" if option=="3" else "tts")
    elif option=="5":
        if not MODEL["asr"].exists() or count["asr","test"]!=48:
            raise ValueError("应先部署微调模型，另录完整的 48 条独立测试。")
        action("asr_test","experiment.py","eval","--split","test","--model",str(MODEL["asr"]))
    elif option in ("6","7"):
        if not MODEL["tts"].exists():
            raise ValueError("应先部署微调音色。")
        split = "val" if option=="6" else "test"
        n = min(count["tts",split,s] for s in ("自然","轻快","提醒"))
        if not n or (split=="test" and n<6):
            raise ValueError("请补齐对应的三种语气录音。")
        out=action("listen_"+split,"-m","tts.listen","--split",split,"--per-style",str(min(n,3 if split=="val" else 6)),
                   "--tuned",str(MODEL["tts"]))
        webbrowser.open((out/"index.html").resolve().as_uri())


def main():
    if Path.cwd()!=ROOT:
        raise SystemExit("请在声台项目目录运行。")
    while True:
        print("\n声台   本机训练与测试\n")
        count=progress()
        print("""
1   识别对照实验（基础模型、清晰微调、加噪微调）
2   个人音色微调
3   选择并部署识别版本
4   选择并部署音色版本
5   识别独立测试（仅在选定模型后使用）
6   验证集盲听
7   测试集盲听（仅在选定模型后使用）
0   退出
""")
        option=input("选择操作 > ").strip()
        if option=="0":
            return
        try:
            handle(option,count)
        except (ValueError, OSError, subprocess.CalledProcessError) as e:
            print("未完成。", e)
        input("\n回车返回菜单 ")


if __name__=="__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\n已退出。")
