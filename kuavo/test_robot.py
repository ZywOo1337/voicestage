"""No network, no hardware. Test both ROS wire adapters and the UI protocol."""
import unittest, sys,time,types,tempfile,subprocess
from unittest.mock import patch,Mock
from types import SimpleNamespace as Box
from agent import ARM,GAIT,LAUNCH,ROS,Blocked,handle,percent,inventory
from pathlib import Path
import client
import agent

class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.ros=ROS.__new__(ROS)
        self.ros.names={LAUNCH,GAIT,ARM}
        self.params={"/hardware/is_ready":1,"/real":True,"/robot_version":49}
        self.ros.v49_feedback=Mock()
        self.r=Mock()
        self.r.get_param.side_effect=self.params.get
        self.r.delete_param.side_effect=self.params.pop
        self.ros.r=self.r
        self.calls={LAUNCH:Mock(return_value=Box(success=True,message="launched")),
                    GAIT:Mock(return_value=Box(success=True,gait_name="stance")),
                    ARM:Mock(return_value=Box(success=True)),
                    "/humanoid_get_arm_ctrl_mode":Mock(return_value=Box(result=True,mode=1))}
        self.ros.service=lambda name,typ:self.calls[name]
        self.tmp=tempfile.TemporaryDirectory()

    def tearDown(self):self.tmp.cleanup()
    def wave(self,seconds=5,op="wave"):
        import os
        with patch.dict(sys.modules,{"fcntl":Box(flock=lambda *a:None,LOCK_EX=2,LOCK_NB=4)}),patch.object(os.path,"expanduser",return_value=self.tmp.name+"/lock"):
            return handle(self.ros,op,time.time()+seconds)
    def set_hand(self):
        self.params["/end_effector_type"]="qiangnao"
        self.calls[agent.LIST]=Mock(return_value=Box(success=True,gesture_infos=[
            Box(gesture_name=v[0]) for v in agent.GESTURES.values()]))
        self.calls[agent.BUSY]=Mock(return_value=Box(is_executing=False))
        self.calls[agent.EXEC]=Mock(return_value=Box(success=True))
    def test_gesture_inventory_read_only(self):
        self.set_hand()
        reply=handle(self.ros,"gestures")
        self.assertIn("匹配 5 项",reply["message"])
        self.calls[agent.EXEC].assert_not_called()
        self.r.set_param.assert_not_called()
    def test_inspection_snapshot(self):
        self.ros.services=Mock()
        self.r.get_published_topics.return_value=[]
        with patch("agent.ROS",return_value=self.ros),patch("agent.inventory",return_value=""),patch("agent.check_local_arm"):
            reply=agent.inspect_robot()
            self.assertEqual(reply["gait"],"原地站立模式")
            self.assertEqual(reply["state"],"控制器已启动")
            self.assertEqual(reply["hardware"],"硬件就绪")
            self.calls[ARM].assert_not_called()

    def test_spoken_shortcuts(self):
        for words,op in [("挥手","wave"),("抬手点个赞","praise"),("右手点个赞","like"),("右手张开","open")]:
            self.assertEqual(client.KEYS[words],op)
            self.assertNotIn("不要"+words,client.KEYS)

    @patch("client.subprocess.run")
    def test_voice_to_controller_offline(self,ssh):
        """Use real ASR and the wire payload, with fake SSH and ROS services."""
        import ast,base64,json
        import numpy as np
        import soundfile as sf
        import wake
        self.set_hand()
        self.ros.services=Mock()
        self.ros.services.get_service_node.return_value="/autostart_arm_trajectory_bezier_demo"
        self.ros.services.get_service_class_by_name.return_value=Box(_type=agent.ARM_V49,_md5sum=agent.ARM_SCHEMA)
        root=Path(__file__).resolve().parents[1]/"runs/kuavo"
        expected={"wave":"打招呼_45","salute":"抱拳_45","praise":"点赞_45",
                  "six":"shaka-sign","victory":"two-finger-spread-opposed",
                  "like":"thumbs-up","open":"palm-open","fist":"fist"}
        self.assertEqual(set(expected),set(agent.MOTIONS))
        def transport(cmd,input,**kwargs):
            line=input.decode("utf8").splitlines()[-1]
            self.assertTrue(line.startswith("entry("))
            op,deadline=ast.literal_eval(line[5:])
            self.assertIn(op,expected)
            with patch.dict(sys.modules,{"fcntl":Box(flock=lambda *a:None,LOCK_EX=2,LOCK_NB=4),
                                         "kuavo_msgs.msg":Box(gestureTask=Box)}), \
                 patch("os.path.expanduser",return_value=self.tmp.name+"/wire.lock"), \
                 patch("agent.check_local_arm"):
                reply=handle(self.ros,op,deadline)
            return Box(returncode=0,stdout=b"VOICE_STAGE_ROS="+json.dumps(reply).encode()+b"\n")
        ssh.side_effect=transport
        for op,target in expected.items():
            with self.subTest(op=op):
                file=root/(op+".wav")
                manual=client.run(dict(audio=base64.b64encode(file.read_bytes()).decode()))
                self.assertEqual(manual["op"],op)
                x,sr=sf.read(file,dtype="float32")
                self.assertEqual(sr,16000)
                x=np.pad(x,(6400,16000))
                heard=wake.listen_blocks((x[i:i+512] for i in range(0,len(x)-511,512)),False,client.decode,client.KEYS)
                self.assertEqual(heard["op"],op)
                ssh.reset_mock()
                self.calls[ARM].reset_mock()
                self.calls[agent.EXEC].reset_mock()
                request=dict(mode="real",host=client.HOSTS[0],op=heard["op"])
                self.assertFalse(client.run(request)["ok"])
                ssh.assert_not_called()
                self.assertTrue(client.run(dict(request,confirm=True))["ok"])
                ssh.assert_called_once()
                if op in ("wave","salute","praise"):
                    self.calls[ARM].assert_called_once_with(target)
                    self.calls[agent.EXEC].assert_not_called()
                else:
                    self.calls[agent.EXEC].assert_called_once_with(gestures=[Box(gesture_name=target,hand_side=1)])
                    self.calls[ARM].assert_not_called()
    def test_right_only(self):
        self.set_hand()
        with patch.dict(sys.modules,{"kuavo_msgs.msg":Box(gestureTask=Box)}):
            for op,(name,label,_) in agent.GESTURES.items():
                self.assertTrue(self.wave(op=op)["ok"])
                self.calls[agent.EXEC].assert_called_once_with(gestures=[Box(gesture_name=name,hand_side=1)])
                self.calls[agent.EXEC].reset_mock()
        self.calls[ARM].assert_not_called()
    def test_hand_refusals(self):
        self.set_hand()
        with patch.dict(self.params,{"/end_effector_type":""}):
            self.assertFalse(self.wave(op="fist")["ok"])
        with patch.dict(self.params,{"/end_effector_type":"other"}):
            self.assertFalse(self.wave(op="like")["ok"])
        self.calls[agent.BUSY].return_value.is_executing=True
        with patch.dict(sys.modules,{"kuavo_msgs.msg":Box(gestureTask=Box)}):
            self.assertFalse(self.wave(op="like")["ok"])
        self.calls[agent.BUSY].return_value.is_executing=False
        for names in [[],["thumbs-up","thumbs-up"],["similar-thumbs-up"]]:
            self.calls[agent.LIST].return_value.gesture_infos=[Box(gesture_name=n) for n in names]
            self.assertFalse(self.wave(op="like")["ok"])
        self.calls[agent.EXEC].assert_not_called()
    @patch("client.subprocess.run")
    def test_preview_and_confirmation(self,ssh):
        for op in agent.MOTIONS:
            self.assertFalse(client.run(dict(mode="real",host=client.HOSTS[0],op=op))["ok"])
            self.assertIn("预演",client.run(dict(mode="preview",op=op))["spoken"])
        ssh.assert_not_called()
    @patch("client.subprocess.run",side_effect=subprocess.TimeoutExpired("ssh",19))
    def test_motion_timeout_once(self,ssh):
        for op in agent.MOTIONS:
            r=client.run(dict(mode="real",host=client.HOSTS[0],op=op,confirm=True))
            self.assertIn("未知",r["message"])
            ssh.assert_called_once()
            ssh.reset_mock()
    def test_requires_standing_real_controller(self):
        for key,val in [("/real",False),("/use_sim_time",True),("/hardware/is_ready",0),("/hardware/is_ready","1")]:
            with patch.dict(self.params,{key:val}):self.assertFalse(self.wave()["ok"])
        self.assertFalse(self.wave(-1)["ok"])
        self.assertFalse(handle(self.ros,"wave")["ok"])
        self.assertFalse(self.calls[ARM].called)

    def test_no_controller_parameter_writes(self):
        self.ros.arm_service=Mock(return_value=self.calls[ARM])
        self.assertTrue(self.wave()["ok"])
        self.ros.arm_service.assert_called_once_with("打招呼_45")
        self.r.delete_param.assert_not_called()
        self.r.set_param.assert_not_called()
        self.assertFalse(any("voicestage" in str(a) for a in self.r.get_param.call_args_list))

    @patch("client.subprocess.run")
    def test_motion_transport_errors_do_not_retry(self,ssh):
        for code,err,out,expected in [
            (255,b"Connection timed out",b"","SSH 连接超时"),
            (255,b"Connection refused",b"","被拒绝"),
            (255,b"Connection reset by peer",b"VOICE_STAGE_STARTED\n","下位机程序已启动，SSH 传输中断"),
            (1,b"Traceback",b"","程序异常退出"),
            (0,b"",b"VOICE_STAGE_ROS={","缺少有效"),
            (0,b"",b'VOICE_STAGE_ROS={"ok":"yes"}',"缺少有效"),
        ]:
            ssh.reset_mock()
            ssh.return_value=Box(returncode=code,stderr=err,stdout=out)
            reply=client.run(dict(mode="real",host=client.HOSTS[0],op="wave",confirm=True))
            self.assertFalse(reply["ok"])
            self.assertIn(expected,reply["message"])
            self.assertIn("勿重复发送",reply["message"])
            ssh.assert_called_once()

    def test_posture(self):
        for state,gait in [("unlaunch","stance"),("ready_stance","stance"),("launched","walk"),("launched","")]:
            self.calls[LAUNCH].return_value.message=state;self.calls[GAIT].return_value.gait_name=gait
            self.assertFalse(self.wave()["ok"])
        self.assertFalse(self.calls[ARM].called)
    def test_recheck(self):
        self.ros.arm_service=Mock(return_value=self.calls[ARM])
        self.calls[GAIT].side_effect=[Box(success=True,gait_name="stance"),Box(success=True,gait_name="walk")]
        self.assertFalse(self.wave()["ok"]);self.assertFalse(self.calls[ARM].called)
    def test_duplicate_request(self):
        self.ros.arm_service=Mock(return_value=self.calls[ARM])
        with patch("agent.time.time",return_value=1000):
            self.assertTrue(self.wave()["ok"])
            self.assertFalse(self.wave()["ok"])
        self.calls[ARM].assert_called_once_with("打招呼_45")
    def test_local_wave(self):
        with patch.object(Path,"home",return_value=Path(self.tmp.name)):
            self.assertFalse(self.wave()["ok"])
            self.params["/robot_version"]=49
            self.assertFalse(self.wave()["ok"])
            f=Path(self.tmp.name)/".config/lejuconfig/action_files/打招呼_45.tact"
            f.parent.mkdir(parents=True)
            f.write_bytes(b"x"*12682)
            self.assertFalse(self.wave()["ok"])
            self.calls[ARM].assert_not_called()
            with patch.object(agent,"LOCAL_WAVE_SHA256",agent.hashlib.sha256(f.read_bytes()).hexdigest()):
                self.set_hand()
                self.ros.services=Mock()
                self.ros.services.get_service_node.return_value="/autostart_arm_trajectory_bezier_demo"
                cls=Box(_type=agent.ARM_V49,_md5sum="wrong")
                self.ros.services.get_service_class_by_name.return_value=cls
                self.assertFalse(self.wave()["ok"])
                cls._md5sum=agent.ARM_SCHEMA
                mode=Box(result=True,mode=2)
                self.calls["/humanoid_get_arm_ctrl_mode"]=Mock(return_value=mode)
                self.assertFalse(self.wave()["ok"])
                mode.mode=1
                self.calls[agent.BUSY].return_value.is_executing=True
                self.assertFalse(self.wave()["ok"])
                self.calls[ARM].assert_not_called()
                self.calls[agent.BUSY].return_value.is_executing=False
                self.assertTrue(self.wave()["ok"])
            self.calls[ARM].assert_called_once_with("打招呼_45")
    def test_calibration_not_standing(self):
        self.calls[LAUNCH].return_value.message="calibrate"
        self.assertIn("校准",handle(self.ros,"status")["state"])
        self.assertFalse(self.wave()["ok"])
        self.calls[ARM].assert_not_called()
    def test_sensor_gate(self):
        j=[0.0]*28
        j[3]=j[9]=.92
        j[15]=j[22]=agent.math.radians(-23)
        def record(i):return (i/100,tuple(j),(0,0,0,1),(0,0,0))
        rows=[record(i) for i in range(45)]
        agent.verify_samples(rows,[5]*12)
        for hand in ([],[95]*12,[float("nan")]*12):
            with self.assertRaises(Blocked):agent.verify_samples(rows,hand)
        for idx,value in [(3,1.8),(20,1.1),(0,.1),(1,float("nan"))]:
            prev=j[idx];j[idx]=value
            with self.assertRaises(Blocked):agent.verify_samples(rows+[record(46)],[0]*12)
            j[idx]=prev
        with self.assertRaises(Blocked):agent.verify_samples(rows[:20],[0]*12)
    def test_stationary_feedback_independent_of_knee_origin(self):
        from math import radians
        def check(left=47.76,right=49.55,gyro=0.008,elbow=-23.41):
            joints=[0.0]*28
            joints[3],joints[9]=radians(left),radians(right)
            joints[15],joints[22]=radians(elbow),radians(-23.39)
            rows=[(i/100,joints,(0,0,0,1),(0,gyro,0)) for i in range(45)]
            agent.verify_samples(rows,[0]*12)
        for left,right in [(47.76,49.55),(47.85,49.56),(53,53),(48,48),(49.55,47.76),(60.1,60.1)]:
            check(left,right)
        for kwargs in (dict(gyro=.21),dict(elbow=0),dict(left=float("nan"))):
            with self.assertRaises(Blocked):check(**kwargs)
    def test_new_motion_feedback_refusal(self):
        self.set_hand()
        self.ros.v49_feedback.side_effect=Blocked("反馈未就绪")
        for op in ("wave","salute","praise","six","victory"):
            self.assertEqual(self.wave(op=op)["message"],"反馈未就绪")
            self.ros.v49_feedback.assert_called_with()
        self.calls[ARM].assert_not_called()
        self.calls[agent.EXEC].assert_not_called()
    def test_end_feedback(self):
        import math
        j=[0]*28
        for offset in (12,19):
            j[offset]=math.radians(9)
            j[offset+3]=math.radians(-23)
        self.assertIn("已张开",agent.match_feedback("salute",j,[0]*12))
        six=[0]*6+[5,4,95,94,94,4]
        victory=[0]*6+[95,94,5,5,94,94]
        for op,hand in [("six",six),("victory",victory)]:
            self.assertIn("匹配",agent.match_feedback(op,j,hand))
            with self.assertRaises(Blocked):agent.match_feedback("wave",j,hand)
        with self.assertRaises(Blocked):agent.match_feedback("six",j,victory)
        j[22]=math.radians(-80)
        with self.assertRaises(Blocked):agent.match_feedback("praise",j,[0]*12)
    def test_end_check_cannot_send(self):
        self.ros.check_after=Mock(return_value="姿态匹配")
        for key in agent.FEEDBACK:
            self.assertTrue(handle(self.ros,key)["ok"])
            with patch("client.remote",return_value={"ok":False,"offline":True}) as fn:
                client.run(dict(host=client.HOSTS[0],mode="real",op=key,confirm=True))
                fn.assert_called_once_with(client.HOSTS[0],key,False,"")
        self.r.delete_param.assert_not_called()
        self.calls[ARM].assert_not_called()
    def test_v49_arms_require_exact_file_and_source(self):
        self.set_hand()
        self.params["/robot_version"]=49
        self.ros.services=Mock()
        self.ros.services.get_service_node.return_value="/autostart_arm_trajectory_bezier_demo"
        self.ros.services.get_service_class_by_name.return_value=Box(_type=agent.ARM_V49,_md5sum=agent.ARM_SCHEMA)
        self.calls["/humanoid_get_arm_ctrl_mode"]=Mock(return_value=Box(result=True,mode=1))
        with patch.object(Path,"home",return_value=Path(self.tmp.name)):
            base=Path(self.tmp.name)/".config/lejuconfig/action_files"
            base.mkdir(parents=True)
            for op,wrong in [("salute","praise"),("praise","salute")]:
                name=agent.ARMS[op][0]
                p=base/(name+".tact")
                p.write_bytes(b"A"*agent.ARM_FILES[name][0])
                self.assertFalse(self.wave(op=op)["ok"])
                with patch.dict(agent.ARM_FILES,{name:(p.stat().st_size,agent.hashlib.sha256(p.read_bytes()).hexdigest())}):
                    self.assertFalse(self.wave(op=wrong)["ok"])
                    for param,value in [("/robot_version",54),("/end_effector_type",""),("/real",False)]:
                        with patch.dict(self.params,{param:value}):
                            self.assertFalse(self.wave(op=op)["ok"])
                    self.calls[ARM].assert_not_called()
                    self.assertTrue(self.wave(op=op)["ok"])
                    self.calls[ARM].assert_called_once_with(name)
                    self.calls[ARM].reset_mock()
    @patch("client.subprocess.run")
    def test_drafts_never_reach_ssh(self,ssh):
        for op in client.DRAFTS:
            preview=client.run(dict(mode="preview",op=op))
            self.assertEqual([f["ms"] for f in preview["frames"]],[1400,2300,3900,4800,6300])
            self.assertEqual(preview["geometry"]["frames"],631)
            self.assertFalse(preview["geometry"]["limits"])
            self.assertFalse(client.run(dict(mode="real",host=client.HOSTS[0],op=op,confirm=True))["ok"])
            self.assertFalse(client.remote(client.HOSTS[0],op,True)["ok"])
        ssh.assert_not_called()
    def test_preview_rejects_arm_change(self):
        import raised_preview as rp
        base=rp.source()
        for target in rp.TARGETS.values():
            d=rp.compose(base,target)
            d["frames"][1]["servos"][10]+=1
            with self.assertRaises(ValueError):rp.validate(base,d,target)
    @patch("client.subprocess.run")
    def test_voice_cues_are_local(self,ssh):
        for op,(name,words) in client.LABELS.items():
            self.assertEqual(client.KEYS[name],op)
            self.assertEqual(client.run(dict(mode="cue",op=op))["spoken"],words)
        for text in ("不要抬手点赞","抱拳然后挥手","不比六","向左转","给我比心"):
            with patch("client.listen",return_value=text):
                self.assertFalse(client.run(dict(audio="stub"))["ok"])
        ssh.assert_not_called()
    def test_invalid_deadline(self):
        for seconds in (0,-1,9,float("nan")):
            self.assertFalse(self.wave(seconds)["ok"])
        self.calls[ARM].assert_not_called()
        self.ros.v49_feedback.assert_not_called()
    def test_inspect_missing_workspace(self):
        import agent,os
        with patch.dict(os.environ,{"VOICESTAGE_ENV_ERROR":"43"}),patch("agent.inventory",return_value="wave.tact"):
            r=agent.inspect_robot()
            self.assertFalse(r["ok"])
            self.assertIn("工作空间",r["report"])
            self.assertIn("wave.tact",r["report"])
    @patch("socket.create_connection",side_effect=ConnectionRefusedError())
    def test_missing_master(self,conn):
        self.assertRaisesRegex(Blocked,"ROS Master",ROS)
    def test_refused(self):
        self.calls[ARM].return_value.success=False
        self.ros.arm_service=Mock(return_value=self.calls[ARM])
        self.assertFalse(self.wave()["ok"])
        self.calls[ARM].assert_called_once()
    def test_readonly(self):
        self.assertTrue(handle(self.ros,"status")["ok"])
        self.ros.battery=lambda:[("0",0),("1",100)]
        ans=handle(self.ros,"battery")
        self.assertIn("100%",ans["battery"]);self.assertIn("0%",ans["battery"])
        self.assertFalse(self.calls[ARM].called)
        self.ros.battery=lambda:[]
        self.assertFalse(handle(self.ros,"battery")["ok"])
    def test_bad_battery(self):
        for n in (-1,101,float("nan"),True,None):
            self.assertRaises(Blocked,percent,n)
        self.assertEqual(percent(.57,True),57)
    @patch("client.subprocess.run")
    def test_no_ssh(self,ssh):
        for op in ("status","battery","wave"):
            self.assertIn("预演",client.run(dict(mode="preview",op=op))["message"])
        self.assertFalse(client.remote(client.HOSTS[0],"wave",False)["ok"])
        self.assertFalse(client.remote("bad","status",False)["ok"])
        self.assertRaises(ValueError,client.run,dict(mode="real",op="start"))
        ssh.assert_not_called()
    @patch("client.subprocess.run",side_effect=subprocess.TimeoutExpired("ssh",10))
    def test_timeout(self,ssh):
        r=client.remote(client.HOSTS[0],"wave",True)
        self.assertFalse(r["ok"]);self.assertIn("未知",r["message"])
        ssh.assert_called_once()
    @patch("client.subprocess.run",side_effect=subprocess.TimeoutExpired("ssh",10))
    def test_read_timeout(self,ssh):
        r=client.run(dict(mode="real",host=client.HOSTS[0],op="inspect"))
        self.assertFalse(r["ok"]);self.assertEqual(r["route"],client.HOSTS[1])
        self.assertEqual(ssh.call_count,2)
    @patch("client.subprocess.run",return_value=Box(returncode=0,stdout=b'ROS log\nVOICE_STAGE_ROS={"ok":true}\n'))
    def test_transport(self,ssh):
        self.assertTrue(client.remote(client.HOSTS[0],"status",False)["ok"])
        compile(ssh.call_args.kwargs["input"],"<transport>","exec")
        self.assertIn("-oStrictHostKeyChecking=yes",ssh.call_args.args[0])
    def test_no_partial(self):
        with patch("client.listen",return_value="不要挥手问好"):
            self.assertFalse(client.run(dict(audio="stub"))["ok"])
    def test_readonly_switch(self):
        for op in ("status","battery","inspect"):
            with patch("client.remote",side_effect=[dict(offline=True),dict(ok=True,message="ok")]) as ssh:
                result=client.run(dict(mode="real",host=client.HOSTS[0],op=op))
                self.assertEqual(result["route"],client.HOSTS[1])
                self.assertEqual(ssh.call_count,2)
    def test_no_wave_retry(self):
        with patch("client.remote",return_value=dict(offline=True)) as ssh:
            client.run(dict(mode="real",host=client.HOSTS[0],op="wave",confirm=True))
            ssh.assert_called_once()
    def test_unknown_host_not_retried(self):
        with patch("client.remote",return_value=dict(ok=False,message="host key")) as ssh:
            client.run(dict(mode="real",host=client.HOSTS[0],op="inspect"))
            ssh.assert_called_once()
    def test_offline_inspection(self):
        with patch("client.remote") as ssh:
            self.assertIn("没有发起网络连接",client.run(dict(mode="preview",op="inspect"))["report"])
            ssh.assert_not_called()
    @patch("client.subprocess.run",return_value=Box(returncode=255,stderr=b"Connection timed out"))
    def test_hotspot(self,ssh):
        for address in ("127.0.0.1","192.168.50.123 extra","1.1.1.1","::1","-p 2"):
            self.assertFalse(client.remote(client.HOSTS[0],"status",False,address)["ok"])
        ssh.assert_not_called()
        client.run(dict(mode="real",host=client.HOSTS[0],op="inspect",address="192.168.50.123"))
        ssh.assert_called_once()
        argv=ssh.call_args.args[0]
        self.assertIn("-oHostName=192.168.50.123",argv)
        self.assertIn("-oHostKeyAlias=kuavo-hand-lower",argv)
        self.assertIn("-oStrictHostKeyChecking=yes",argv)
    def test_inventory(self):
        d=Path(self.tmp.name)
        for n in ("挥手.tact","arm_pose1.tact","ignored.txt"):(d/n).touch()
        self.assertIn("挥手.tact",inventory(d));self.assertNotIn("ignored",inventory(d))
    def test_action_status_unchanged_after_timeout(self):
        self.ros.arm_service=Mock(return_value=self.calls[ARM])
        self.calls[ARM].side_effect=TimeoutError()
        with patch("agent.time.time",return_value=1000):
            self.assertRaises(TimeoutError,self.wave)
            self.assertFalse(self.wave()["ok"])
        self.calls[ARM].assert_called_once()
if __name__=="__main__":unittest.main()
