"""Local microphone-free tests of both wake phases."""
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import soundfile as sf
import client
import wake

class WakeTests(unittest.TestCase):
    def test_confirm_is_bound_to_action(self):
        from agent import MOTIONS
        for op in MOTIONS:
            self.assertEqual(wake.confirmation(op,"确认"),dict(ok=True,phase="confirm",op=op,text="确认"))
            for wrong in ("取消","不确认","好的","我在","确定","挥手","不要确认","确认取消","确认挥手","要挥手问好吗","确认执行挥手问好吗"):
                self.assertFalse(wake.confirmation(op,wrong)["ok"])
        for op in (None,"","status","highv","boot_enable","boot_stand"):
            self.assertFalse(wake.confirmation(op,"确认")["ok"])
        for first in (True,False):
            self.assertFalse(wake.route(first,"确认",client.KEYS)["ok"])

    def test_confirmation_cutoff(self):
        frames=iter([np.zeros(512,"float32")]*300)
        result=wake.listen_blocks(frames,False,lambda _:self.fail("silence"),client.KEYS,confirm_op="wave")
        self.assertEqual(result["phase"],"timeout")
        self.assertEqual(300-len(list(frames)),157)

    @patch("client.remote",side_effect=AssertionError("offline only"))
    def test_confirm_recordings(self,remote):
        from scipy.signal import resample_poly
        root=Path(__file__).resolve().parents[1]/"runs/kuavo/唤醒测试/确认回放"
        for key in ("yes","no","ask","wave","salute_full","praise","like","fist","open","six_full","victory","cancel","wrong","question"):
            with self.subTest(key=key):
                x,sr=sf.read(root/(key+".wav"))
                x=np.pad(resample_poly(x,16000,sr),(8000,18000)).astype("float32")
                frames=(x[i:i+512] for i in range(0,len(x)-511,512))
                res=wake.listen_blocks(frames,False,client.decode,client.KEYS,confirm_op="wave")
                self.assertEqual(res["ok"],key=="yes",res)
                self.assertEqual(res["op"],"wave" if key=="yes" else "")
                if key in ("cancel","no"):self.assertEqual(res["phase"],"cancel")
        remote.assert_not_called()

    def test_two_phases(self):
        self.assertTrue(wake.route(True,"夸父",client.KEYS)["ok"])
        for word in ("我在","挥手问好","夸父挥手问好","请不要挥手",""):
            self.assertFalse(wake.route(True,word,client.KEYS)["ok"])
        for word in ("夸父","不要挥手问好","我在","双手抱拳再挥手","取消"):
            self.assertFalse(wake.route(False,word,client.KEYS)["ok"])
        self.assertEqual(wake.route(False,"取消",client.KEYS)["phase"],"cancel")

    def test_silence_expires(self):
        def fail(_):self.fail("silence must not reach ASR")
        frames=(np.zeros(512,"float32") for _ in range(300))
        self.assertEqual(wake.listen_blocks(frames,False,fail,client.KEYS)["phase"],"timeout")

    def test_soft_wake_after_long_idle(self):
        from scipy.signal import resample_poly
        root=Path(__file__).resolve().parents[1]/"runs/kuavo/唤醒测试"
        x,sr=sf.read(root/"call.wav")
        x=resample_poly(x,wake.RATE,sr)
        x*=.008/np.max(abs(x))
        rms=np.mean(x*x)**.5
        x=np.pad(x,(8700,18000))
        noise=np.random.default_rng(87).normal(0,1,len(x))+.6*np.sin(np.arange(len(x))*2*np.pi*120/wake.RATE)
        x=np.pad((x+noise*rms*.1/noise.std()).astype("float32"),(20*wake.RATE,0))
        frames=(x[i:i+512] for i in range(0,len(x)-511,512))
        self.assertTrue(wake.listen_blocks(frames,True,client.decode,client.KEYS)["ok"])

    @patch("client.remote",side_effect=AssertionError("offline test"))
    def test_model_replay(self,remote):
        for phase,expected in [(True,"夸父"),(False,"查询机器人状态")]:
            r=wake.replay(phase,client.decode,client.KEYS,lambda event:None)
            self.assertTrue(r["ok"])
            self.assertEqual(r["text"],expected)
        root=Path(__file__).resolve().parents[1]/"runs/kuavo"
        for op in ("wave","salute","praise","six","victory"):
            x,sr=sf.read(root/(op+".wav"),dtype="float32")
            self.assertEqual(sr,16000)
            x=np.pad(x,(6400,16000))
            blocks=(x[i:i+512] for i in range(0,len(x)-511,512))
            self.assertEqual(wake.listen_blocks(blocks,False,client.decode,client.KEYS)["op"],op)
        remote.assert_not_called()

if __name__=="__main__":unittest.main()
