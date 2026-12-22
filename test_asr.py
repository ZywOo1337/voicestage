"""无需真人语料或下载模型。运行 python -m unittest -v test_asr。"""
import argparse
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

from catalog import COMMANDS, prompts
from experiment import edit_distance, evaluate, inputs, mix, noisy, reject, selection_score
from speech import has_speech, match_command


def audio(seed=1):
    rng = np.random.default_rng(seed)
    t = np.arange(16000, dtype=np.float32) / 16000
    sound = .04 * np.sin(2*np.pi*275*t) + .02 * np.sin(2*np.pi*550*t)
    return (sound * (t > .3) + .0001*rng.normal(size=t.size)).astype("float32")


def store(path, x):
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, 16000, 0, "NONE", ""))
        f.writeframes((x*32767).astype("<i2").tobytes())


class RecognitionTests(unittest.TestCase):
    def test_spectral_routing(self):
        from speech import low_frequency_noise
        x=audio()
        noise=np.random.default_rng(6008).standard_normal(len(x)).astype("float32")
        self.assertFalse(low_frequency_noise(noise))
        self.assertFalse(low_frequency_noise(np.zeros(16000)))
        self.assertFalse(low_frequency_noise(x))
        self.assertTrue(low_frequency_noise(np.convolve(noise,np.ones(9)/9,"same")))

    def test_stationary_colored_noise(self):
        from speech import varying_spectrum
        rng=np.random.default_rng(12053)
        for width in range(1,19):
            z=rng.normal(size=23040)
            y=np.convolve(z,np.ones(width),"same")/np.sqrt(width)
            self.assertFalse(varying_spectrum(np.asarray(.04*y,dtype=np.float32)))
        self.assertFalse(varying_spectrum(np.zeros(100)))
        self.assertFalse(varying_spectrum(np.full(16000,np.nan)))
    def test_frontend_passthrough_and_output(self):
        from noise_frontend import enhance
        dry=audio()
        self.assertTrue(np.array_equal(dry,enhance(dry)))
        z=np.random.default_rng(11).normal(size=19703).astype("float32")
        x=np.convolve(z,np.ones(9)/9,"same").astype("float32")
        y=enhance(x)
        self.assertTrue(np.isfinite(y).all())
        self.assertEqual(y.shape,x.shape)
        self.assertLess(np.linalg.norm(y),np.linalg.norm(x))
        self.assertEqual(y.dtype,np.float32)

    def test_matching(self):
        for c in COMMANDS:
            self.assertEqual(match_command(c["name"])["match"], "exact")
        self.assertEqual(match_command("下一夜"),
                         dict(text="下一夜", command="下一页", match="homophone"))
        for text in ["", "不要下一页", "下一", "夏一野", "茶群夜嘛", "0"]:
            self.assertEqual(match_command(text)["command"], "")

    def test_stationary_audio(self):
        tone = np.sin(np.arange(16000)*.055) * .2
        noise = np.random.default_rng(50).normal(size=16000)*.1
        envelope = np.sin(np.arange(16000)*.00082)
        for x in [np.zeros(16000), np.full(16000, np.nan), np.ones(16000),
                  tone, noise, tone*envelope, noise*envelope]:
            self.assertFalse(has_speech(x))
        self.assertTrue(has_speech(audio()))

    def test_snr_and_seed(self):
        x = audio()
        row = dict(split="val", key="clip")
        for db in [0, 5]:
            y = noisy(x, row, db, 22)
            actual = 20*np.log10(np.linalg.norm(x) / np.linalg.norm(y-x))
            self.assertAlmostEqual(float(actual), db, places=4)
            np.testing.assert_array_equal(y, noisy(x, row, db, 22))
            z = noisy(x, dict(row, split="test"), db, 22)
            self.assertFalse(np.allclose(y, z))
            self.assertTrue(has_speech(y))

    def test_environment_and_peak(self):
        x = audio()
        noise = np.sin(np.arange(241)*.06)
        saved = noise.copy()
        y = mix(x*22, 0, np.random.default_rng(16), noise)
        self.assertLessEqual(abs(y).max(), .981)
        np.testing.assert_array_equal(saved, noise)

    def test_coverage(self):
        for split in ("train", "val", "test"):
            rows = [r for r in prompts() if r["split"] == split and r["kind"] == "asr"]
            self.assertEqual({r["text"] for r in rows}, {c["name"] for c in COMMANDS})
            self.assertEqual(len(rows), len({r["key"] for r in rows}))

    def test_cer(self):
        self.assertEqual(edit_distance("下一页", "下一夜"), 1)
        self.assertEqual(edit_distance("下一页", ""), 3)
        self.assertEqual(edit_distance("下一页", "下一页呀"), 1)
        self.assertEqual(edit_distance("下一页", "下一页"), 0)

    def test_duplicate_and_trace(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            wav = base / "wav"
            wav.mkdir()
            args = argparse.Namespace(out=base, model=base)
            row = dict(key="a", text="下一页", split="val", file=str(wav / "a.wav"))
            store(row["file"], audio())
            with self.assertRaisesRegex(ValueError, "完全一致"):
                inputs(args, [row, dict(row, key="b", split="train")])
            known = inputs(args, [row])[0]["pcm"]
            (base / "training_pcm.json").write_text(json.dumps([known]), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "训练集"):
                inputs(args, [row])

    @patch("experiment.Recognizer")
    def test_negative_set(self, model):
        model.return_value.recognize.side_effect = [match_command(""), match_command("下一页")]
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            args = argparse.Namespace(out=base, model=base, no_context=False)
            (base / "model.safetensors").write_bytes(b"fixture")
            store(base/"silence.wav", np.zeros(16000))
            store(base/"speech.wav", audio())
            reject(args, [base/"silence.wav", base/"speech.wav"])
            result = json.loads((base/"summary.json").read_text(encoding="utf8"))
            self.assertEqual(result["false_accept_rate"], .5)

    @patch("experiment.Recognizer")
    def test_homophones_do_not_inflate_scores(self, model):
        model.return_value.return_value = "下一夜"
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            args = argparse.Namespace(out=base, model=base, noise_dir=None, split="val", seed=42)
            (base / "model.safetensors").write_bytes(b"fixture")
            (base / "wav").mkdir()
            row = dict(key="a", text="下一页", split="val", file=str(base/"wav/a.wav"))
            store(row["file"], audio())
            results = evaluate(args, [row])
            self.assertEqual(len(results), 3)
            for entry in results:
                self.assertEqual(entry["command_accuracy"], 1)
                self.assertEqual(entry["accuracy"], 0)
                self.assertAlmostEqual(entry["cer"], 1/3)
            self.assertGreater(selection_score([dict(r, accuracy=.5) for r in results]),
                               selection_score(results))


if __name__ == "__main__":
    unittest.main()
