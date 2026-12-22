"""One request per process. No network listener, password storage or automatic retries."""
from pathlib import Path
import sys,base64,io,json,re,subprocess,time,os
from functools import lru_cache
from agent import handle,ARM,ARMS,GESTURES,MOTIONS,QUERIES,FEEDBACK,BOOT_CHECK,BOOT_STEPS

HERE=Path(__file__).resolve().parent
KEYS={"查询机器人状态":"status","查询机器人电量":"battery","挥手问好":"wave",
      "机器人状态":"status","机器人电量":"battery","机器人挥手问好":"wave"}
DRAFTS={"highsix":("抬手比六","看，这是数字六。"),"highv":("抬手剪刀手","耶，拍张照吧！")}
LABELS={op:item[1:] for op,item in {**ARMS,**GESTURES}.items()}
LABELS.update(DRAFTS)
KEYS.update({label:op for op,(label,_) in LABELS.items()})
KEYS.update({"查一下状态":"status","你现在什么状态":"status","你现在是什么状态":"status",
             "查询机器人状况":"status","查一下机器人状态":"status","机器人现在什么状态":"status",
             "现在还有多少电":"battery","还有多少电":"battery","你会什么手势":"gestures",
             "挥手":"wave","挥手问候":"wave","打个招呼":"wave","给大家打个招呼":"wave","挥挥手":"wave","给老师打个招呼":"wave",
             "挥一下手":"wave","打招呼":"wave","向大家挥手":"wave","请挥手问好":"wave",
             "右手点个赞":"like","抬手点个赞":"praise","右手张开":"open","右手比个六":"six",
             "抱个拳":"salute","点个赞":"praise","比个剪刀手":"victory"})
KEYS.update({"查询可用手势":"gestures","右手比6":"six","比六":"six","比6":"six",
             "抱拳":"salute","抱拳问好":"salute","双手抱拳问好":"salute","抱拳致意":"salute","向大家抱拳":"salute","点赞":"praise","给我点个赞":"praise",
             "比个六":"six","比个6":"six","右手剪刀手":"victory","比个耶":"victory",
             "抬手比6":"highsix","抬手比个六":"highsix","抬手比个6":"highsix"})
HOSTS=("kuavo-hand-lower","kuavo-lower-via-upper")

def local_check():
    root=HERE.parent
    ssh=Path(os.environ["SystemRoot"])/"System32/OpenSSH/ssh.exe"
    home=Path.home()/".ssh"
    conf=(home/"config").read_text("utf-8-sig",errors="replace") if (home/"config").is_file() else ""
    checks=[("Windows OpenSSH",ssh.is_file()),("个人音色训练记录",(root/"runs/qwen17/lora01/train.json").is_file()),
            ("离线识别模型",all((root/"models/qa-asr"/fn).is_file() for fn in ["model.int8.onnx","tokens.txt"]))]
    for host in (*HOSTS,"kuavo-upper"):
        match=re.search(r"(?ims)^Host[ \t]+"+re.escape(host)+r"[ \t]*$(.*?)(?=^Host\s|\Z)",conf)
        checks.append(("SSH 配置    "+host,bool(match)))
        if match:
            key=re.search(r"(?im)^\s*IdentityFile[ \t]+(.+)$",match[1])
            checks.append(("    密钥文件存在",bool(key and Path(key[1].strip().strip('"')).expanduser().is_file())))
            if host==HOSTS[1]:
                checks.append(("    经上位机中转",bool(re.search(r"(?im)^\s*ProxyJump\s+kuavo-upper\s*$",match[1]))))
    ok=all(v for k,v in checks)
    report=["本机环境    ·    没有发起网络连接",""]+[("通过    " if v else "待检查    ")+k for k,v in checks]
    report+=["","仅检查本机文件和配置，未验证密钥登录、机器人在线状态或动作。","到现场连接机器人网络后，选择真机路线，再点一次只读检查。"]
    return dict(ok=ok,message="本机准备检查完成。" if ok else "部分本机配置需要检查。",report="\n".join(report))

class Preview:
    names={ARM}
    def status(self):return "launched",True,"stance"
    def battery(self):return [("0",78),("1",76)]
    def motion(self,op,deadline):return True
    def gestures(self):return [k for k,_,_ in GESTURES.values()]

@lru_cache(maxsize=1)
def recognizer():
    import sherpa_onnx as sh
    root=HERE.parent/"models"/"qa-asr"
    return sh.OfflineRecognizer.from_sense_voice(model=str(root/"model.int8.onnx"),
          tokens=str(root/"tokens.txt"),language="zh",use_itn=False,num_threads=4)

def listen(audio):
    import soundfile as sf
    import numpy as np
    x,sr=sf.read(io.BytesIO(base64.b64decode(audio,validate=True)),dtype="float32")
    if sr!=16000 or x.ndim!=1 or not 4800<=len(x)<=240000:
        return ""
    from wake import manual_input
    y=manual_input(x)
    return decode(y) if y is not None else ""

def decode(x):
    asr=recognizer()
    s=asr.create_stream()
    s.accept_waveform(16000,x);asr.decode_stream(s)
    return re.sub(r"[\s。？！、，,.!?]","",s.result.text)

def missing_motion_reply(host,reason,stdout):
    route="直连" if host==HOSTS[0] else "上位机转接"
    if b"VOICE_STAGE_STARTED" in (stdout or b"").splitlines():
        reason="下位机程序已启动，"+reason
    return dict(ok=False,message=route+" · "+reason+"。动作结果未知，请现场核实，勿重复发送。")

def remote(host,op,confirm,address=""):
    # Only override the lower computer's route, never the pinned host identity.
    options=[]
    if address:
        from ipaddress import IPv4Address,IPv4Network
        try:
            ip=IPv4Address(address)
            if host!=HOSTS[0] or not any(ip in IPv4Network(net) for net in ("192.0.2.10/8","192.0.2.10/12","192.0.2.10/16")):
                raise ValueError
        except ValueError:return dict(ok=False,message="请填写下位机在热点中的局域网 IPv4 地址，或留空。")
        options=["-oHostName="+str(ip),"-oHostKeyAlias="+HOSTS[0]]
    if host not in HOSTS or op not in QUERIES+MOTIONS+tuple(FEEDBACK)+BOOT_STEPS+(BOOT_CHECK,) or (op in MOTIONS+BOOT_STEPS and confirm is not True):
        return dict(ok=False,message="主机、操作或确认无效。")
    ssh=Path(os.environ["SystemRoot"])/"System32/OpenSSH/ssh.exe"
    # Only fixed commands on SSH. Neither voice text nor custom shell snippets are forwarded.
    setup="""bash --noprofile --norc -c 'export PATH=/usr/bin:/bin:$PATH
unset PYTHONHOME PYTHONPATH
if ! source /opt/ros/noetic/setup.bash >/dev/null; then export VOICESTAGE_ENV_ERROR=42
elif ! source ~/kuavo-ros-opensource/devel/setup.bash >/dev/null; then export VOICESTAGE_ENV_ERROR=43
fi
export ROS_MASTER_URI=http://127.0.0.1:11311 ROS_IP=127.0.0.1
unset ROS_HOSTNAME
exec /usr/bin/python3 -'"""
    cmd=[str(ssh),"-T","-oBatchMode=yes","-oStrictHostKeyChecking=yes",
         "-oClearAllForwardings=yes","-oConnectTimeout=4","-oConnectionAttempts=1",*options,host,setup]
    data=(HERE/"agent.py").read_text("utf8")+'\nprint("VOICE_STAGE_STARTED",flush=True)\nentry(%r,%.3f)\n'%(op,time.time()+7)
    try:
        res=subprocess.run(cmd,input=data.encode(),capture_output=True,
             creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=19 if op in MOTIONS+BOOT_STEPS else 10)
    except subprocess.TimeoutExpired as exc:
        if op in MOTIONS+BOOT_STEPS:return missing_motion_reply(host,"等待回执超时（19 秒）",exc.stdout)
        return dict(ok=False,offline=op in QUERIES,message="下位机响应超时，请检查网络与 ROS。")
    except OSError:return dict(ok=False,message="未找到 Windows OpenSSH 客户端。")
    if res.returncode==0:
        for line in reversed(res.stdout.decode("utf8","replace").splitlines()):
            if line.startswith("VOICE_STAGE_ROS="):
                try:reply=json.loads(line.partition("=")[2])
                except ValueError:break
                if isinstance(reply,dict) and type(reply.get("ok")) is bool:return reply
                break
        if op in MOTIONS+BOOT_STEPS:return missing_motion_reply(host,"缺少有效的动作回执",res.stdout)
        return dict(ok=False,message="下位机没有返回有效的查询结果。")
    why=res.stderr.decode("utf8","replace").lower()
    msg="SSH 连接失败，请检查机器人网络、主机别名和密钥。"
    if "host key" in why:msg="下位机身份未核实，请在终端确认 SSH 主机指纹。"
    elif "permission denied" in why:msg="SSH 身份验证失败，请检查已有的课程密钥。"
    elif res.returncode==42:msg="下位机未加载 ROS Noetic。"
    elif res.returncode==43:msg="下位机未找到 kuavo-ros-opensource 工作空间。"
    elif op in MOTIONS+BOOT_STEPS:
        reason="远程程序异常退出（代码 %d）"%res.returncode
        if res.returncode==255:
            reason="SSH 会话异常结束"
            if "timed out" in why:reason="SSH 连接超时"
            elif "refused" in why:reason="SSH 连接被拒绝"
            elif "unreachable" in why or "no route" in why:reason="机器人网络不可达"
            elif "reset" in why or "broken pipe" in why:reason="SSH 传输中断"
        return missing_motion_reply(host,reason,getattr(res,"stdout",None))
    elif any(t in why for t in ("timed out","timeout","unreachable","no route","connection refused")):
        return dict(ok=False,offline=True,message="SSH 不可达，请检查机器人网络、热点隔离和地址变化。")
    return dict(ok=False,message=msg)

def run(req):
    if req.get("audio"):
        text=listen(req["audio"])
        return dict(ok=text in KEYS,op=KEYS.get(text,""),text=text)
    op=req["op"]
    if op in BOOT_STEPS or op==BOOT_CHECK:
        if req.get("mode")!="startup" or (op in BOOT_STEPS and
                (req.get("confirm") is not True or req.get("expected")!=("unlaunch" if op=="boot_enable" else "ready_stance"))):
            return dict(ok=False,message="需从启动与站立窗口现场确认")
        return remote(req["host"],op,op in BOOT_STEPS,req.get("address",""))
    if op in FEEDBACK:
        if req.get("mode")!="real":return dict(ok=False,message="预演无真机反馈")
        return remote(req["host"],op,False,req.get("address",""))
    if req.get("mode")=="cue" and op in LABELS:
        return dict(ok=True,spoken=LABELS[op][1])
    if req.get("mode")=="preview" and op in DRAFTS:
        import hashlib
        from raised_preview import ROOT,high_draft
        label,voice=DRAFTS[op]
        try:
            raw=(ROOT/(label+".high.json")).read_bytes()
            draft=json.loads(raw)
            report=json.loads((ROOT/"high-geometry.json").read_bytes())["高位"+label]
            if draft!=high_draft(label) or report["sha256"]!=hashlib.sha256(raw).hexdigest():
                raise ValueError
            if not all((ROOT/("高位"+label)/("%03d.png"%i)).is_file() for i in range(0,631,10)):
                raise ValueError
        except (ValueError,KeyError,IndexError,OSError,TypeError):
            return dict(ok=False,message="本机关键帧草案不可用或内容不匹配。")
        return dict(ok=True,message="预演  ·  "+label+"    抬起右臂 → 展示手型 → 放下右臂。仅供本机预览。",
                    spoken="预演，"+voice,geometry=report,frames=[dict(ms=f["keyframe"]*10,elbow=f["servos"][10],
                    hand=f["servos"][20:26]) for f in draft["frames"]])
    if op in DRAFTS:return dict(ok=False,message="抬臂草案只可本机预演，未连接真机。")
    if op not in QUERIES+MOTIONS:raise ValueError("op")
    if req["mode"]=="preview":
        if op=="inspect":return local_check()
        reply=handle(Preview(),op,1)
        reply["message"]="预演  ·  "+reply["message"]
        if op in MOTIONS:
            kind="手臂动作" if op in ARMS else "仅右手手指"
            reply["message"]="预演  ·  "+LABELS[op][0]+"  /  "+kind+"，未发送真机指令。"
        reply["spoken"]="预演，"+reply["spoken"]
        return reply
    if req["mode"]!="real":raise ValueError("mode")
    host=req["host"]
    reply=remote(host,op,req.get("confirm",False),req.get("address",""))
    if host==HOSTS[0] and op in QUERIES and reply.get("offline") and not req.get("address"):
        host=HOSTS[1]
        reply=remote(host,op,False)
        reply["message"]="直连未响应，已尝试中转。"+reply["message"]
    reply["route"]=host
    return reply

def listener():
    """Mic-only worker. Never accepts a robot operation or opens a connection."""
    import soundfile,numpy
    recognizer()
    def emit(result):
        print("VOICE_STAGE_ASR="+json.dumps(result),flush=True)
    for line in sys.stdin:
        cmd,_,device=line.strip().partition(":")
        if cmd in ("@wake","@command","@confirm"):
            try:
                confirm_op=None
                if cmd=="@confirm":
                    confirm_op,sep,device=device.partition(":")
                    if confirm_op not in MOTIONS or not sep:raise ValueError("invalid confirmation")
                if "--replay" in sys.argv:from wake import replay as capture
                else:from wake import capture
                result=capture(cmd=="@wake",decode,KEYS,emit,int(device) if device else None,confirm_op)
            except Exception as e:
                result=dict(ok=False,phase="error",message="请检查默认麦克风和录音权限。"+str(e)[:130])
            emit(result)
            continue
        try:result=run(dict(audio=line.strip()))
        except Exception:result=dict(ok=False,message="未能解析录音。")
        emit(result)

if __name__=="__main__" and "--listen" in sys.argv:
    listener()
elif __name__=="__main__":
    try:
        request=json.load(sys.stdin)
        if request.get("mode")=="microphones":
            from wake import devices
            print(json.dumps(dict(ok=True,devices=devices())))
        else:print(json.dumps(run(request)))
    except Exception as e:print(json.dumps(dict(ok=False,message="请求未取得有效回执，请核实设备。"+type(e).__name__)))
