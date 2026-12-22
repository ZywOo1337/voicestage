"""Offline v49 startup tests. No SSH subprocess or ROS master."""
import sys, time, tempfile, unittest, subprocess
from types import SimpleNamespace as Box
from unittest.mock import Mock, patch
import agent as a
import client

class BootTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lock=tmp.name+"/lock"
        self.ros=Mock()
        self.ros.services.get_service_node.side_effect=lambda key: "/websocket_sdk_start_node" if key in (a.START,a.LAUNCH) else "/controller"
        self.params={"/robot_version":49}
        self.ros.r.get_param.side_effect=self.params.get
        self.calls={k:Mock(return_value=Box(success=True,message="ready_stance")) for k in (a.START,a.STAND,a.REAL_STATUS)}
        def service(key,typ):
            self.assertEqual(typ,"std_srvs/Trigger")
            self.assertIn(key,self.ros.names)
            return self.calls[key]
        self.ros.service.side_effect=service
        self.ros.names={a.START,a.LAUNCH}
        self.ros.status.return_value=("unlaunch",False,"")

    def ready(self):
        self.params.update({"/real":True,"/hardware/is_ready":0})
        self.ros.names.update([a.STAND,a.GAIT,a.REAL_STATUS])
        self.ros.status.return_value=("ready_stance",False,"stance")

    def request(self,op,deadline=None):
        with patch.dict(sys.modules,{"fcntl":Box(flock=lambda *args:None,LOCK_EX=2,LOCK_NB=4)}),patch("os.path.expanduser",return_value=self.lock):
            return a.boot_request(self.ros,op,time.time()+6 if deadline is None else deadline)

    def test_steps_have_separate_requests(self):
        self.assertEqual(self.request(a.BOOT_CHECK)["step"],"boot_enable")
        self.calls[a.START].assert_not_called()
        self.assertTrue(self.request("boot_enable")["accepted"])
        self.calls[a.START].assert_called_once_with()
        self.calls[a.STAND].assert_not_called()
        self.ready()
        self.assertEqual(self.request(a.BOOT_CHECK)["step"],"boot_stand")
        self.calls[a.STAND].assert_not_called()
        self.assertTrue(self.request("boot_stand")["accepted"])
        self.ros.check_still.assert_called_once()
        self.calls[a.STAND].assert_called_once_with()
        self.params["/hardware/is_ready"]=1
        self.ros.status.return_value=("launched",True,"stance")
        self.assertTrue(self.request(a.BOOT_CHECK)["standing"])
        for op in a.BOOT_STEPS:self.assertRaises(a.Blocked,self.request,op)
        self.calls[a.START].assert_called_once()
        self.calls[a.STAND].assert_called_once()

    def test_blocked_states(self):
        for state in ("calibrate","ready_to_stand","ready_to_squat","initing","unknown","launched",""):
            self.ros.status.return_value=(state,False,"")
            for op in a.BOOT_STEPS:self.assertRaises(a.Blocked,self.request,op)
        self.assertFalse(a.boot_snapshot("launched",True,"walk")["standing"])
        self.assertFalse(a.boot_snapshot("launched",False,"stance")["standing"])
        self.calls[a.START].assert_not_called()
        self.calls[a.STAND].assert_not_called()

    def test_status_changes(self):
        self.ready()
        self.ros.status.side_effect=[("ready_stance",False,"stance"),("calibrate",False,"stance")]
        self.assertRaises(a.Blocked,self.request,"boot_stand")
        self.calls[a.STAND].assert_not_called()

    @patch("client.subprocess.run")
    def test_launch_sequence_through_transport(self,ssh):
        """Feed the actual serialized requests into entry() with local fake ROS."""
        import ast,contextlib,io
        ops=[]
        def transport(argv,input,**kw):
            self.assertIn(client.HOSTS[0],argv)
            code=input.decode("utf8")
            ast.parse(code,feature_version=(3,8))
            line=code.splitlines()[-1]
            self.assertTrue(line.startswith("entry("))
            op,deadline=ast.literal_eval(line[5:])
            ops.append(op)
            output=io.StringIO()
            with patch.object(a,"ROS",return_value=self.ros), \
                 patch.dict(sys.modules,{"fcntl":Box(flock=lambda *args:None,LOCK_EX=2,LOCK_NB=4)}), \
                 patch("os.path.expanduser",return_value=self.lock),contextlib.redirect_stdout(output):
                a.entry(op,deadline)
            return Box(returncode=0,stdout=output.getvalue().encode(),stderr=b"")
        ssh.side_effect=transport
        def query(op=a.BOOT_CHECK,phase=""):
            return client.run(dict(mode="startup",op=op,expected=phase,confirm=bool(phase),host=client.HOSTS[0]))
        self.assertEqual(query()["step"],"boot_enable")
        start=query("boot_enable","unlaunch")
        self.assertTrue(start["accepted"])
        self.assertNotIn("standing",start)
        self.ros.status.return_value=("initing",False,"")
        self.assertFalse(query()["step"])
        self.ready()
        self.assertEqual(query()["step"],"boot_stand")
        self.assertTrue(query("boot_stand","ready_stance")["accepted"])
        self.assertFalse(query()["standing"])
        for ready,gait in ((False,"stance"),(True,"")):
            self.params["/hardware/is_ready"]=int(ready)
            self.ros.status.return_value=("launched",ready,gait)
            s=query()
            self.assertTrue(s["transition"])
            self.assertFalse(s["standing"] or s["step"])
        self.ros.status.return_value=("launched",True,"stance")
        self.assertTrue(query()["standing"])
        self.assertEqual([op for op in ops if op!=a.BOOT_CHECK],list(a.BOOT_STEPS))
        self.calls[a.START].assert_called_once()
        self.calls[a.STAND].assert_called_once()

    def test_feedback_and_source(self):
        self.ready()
        self.calls[a.REAL_STATUS].return_value.message="calibrate"
        self.assertRaises(a.Blocked,self.request,"boot_stand")
        self.calls[a.REAL_STATUS].return_value.message="ready_stance"
        self.ros.check_still.side_effect=a.Blocked("moving")
        self.assertRaises(a.Blocked,self.request,"boot_stand")
        self.calls[a.STAND].assert_not_called()
        rows=[(i*.01,(0.,)*28) for i in range(45)]
        a.check_quiet_joints(rows)
        for extra in [(.45,(.1,)*28),(.44,(0.,)*28),(.46,(float("nan"),)*28),(.46,(0.,)*5)]:
            self.assertRaises(a.Blocked,a.check_quiet_joints,rows+[extra])
        self.assertRaises(a.Blocked,a.check_quiet_joints,rows[:10])

    def test_invalid_environment_and_stale(self):
        for k,v in [("/real",False),("/use_sim_time",True),("/robot_version",45),("/hardware/is_ready",1)]:
            with patch.dict(self.params,{k:v}):self.assertRaises(a.Blocked,self.request,"boot_enable")
        self.assertRaises(a.Blocked,self.request,"boot_enable",time.time()-1)
        self.ros.services.get_service_node.side_effect=lambda key:"/another"
        self.assertRaises(a.Blocked,self.request,"boot_enable")
        self.calls[a.START].assert_not_called()

    def test_unknown_result_no_replay(self):
        deadline=time.time()+6
        self.calls[a.START].side_effect=TimeoutError()
        self.assertTrue(self.request("boot_enable",deadline)["uncertain"])
        self.assertRaises(a.Blocked,self.request,"boot_enable",deadline)
        self.calls[a.START].assert_called_once()
        self.calls[a.STAND].assert_not_called()

    @patch("client.subprocess.run",side_effect=subprocess.TimeoutExpired("ssh",19))
    def test_no_voice_no_retry(self,ssh):
        for op,stage in zip(a.BOOT_STEPS,("unlaunch","ready_stance")):
            self.assertNotIn(op,client.KEYS.values())
            payload=dict(op=op,host=client.HOSTS[0],mode="startup",confirm=True,expected=stage)
            for patch_ in (dict(mode="preview"),dict(mode="real"),dict(confirm=False),dict(expected="unknown")):
                self.assertFalse(client.run(dict(payload,**patch_))["ok"])
            ssh.assert_not_called()
            self.assertIn("未知",client.run(payload)["message"])
            ssh.assert_called_once()
            ssh.reset_mock()
        for phrase in ("启动控制器","启动机器人","站立","执行站立","确认站立"):
            self.assertNotIn(phrase,client.KEYS)
