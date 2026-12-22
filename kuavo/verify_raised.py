"""Offline v49 joint replay. This module has no transport or hardware dependencies."""
import hashlib
import json
import struct
import sys
import zlib
import mujoco as mj
import numpy as np
from raised_preview import ROOT, TARGETS, source, validate, high_draft

XML = ROOT / "biped_s49.xml"
if hashlib.sha256(XML.read_bytes()).hexdigest() != "1efebdb615cfb133911226c43926161f7974cb56960512fd332d16ca9ece5a44":
    raise ValueError("v49 model changed")
xml = XML.read_text(encoding="utf8").replace("../meshes/", (ROOT/"meshes").as_posix()+"/")
m = mj.MjModel.from_xml_string(xml)
d = mj.MjData(m)
legs = [0.65,-1.26,-24.60,53.56,-30.04,-2.15,-0.42,0.91,-24.36,53.84,-30.96,0.36]
rest = [9.20,.87,-1.60,-23.56,.11,-.09,.13,9.32,-.55,2.56,-23.32,.06,.02,.13]+[0]*12+[-1.70,-.13]
for index,side in enumerate("lr"):
    for i in range(6):
        d.joint(f"leg_{side}{i+1}_joint").qpos[0]=np.deg2rad(legs[index*6+i])
arm=[f"zarm_{side}{n}_joint" for side in "lr" for n in range(1,8)]
head=["zhead_1_joint","zhead_2_joint"]
finger=["thumbCMC","thumbMCP"]+[f+j for f in ("index","middle","ring","little") for j in ("MCP","PIP")]
channels=[1,0,2,2,3,3,4,4,5,5]

def interpolate(frames,t):
    # A stationary ease-in is assumed before the first authored keyframe.
    if t<=frames[0]["keyframe"]:
        x=t/frames[0]["keyframe"]
        return np.array(rest)+(np.array(frames[0]["servos"])-rest)*x*x*(3-2*x)
    for a,b in zip(frames,frames[1:]):
        if t>b["keyframe"]:continue
        v0,v1=np.array(a["servos"]),np.array(b["servos"])
        pa=np.array([a["attribute"][str(i)]["CP"][1] for i in range(1,29)])
        pb=np.array([b["attribute"][str(i)]["CP"][0] for i in range(1,29)])
        t0,t1=a["keyframe"],b["keyframe"]
        lo,hi=np.zeros(28),np.ones(28)
        for _ in range(22):
            x=(lo+hi)/2
            y=1-x
            u=t0*y**3+3*(t0+pa[:,0])*x*y*y+3*(t1+pb[:,0])*x*x*y+t1*x**3
            lo,hi=np.where(u<t,x,lo),np.where(u<t,hi,x)
        return v0*y**3+3*(v0+pa[:,1])*x*y*y+3*(v1+pb[:,1])*x*x*y+v1*x**3
    return frames[-1]["servos"]

def pose(frames,t):
    v=interpolate(frames,t)
    for j,value in zip(arm+head,list(v[:14])+list(v[26:])):
        d.joint(j).qpos[0]=np.deg2rad(value)
    # Mapping from v49's mujoco_dexhand.hpp writeCallback and Curl2Joints.
    for side,start in (("l",14),("r",20)):
        for suffix,channel in zip(finger,channels):
            name=side+"_"+suffix
            lo,hi=m.actuator(name+"_motor").ctrlrange
            d.joint(name).qpos[0]=lo+(hi-lo)*v[start+channel]/100
    mj.mj_forward(m,d)

visual={m.mesh(m.geom_dataid[i]).name:i for i in range(m.ngeom) if m.geom_group[i]==1}
right=[n for n in visual if n.startswith(("r_forearm","r_hand_","r_palm","r_thumb","r_index","r_middle","r_ring","r_little"))]
others=[n for n in visual if n.startswith(("l_","r_leg","r_knee","r_foot","torso","head_","camera"))]
pairs=[(a,b) for a in right for b in others]

def scan(frames):
    closest=(2,None,None,None)
    bad=set()
    contacts=set()
    height=[]
    end=frames[-1]["keyframe"]
    for t in range(end+1):
        pose(frames,t)
        height.append(float(d.body("r_palm").xpos[2]))
        values=d.qpos[m.jnt_qposadr[1:]]
        for i in np.flatnonzero((values<m.jnt_range[1:,0]-1e-6)|(values>m.jnt_range[1:,1]+1e-6)):
            bad.add(m.joint(i+1).name)
        for c in d.contact:
            contacts.add(tuple(m.body(m.geom_bodyid[g]).name for g in c.geom))
        for a,b in pairs:
            i,j=visual[a],visual[b]
            gap=mj.mj_geomDistance(m,d,i,j,.5,None)
            if gap<closest[0]:
                closest=(gap,t,a,b)
    return dict(frames=end+1,limits=sorted(bad),contacts=sorted(contacts),
                nearest_mm=round(closest[0]*1000,2),nearest_at_cs=closest[1],
                nearest_pair=closest[2:],palm_rise_mm=round(1000*(height[frames[1]["keyframe"]]-height[0]),1))

def png(path,rgb):
    def chunk(name,buf):
        return struct.pack(">I",len(buf))+name+buf+struct.pack(">I",zlib.crc32(name+buf))
    h,w=rgb.shape[:2]
    data=b"".join(b"\x00"+row.tobytes() for row in rgb)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+
                     chunk(b"IDAT",zlib.compress(data,3))+chunk(b"IEND",b""))

def render(drafts,trial=False):
    m.vis.headlight.ambient[:]=.40
    m.vis.headlight.diffuse[:]=.68
    m.vis.headlight.specular[:]=.28
    m.vis.global_.offwidth=640
    m.vis.global_.offheight=480
    for name,i in visual.items():
        if name.startswith(("r_palm","r_index","r_middle","r_ring","r_little","r_thumb")):
            m.geom_rgba[i,:3]=[.32,.68,1.]
        elif name.startswith(("r_forearm","r_hand_","r_arm_")):
            m.geom_rgba[i,:3]=[.45,.66,.96]
        elif name.startswith(("camera","head_yaw","head_pitch")):
            m.geom_rgba[i,:3]=[.25,.34,.48]
        else:m.geom_rgba[i,:3]=[.93,.96,1.]
    opt=mj.MjvOption()
    opt.geomgroup[:]=0
    opt.geomgroup[1]=1
    with mj.Renderer(m,height=420,width=560) as rd:
        c=mj.MjvCamera()
        mj.mjv_defaultCamera(c)
        c.lookat[:]=[.10,-.055,1.12]
        c.distance=1.50
        c.azimuth=176
        c.elevation=-2
        for name,frames in drafts.items():
            folder=ROOT/name
            folder.mkdir(exist_ok=True)
            for t in ([0,230] if trial else range(0,631,10)):
                pose(frames,t)
                rd.update_scene(d,c,scene_option=opt)
                png(folder/f"{t:03}.png",rd.render())

if __name__=="__main__":
    drafts={}
    hashes={}
    for name,target in TARGETS.items():
        raw=(ROOT/(name+".high.json")).read_bytes()
        doc=json.loads(raw)
        if doc!=high_draft(name):raise ValueError("高位预览数据不匹配")
        name="高位"+name
        hashes[name]=hashlib.sha256(raw).hexdigest()
        drafts[name]=doc["frames"]
    if "--trial" in sys.argv:
        render(drafts,True)
    else:
        results={name:dict(scan(f),sha256=hashes[name]) for name,f in drafts.items()}
        print(json.dumps(results,ensure_ascii=False,indent=2),flush=True)
        (ROOT/"high-geometry.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf8")
        render(drafts)
