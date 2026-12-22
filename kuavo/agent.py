"""Read-only ROS 1 probes, plus desktop-confirmed presets.

This file is streamed over SSH. Importing it neither connects to ROS nor moves a joint.
"""
import json
import hashlib
import math
import os
import time
from pathlib import Path

LAUNCH = "/websocket_sdk_srv/get_robot_launch_status"
GAIT = "/humanoid_get_current_gait_name"
ARM = "/execute_arm_action"
ARM_V49 = "humanoid_plan_arm_trajectory/ExecuteArmAction"
ARM_SCHEMA = "a29ecc17b1498502f1af3d6bb5a90a24"
LIST, EXEC, BUSY = "/gesture/list", "/gesture/execute", "/gesture/execute_state"
GESTURES = {
    "like": ("thumbs-up", "右手点赞", "给你点个赞！"),
    "open": ("palm-open", "张开右手", "这是五指张开的手势。"),
    "fist": ("fist", "右手握拳", "这是握拳的手势。"),
    "six": ("shaka-sign", "右手比六", "看，这是数字六。"),
    "victory": ("two-finger-spread-opposed", "剪刀手", "耶，拍张照吧！"),
}
ARMS = {
    "wave": ("打招呼_45", "挥手问好", "大家好，很高兴见到你们！"),
    "salute": ("抱拳_45", "双手抱拳", "各位老师，请多指教！"),
    "praise": ("点赞_45", "抬手点赞", "做得漂亮，给你点赞！"),
}
MOTIONS = (*ARMS, *GESTURES)
QUERIES = ("status","battery","gestures","inspect")
FEEDBACK = {"verify_"+op:op for op in (*ARMS,"six","victory","open")}
LOCAL_WAVE = "打招呼_45"
LOCAL_WAVE_SHA256 = "27e65daf818e77ff8c601abde984dc483dd3d50de800648e7985554a0673805a"
ARM_FILES = {
    "抱拳_45": (4144,"f3dab1dbe9a32997aabf8b398b1a040a1d55540cd30deaa5a0745ac80f0567bb"),
    "点赞_45": (8562,"941768a331f71d58ace216154029e4a2c42a448c60f9cfabfa177c8d76c67824"),
}
LABELS = {"launched":"控制器已启动", "unlaunch":"控制器未启动", "initing":"正在初始化",
          "calibrate":"校准阶段，请现场核验", "ready_stance":"等待站立", "ready_to_stand":"等待站立", "ready_to_squat":"等待准备"}
class Blocked(Exception):
    pass

def inventory(folder):
    """Only list filenames. A .tact file is not permission to play it."""
    if not folder.is_dir():return "未找到动作目录"
    files=sorted(p.name for p in folder.glob("*.tact") if not p.is_symlink() and p.is_file())
    if not files:return "目录内没有 .tact 文件"
    return "共 %d 个\n"%len(files)+"、".join(files[:120])+("（仅显示前 120 个）" if len(files)>120 else "")

def check_local_arm(version,name):
    # The v49 service accepts v45 files. Pin only the exact inspected copy.
    if str(version) != "49":
        raise Blocked("运行版本与本次核对的 v49 不符")
    size,digest=(12682,LOCAL_WAVE_SHA256) if name==LOCAL_WAVE else ARM_FILES[name]
    path=Path.home()/".config/lejuconfig/action_files"/(name+".tact")
    try:
        if (not path.is_symlink() and path.is_file() and path.stat().st_size==size
                and hashlib.sha256(path.read_bytes()).hexdigest()==digest):
            return
    except OSError:
        pass
    raise Blocked("动作文件缺失或内容已变化，需重新核对")

CHECKED_PRESETS = (*ARMS,"six","victory")

def verify_samples(rows,hands):
    """Check stationary feedback. The controller supplies gait via require_stance."""
    if len(rows)<30 or rows[-1][0]-rows[0][0]<.32 or not hands:
        raise Blocked("关节或手指反馈不足，未发动作")
    if len(hands)!=12 or any(not math.isfinite(v) or abs(v)>12 for v in hands):
        raise Blocked("请先确认双手已张开，未发动作")
    for _,j,q,g in rows:
        if len(j)!=28 or not all(math.isfinite(x) for x in (*j,*q,*g)):
            raise Blocked("关节反馈异常，未发动作")
        check_neutral_arms(j)
        if (max(abs(math.degrees(v)) for v in j[12:])>=32
                or abs(sum(x*x for x in q)-1)>=.02 or math.hypot(*q[:2])>=.06
                or max(map(abs,g))>=.2):
            raise Blocked("当前姿态与现场核验的起始姿态不符")
    if any(math.degrees(max(c)-min(c))>=2 for c in zip(*(r[1] for r in rows))):
        raise Blocked("机器人尚未静止，未发动作")

def check_neutral_arms(angles):
    for side in (12,19):
        neutral=(9,0,0,-23,0,0,0)
        if any(abs(math.degrees(angles[side+i])-value)>10 for i,value in enumerate(neutral)):
            raise Blocked("手臂尚未回到已核验的自然姿态")

def match_feedback(op,angles,hand):
    if len(angles)!=28 or len(hand)!=12 or not all(math.isfinite(v) for v in (*angles,*hand)):
        raise Blocked("关节或灵巧手读数不完整")
    check_neutral_arms(angles)
    target={"six":(5,5,95,95,95,5),"victory":(95,95,5,5,95,95)}.get(op,(5,)*6)
    if max(abs(v) for v in hand[:6])>12 or any(abs(v-t)>12 for v,t in zip(hand[6:],target)):
        raise Blocked("手指反馈与预期不符，请核对现场")
    return "双臂已放下，右手指形与预设匹配。" if op in ("six","victory") else "双臂已放下，双手已张开。"

def inspect_robot():
    import shutil,sys
    result=["下位机 SSH 已连接","系统 Python  %s.%s"%sys.version_info[:2],
            "主分区剩余  %.1f GB"%(shutil.disk_usage("/").free/1e9),
            "\n手臂动作目录",inventory(Path.home()/".config/lejuconfig/action_files")]
    try:
        ros=ROS()
        version=ros.r.get_param("/robot_version",None)
        result.append("ROS 运行配置版本  "+str(version))
        for name,label,_ in ARMS.values():
            try:
                check_local_arm(version,name)
                result.append(label+"    "+name+"    与现场文件一致")
            except Blocked as exc:
                result.append(name+"  "+str(exc))
        result+=["\nROS 1 运行环境","真机标志  "+str(ros.r.get_param("/real",None)),
                 "仿真时钟  "+str(ros.r.get_param("/use_sim_time",False))]
        result.append("末端配置  "+str(ros.r.get_param("/end_effector_type",None)))
        for name in (LAUNCH,GAIT,ARM,LIST,EXEC,BUSY):
            result.append(name+"    "+(str(ros.services.get_service_type(name)) if name in ros.names else "未注册"))
        other=[n for n in sorted(ros.names) if n not in (ARM,LIST,EXEC,BUSY) and
               any(k in n.lower() for k in ("arm_action","arm_traj","gesture","tact","preset_action"))]
        if other:result+=["其他动作相关服务（仅列名称）"]+other[:40]
        snapshot={}
        try:
            status=handle(ros,"status")
            snapshot={k:status[k] for k in ("state","hardware","gait")}
            result.insert(1,status["message"])
        except Exception:result.insert(1,"状态读取不完整，请核对控制器进程及消息包。")
        result+=["\n电池接口"]
        bat=[n+"    "+t for n,t in ros.r.get_published_topics() if "battery" in t.lower() or any(k in n.lower() for k in ("bms","battery","/bat","power_board"))]
        bat.extend(n for n in sorted(ros.names) if "battery" in n.lower())
        result.extend(bat or ["未发现对应话题或服务，电量未知。"])
        result.append("\n灵巧手手势（手指动作，独立于手臂）")
        if LIST in ros.names:
            try:
                found=ros.gestures()
                result.append("、".join(found[:100]) or "列表为空")
                for key,label,_ in GESTURES.values():
                    result.append(label+"    "+key+("    名称匹配" if found.count(key)==1 else "    未唯一匹配"))
            except Exception:result.append("手势列表读取失败，可能是消息版本不同。")
        else:result.append("未发现手势列表服务")
        return dict(ok=bool(snapshot),message=result[1],report="\n".join(result),**snapshot)
    except Blocked as e:
        result.append("\n"+str(e))
        return dict(ok=False,message="SSH 已连接，ROS 检查不完整。",report="\n".join(result))
    except Exception as e:
        result.append("\nROS 1 检查未完成，请核对下位机工作空间与本地 ROS Master。"+type(e).__name__)
        return dict(ok=False,message="SSH 已连接，ROS 检查不完整。",report="\n".join(result))

def percent(value, fraction=False):
    if type(value) not in (float,int) or not math.isfinite(value):
        raise Blocked("电量数据无效")
    if not 0 <= value <= (1 if fraction else 100):
        raise Blocked("电量超出范围")
    return int(round(value*100 if fraction else value))

BOOT_CHECK="boot_check"
BOOT_STEPS=("boot_enable","boot_stand")
START="/websocket_sdk_srv/start_robot"
STAND="/humanoid_controller/real_initial_start"
REAL_STATUS="/humanoid_controller/real_launch_status"
TRIGGER="std_srvs/Trigger"

def boot_snapshot(launch,ready,gait):
    out=dict(ok=True,phase=launch,state=LABELS.get(launch,"状态未知"),
             hardware="硬件就绪" if ready else "未就绪",gait="原地站立" if gait=="stance" else (gait or "—"),
             step="",standing=False)
    if launch=="unlaunch" and not ready and not gait:
        out.update(step="boot_enable",message="控制器未启动")
    elif launch=="initing" and not ready:
        out.update(message="初始化中，等待缩腿")
    elif launch=="ready_stance" and not ready and gait=="stance":
        out.update(step="boot_stand",message="等待现场核对缩腿和吊架位置")
    elif launch=="launched" and ready and gait=="stance":
        out.update(standing=True,message="站立信号已就绪，请现场核对双脚和姿态")
    elif launch in ("ready_stance","launched") and gait in ("","stance"):
        # Status, hardware and gait are sampled separately during the transition.
        out.update(ok=False,transition=True,message="等待硬件与步态信号同步")
    elif launch=="calibrate":
        out.update(ok=False,message="处于校准阶段，请现场负责人核查")
    else:
        out.update(ok=False,message="控制器、硬件或步态未满足条件，仅可刷新状态")
    return out

def boot_read(ros):
    launch,ready,gait=ros.status()
    out=boot_snapshot(launch,ready,gait)
    version=ros.r.get_param("/robot_version",None)
    real=ros.r.get_param("/real",None)
    # During initialization ROS parameters may still be loading. This state
    # never exposes a command and can only be polled.
    if (launch=="initing" and not ready) or out.get("transition"):return out
    # The real controller may only publish /real after its SDK launcher starts.
    if str(version)!="49" or ros.r.get_param("/use_sim_time",False) or not (
            real is True or (launch=="unlaunch" and real is None)):
        raise Blocked("未核实 v49 运行环境，禁止启动或站立")
    hw=ros.r.get_param("/hardware/is_ready",None)
    if not (launch=="unlaunch" and hw is None) and not (type(hw) in (int,bool) and hw==int(ready)):
        raise Blocked("硬件标志不明确或正在变化，请重新读取")
    if out["step"]=="boot_enable":
        if any(key in ros.names for key in (GAIT,ARM,REAL_STATUS,STAND)):
            raise Blocked("检测到控制器服务仍在运行，请现场核查")
        if ros.services.get_service_node(LAUNCH)!="/websocket_sdk_start_node" or ros.services.get_service_node(START)!="/websocket_sdk_start_node":
            raise Blocked("启动服务来源与已核验的 SDK 不符")
        ros.service(START,TRIGGER)
    if out["step"]=="boot_stand":
        node=ros.services.get_service_node(STAND)
        if not node or node!=ros.services.get_service_node(REAL_STATUS):
            raise Blocked("站立接口与底层状态服务来源不一致")
        ros.service(STAND,TRIGGER)
        actual=ros.service(REAL_STATUS,TRIGGER)()
        if actual.success is not True or actual.message.strip()!="ready_stance":
            raise Blocked("底层尚未确认准备姿态")
    return out

def check_quiet_joints(rows):
    # Detect movement or stale feedback. Suspension and actual posture are checked on site.
    if len(rows)<30 or not .32<=rows[-1][0]-rows[0][0]<=1.0:
        raise Blocked("关节反馈不足，未请求站立")
    for i,(stamp,joints) in enumerate(rows):
        if (len(joints)!=28 or not all(math.isfinite(v) for v in (stamp,*joints))
                or (i and stamp<=rows[i-1][0])):
            raise Blocked("关节反馈无效，未请求站立")
    if any(math.degrees(max(axis)-min(axis))>=2 for axis in zip(*(r[1] for r in rows))):
        raise Blocked("关节仍在运动，未请求站立")

def boot_request(ros,op,deadline):
    if op==BOOT_CHECK:return boot_read(ros)
    if op not in BOOT_STEPS or not 0<deadline-time.time()<=8:
        raise Blocked("启动请求无效或已过期")
    import fcntl
    path=os.path.expanduser("~/.voicestage_wave.lock")
    fd=os.open(path,os.O_RDWR|os.O_CREAT|getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"r+") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise Blocked("已有控制请求正在执行")
        last=lock.read(64).strip()
        if last and not deadline>float(last):raise Blocked("重复请求，未发送")
        if boot_read(ros)["step"]!=op:raise Blocked("当前状态不允许本次操作")
        if op=="boot_stand":ros.check_still()
        call=ros.service(START if op=="boot_enable" else STAND,TRIGGER)
        if boot_read(ros)["step"]!=op:raise Blocked("现场状态已变化，未发送")
        lock.seek(0)
        lock.write(str(deadline))
        lock.truncate()
        lock.flush()
        os.fsync(lock.fileno())
        if not 0<deadline-time.time()<=8:raise Blocked("请求过期，未发送")
        try:accepted=call().success is True
        except Exception:return dict(ok=False,uncertain=True,message="服务结果未知，请现场核实，勿重复发送")
        if not accepted:return dict(ok=False,uncertain=True,message="服务未返回成功，请现场核实，勿重复发送")
        return dict(ok=True,accepted=True,message="控制器已受理，等待状态更新")

class ROS:
    def __init__(self):
        import socket
        error=os.environ.get("VOICESTAGE_ENV_ERROR")
        if error=="42":raise Blocked("下位机未加载 ROS Noetic。")
        if error=="43":raise Blocked("下位机未找到 kuavo-ros-opensource 工作空间。")
        # init_node can otherwise wait indefinitely for a missing ROS master.
        try:
            with socket.create_connection(("127.0.0.1",11311),timeout=1):pass
        except OSError:raise Blocked("下位机本地 ROS Master 未响应，无法查询实时状态。")
        import rospy, rosservice
        self.r, self.services = rospy, rosservice
        rospy.init_node("voicestage_query",anonymous=True,disable_signals=True,disable_rosout=True)
        self.names = set(rosservice.get_service_list())

    def service(self,name,typ):
        if name not in self.names:
            raise Blocked("未找到服务 "+name)
        cls=self.services.get_service_class_by_name(name)
        if cls is None or cls._type!=typ:
            raise Blocked("接口类型不匹配 "+name)
        return self.r.ServiceProxy(name,cls)

    def status(self):
        rep=self.service(LAUNCH,"std_srvs/Trigger")()
        launch=rep.message.strip() if rep.success else "unknown"
        hw=self.r.get_param("/hardware/is_ready",None)
        ready=type(hw) in (bool,int) and hw==1
        gait=""
        if GAIT in self.names:
            g=self.service(GAIT,"kuavo_msgs/getCurrentGaitName")()
            if g.success:gait=g.gait_name.strip()
        return launch,ready,gait

    def check_still(self):
        from kuavo_msgs.msg import sensorsData
        rows=[]
        def collect(m):rows.append((m.sensor_time.to_sec(),tuple(m.joint_data.joint_q)))
        sub=self.r.Subscriber("/sensors_data_raw",sensorsData,collect,queue_size=5)
        try:
            # Allow the subscription to connect before measuring the full window.
            end=time.monotonic()+1.25
            while not rows and time.monotonic()<end:time.sleep(.02)
            if rows:time.sleep(.55)
        finally:sub.unregister()
        check_quiet_joints(list(rows))

    def battery(self):
        # Names vary with software version. Select by ROS message type, not voltage.
        import roslib.message
        for typ in ("kuavo_msgs/BatteryInfo","sensor_msgs/BatteryState"):
            topics=[n for n,t in self.r.get_published_topics() if t==typ]
            if not topics:continue
            cls=roslib.message.get_message_class(typ)
            if cls is None:continue
            vals={}
            for name in sorted(topics)[:2]:
                try:msg=self.r.wait_for_message(name,cls,timeout=1.6)
                except self.r.ROSException:continue
                if typ=="sensor_msgs/BatteryState" and not msg.present:continue
                stamp=msg.header.stamp if hasattr(msg,"header") else msg.timestamp
                if stamp.to_sec() and abs((self.r.Time.now()-stamp).to_sec())>6:continue
                if typ=="sensor_msgs/BatteryState":
                    vals[name]=percent(msg.percentage,True)
                else:
                    vals[str(msg.battery_id)]=percent(msg.percentage)
            if vals:return sorted(vals.items())
        for name in sorted(self.names):
            if "battery" not in name.lower() or self.services.get_service_type(name)!="kuavo_msgs/GetBatteryInfo":
                continue
            get=self.service(name,"kuavo_msgs/GetBatteryInfo")
            vals=[]
            for idx in (0,1):
                msg=get(idx)
                if msg.success and msg.battery_id==idx:vals.append((str(idx),percent(msg.percentage)))
            if vals:return vals
        raise Blocked("未读到有效电量，请核对本机电池话题或服务")

    def gestures(self):
        res=self.service(LIST,"kuavo_msgs/gestureList")()
        if not res.success:raise Blocked("未取得灵巧手手势列表")
        return [x.gesture_name for x in res.gesture_infos]

    def right_hand(self,op):
        name=GESTURES[op][0]
        if self.r.get_param("/end_effector_type","")!="qiangnao":
            raise Blocked("未核实灵巧手型号，未发送手势")
        if self.gestures().count(name)!=1:
            raise Blocked("手势清单未唯一匹配 "+name)
        send=self.service(EXEC,"kuavo_msgs/gestureExecute")
        busy=self.service(BUSY,"kuavo_msgs/gestureExecuteState")
        from kuavo_msgs.msg import gestureTask
        task=gestureTask(gesture_name=name,hand_side=1)
        if busy().is_executing is not False:raise Blocked("灵巧手忙，未发送手势")
        return lambda:send(gestures=[task])

    def arm_service(self,name):
        if name!=LOCAL_WAVE and name not in ARM_FILES:
            raise Blocked("未知的预置手臂动作")
        check_local_arm(self.r.get_param("/robot_version",None),name)
        if name in ARM_FILES and self.r.get_param("/end_effector_type","")!="qiangnao":
            raise Blocked("本动作要求已核对的灵巧手配置")
        if ARM not in self.names or self.services.get_service_node(ARM)!="/autostart_arm_trajectory_bezier_demo":
            raise Blocked("本机手臂动作服务未就绪或来源已改变")
        cls=self.services.get_service_class_by_name(ARM)
        if cls is None or cls._type!=ARM_V49 or cls._md5sum!=ARM_SCHEMA:
            raise Blocked("本机手臂动作接口与现场核对结果不符")
        mode=self.service("/humanoid_get_arm_ctrl_mode","kuavo_msgs/changeArmCtrlMode")()
        if not mode.result or mode.mode!=1:
            raise Blocked("手臂未处于自然摆臂模式")
        if self.service(BUSY,"kuavo_msgs/gestureExecuteState")().is_executing is not False:
            raise Blocked("灵巧手忙，未发送手臂动作")
        return self.service(ARM,ARM_V49)

    def v49_feedback(self):
        from kuavo_msgs.msg import sensorsData
        from sensor_msgs.msg import JointState
        from diagnostic_msgs.msg import DiagnosticArray
        from humanoid_plan_arm_trajectory.msg import RobotActionState
        rows,events=[],[]
        def sample(m):
            q=m.imu_data.quat
            g=m.imu_data.gyro
            rows.append((m.sensor_time.to_sec(),tuple(m.joint_data.joint_q),(q.x,q.y,q.z,q.w),(g.x,g.y,g.z)))
        subs=[]
        try:
            subs.append(self.r.Subscriber("/robot_action_state",RobotActionState,lambda m:events.append(m.state),queue_size=10))
            subs.append(self.r.Subscriber("/sensors_data_raw",sensorsData,sample,queue_size=5))
            diag=self.r.wait_for_message("/diagnostics",DiagnosticArray,timeout=2)
            if not diag.status or any(d.level and not (d.level==1 and d.name=="ekf_se: Filter diagnostic updater"
                    and [v.key for v in d.values]==["odom0_pose_covariance"]) for d in diag.status):
                raise Blocked("诊断状态已变化，请现场核验")
            time.sleep(.45)
            hand=self.r.wait_for_message("/dexhand/state",JointState,timeout=.65)
            if events:raise Blocked("手臂动作状态正在变化")
            verify_samples(list(rows),tuple(hand.position))
        except self.r.ROSException:
            raise Blocked("现场反馈超时，未发动作")
        finally:
            for sub in subs:sub.unregister()

    def check_after(self,op):
        from kuavo_msgs.msg import sensorsData
        from sensor_msgs.msg import JointState
        if (self.r.get_param("/real",False) is not True or self.r.get_param("/use_sim_time",False)
                or str(self.r.get_param("/robot_version",""))!="49"):
            raise Blocked("无法核实 v49 真机状态")
        mode=self.service("/humanoid_get_arm_ctrl_mode","kuavo_msgs/changeArmCtrlMode")()
        if not mode.result or mode.mode!=1 or self.service(BUSY,"kuavo_msgs/gestureExecuteState")().is_executing is not False:
            raise Blocked("手臂或手指仍在执行，请核对现场")
        start=time.monotonic()
        a=self.r.wait_for_message("/sensors_data_raw",sensorsData,timeout=.9)
        b=self.r.wait_for_message("/dexhand/state",JointState,timeout=.9)
        if time.monotonic()-start>1.1 or list(b.name)!=[s+f for s in ("l_","r_") for f in ("thumb","thumb_aux","index","middle","ring","pinky")]:
            raise Blocked("指形数据延迟或顺序有变化")
        return match_feedback(op,a.joint_data.joint_q,b.position)

    def motion(self,op,deadline):
        import fcntl,os
        if op not in MOTIONS or not 0 < deadline-time.time() <= 8:
            raise Blocked("动作无效、请求过期或时钟不一致")
        # Serialize requests and reject replays, including after a lost response.
        path=os.path.expanduser("~/.voicestage_wave.lock")
        fd=os.open(path,os.O_RDWR|os.O_CREAT|getattr(os,"O_NOFOLLOW",0),0o600)
        with os.fdopen(fd,"r+") as lock:
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise Blocked("上一条动作请求尚未结束")
            previous=lock.read(64).strip()
            if previous and not deadline>float(previous):
                raise Blocked("重复或过时的动作请求，未发送")
            name=(ARMS if op in ARMS else GESTURES)[op][0]
            if self.r.get_param("/real",False) is not True or self.r.get_param("/use_sim_time",False):
                raise Blocked("无法确认当前为真机控制，未发动作")
            if op in CHECKED_PRESETS:
                if str(self.r.get_param("/robot_version",""))!="49":
                    raise Blocked("未核实 v49 配置，未发动作")
                self.v49_feedback()
            if op in ARMS:
                arm=self.arm_service(name)
                send=lambda:arm(name)
            else:
                if op in ("six","victory") and str(self.r.get_param("/robot_version",""))=="49":
                    mode=self.service("/humanoid_get_arm_ctrl_mode","kuavo_msgs/changeArmCtrlMode")()
                    if not mode.result or mode.mode!=1:raise Blocked("手臂正在执行其他任务")
                send=self.right_hand(op)
            require_stance(self.status())
            if not 0 < deadline-time.time() <= 8:raise Blocked("请求过期或两端时钟不一致")
            if self.r.get_param("/real",False) is not True or self.r.get_param("/use_sim_time",False):
                raise Blocked("运行环境已改变，未发送")
            lock.seek(0)
            lock.write(str(deadline))
            lock.truncate()
            lock.flush()
            os.fsync(lock.fileno())
            if time.time()>=deadline:raise Blocked("请求过期，未发送")
            return send().success is True

def require_stance(status):
    launch,ready,gait=status
    if launch!="launched" or not ready or gait!="stance":
        raise Blocked("需要控制器已启动、硬件就绪且步态为 stance，未发动作")

def handle(ros,op,deadline=0):
    try:launch,ready,gait=ros.status()
    except Exception:
        if op not in ("battery","gestures"):raise
        launch,ready,gait="unknown",False,""
    state=LABELS.get(launch,"启动状态未知")
    stance="原地站立模式" if gait=="stance" else ("非站立模式" if gait else "步态未知")
    hardware="硬件就绪" if ready else "就绪未确认"
    out=dict(ok=launch in LABELS,state=state,hardware=hardware,gait=stance,
             arm=ARM in ros.names, battery="", message=state+"，"+hardware+"，"+stance+"。",
             spoken=state+"，"+hardware+"。")
    if op in FEEDBACK:
        if (launch,ready,gait)!=("launched",True,"stance"):
            raise Blocked("未确认原地站立，请核对现场")
        out.update(message=ros.check_after(FEEDBACK[op]),spoken="")
    elif op=="battery":
        try:
            items=ros.battery()
            if not items:raise Blocked("电量未知")
            label={"0":"左电池","1":"右电池"}
            def describe(idx,val,voice):
                k=label.get(idx,"电量" if len(items)==1 else "电池"+str(1+[p[0] for p in items].index(idx)))
                return k+(("百分之"+("一百" if val==100 else str(val))) if voice else " "+str(val)+"%")
            b="   /   ".join(describe(i,v,False) for i,v in items)
            out.update(ok=True,message=b,battery=b,spoken="，".join(describe(i,v,True) for i,v in items)+"。")
        except Blocked as e:
            out.update(ok=False,message=str(e),spoken="没有读到可靠的电量。")
    elif op=="gestures":
        found=ros.gestures()
        matched=[label for key,label,_ in GESTURES.values() if found.count(key)==1]
        msg="、".join(matched) if matched else "没有匹配的预设手势"
        out.update(ok=True,message="手势清单共 %d 项，名称匹配 %d 项。%s。"%(len(found),len(matched),msg),
                   spoken=("匹配到的手势有，"+msg if matched else msg)+"。")
    elif op in MOTIONS:
        try:
            require_stance((launch,ready,gait))
            if not deadline:raise Blocked("动作尚未确认")
            if not ros.motion(op,deadline):raise Blocked("控制器未返回成功，请检查现场")
            label,voice=(ARMS[op] if op in ARMS else GESTURES[op])[1:]
            note="请观察动作和回位。" if op in ARMS else "仅动右手手指，手型保持至下一次操作。"
            out.update(ok=True,message=label+"请求已受理。"+note,spoken=voice)
        except Blocked as e:
            out.update(ok=False,message=str(e),spoken="动作请求没有通过，请检查现场。")
    elif op!="status":raise Blocked("未知请求")
    return out

def entry(op,deadline):
    try:
        if op in BOOT_STEPS or op==BOOT_CHECK:reply=boot_request(ROS(),op,deadline)
        else:reply=inspect_robot() if op=="inspect" else handle(ROS(),op,deadline)
    except ImportError:reply=dict(ok=False,message="缺少 ROS 1 环境或消息包，请核对下位机工作空间。")
    except Blocked as e:reply=dict(ok=False,message=str(e),notSent=op in BOOT_STEPS)
    except Exception as e:
        reply=dict(ok=False,message=("动作结果未知，请在现场核实，勿重复发送。" if op in MOTIONS+BOOT_STEPS else "未收到有效的 ROS 回执。")+" ["+type(e).__name__+"]")
    print("VOICE_STAGE_ROS="+json.dumps(reply),flush=True)
