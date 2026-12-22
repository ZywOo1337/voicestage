"""Local authoring only. No SSH, ROS, deployment, or robot commands."""
import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "runs/kuavo/抬臂核对"
PIN = "941768a331f71d58ace216154029e4a2c42a448c60f9cfabfa177c8d76c67824"
# Targets from preset_gestures.json, in r_thumb, r_thumb_aux, ... r_pinky order.
TARGETS = {"抬手比六": [5, 5, 95, 95, 95, 5], "抬手剪刀手": [95, 95, 5, 5, 95, 95]}
HIGH = {"抬手比六": [5, 5, 75, 75, 75, 5], "抬手剪刀手": [95, 95, 5, 5, 95, 95]}

def high_draft(name):
    # Hold the first wave posture instead of oscillating. The resulting
    # offline trajectory is deliberately not an executable action file.
    raw=(ROOT/"打招呼_45.source.json").read_bytes()
    if hashlib.sha256(raw).hexdigest()!="27e65daf818e77ff8c601abde984dc483dd3d50de800648e7985554a0673805a":
        raise ValueError("打招呼原件已变化")
    wave=json.loads(raw)["frames"]
    ticks=[140,230,390,480,630]
    frames=[]
    for n,t in enumerate(ticks):
        v=list(wave[-1 if n==4 else 0]["servos"])
        if n in (1,2):
            v[20:26]=HIGH[name]
        left=0 if n==0 else (ticks[n-1]-t)*.3
        right=0 if n==4 else (ticks[n+1]-t)*.3
        frames.append(dict(keyframe=t,servos=v,attribute={str(i):{"CP":[[left,0],[right,0]]} for i in range(1,29)}))
    return {"previewOnly":True,"frames":frames}

def source():
    raw = (ROOT / "点赞_45.source.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("点赞源文件已变化")
    return json.loads(raw)

def compose(original, target):
    draft = copy.deepcopy(original)
    for frame in draft["frames"][1:3]:
        frame["servos"][20:26] = target
        for i in range(21, 27):
            # Flatten only the right finger tangents. The original thumbs-up
            # curves have slopes at the first hold key that would overshoot.
            for point in frame["attribute"][str(i)]["CP"]:
                point[1] = 0
    validate(original, draft, target)
    return draft

def validate(original, draft, target):
    frames = draft["frames"]
    if [f["keyframe"] for f in frames] != [102, 170, 271, 394] or target not in TARGETS.values():
        raise ValueError("姿态或时间轴不匹配")
    baseline = copy.deepcopy(draft)
    for n, (f, ref) in enumerate(zip(baseline["frames"], original["frames"])):
        if len(f["servos"]) != 28 or f["servos"][20:26] != (target if n in (1, 2) else [0]*6):
            raise ValueError("右手目标或复位值不匹配")
        for i in range(21,27):
            cp = f["attribute"][str(i)]["CP"]
            if any(p[1] != 0 for p in cp):
                raise ValueError("手指曲线未限制在起止位置之间")
            if n in (1, 2):
                f["servos"][i-1] = ref["servos"][i-1]
                for point, old in zip(cp, ref["attribute"][str(i)]["CP"]):
                    point[1] = old[1]
    if baseline != original:
        raise ValueError("检测到右手指形以外的变更")
    for left, right in zip(frames, frames[1:]):
        for i in range(21,27):
            a,b = left["keyframe"],right["keyframe"]
            if not a <= a+left["attribute"][str(i)]["CP"][1][0] <= b+right["attribute"][str(i)]["CP"][0][0] <= b:
                raise ValueError("时间控制点越界")

if __name__ == "__main__":
    original = source()
    for name, target in TARGETS.items():
        draft = compose(original,target)
        path = ROOT / (name+".preview.json")
        path.write_text(json.dumps(draft,ensure_ascii=False,indent=2),encoding="utf8")
        validate(original,json.loads(path.read_bytes()),target)
        print(name,"右手目标",target,"其余 22 通道与原动作相同")
        (ROOT/(name+".high.json")).write_text(json.dumps(high_draft(name),ensure_ascii=False,indent=2),encoding="utf8")
