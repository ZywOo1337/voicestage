"""只下载固定修订的权重和词表，逐个核对 SHA256，不下载或执行模型仓库的代码。"""
from pathlib import Path
from hashlib import sha256
from urllib.request import urlopen
from shutil import copyfileobj
from vits_voice import MODEL_ID

FILES = {
    "config.json": "a66ecf709003de91c6c8d78095534914129ce874904ad5ea6c09f936bdd6760f",
    "vocab.json": "d718fd209632c7a3b5eec5ecf065fd079e486176986105c682e53b6af091565d",
    "tokenizer_config.json": "1836e54f9beb9a187e6f5020dbc80293d064da2cad359045b32a0e5b9a9b67c1",
    "special_tokens_map.json": "8564e43c4c8c156b8fbe53c330bba8cef4f79b8e60550825421d8979abe19e64",
    "added_tokens.json": "4fffc23866e20d90b0ffc06ce67671a24f747a7749cc2df325629feae7b3ae7d",
    "model.safetensors": "6f64defc393b53a54a1ad923c457f87e88179fc90a0186a958b27b5a2c6fb409",
}


def fetch(out):
    repo, revision = MODEL_ID.split("@")
    out.mkdir(exist_ok=True, parents=True)
    for name, expected in FILES.items():
        path = out / name
        part = path if path.exists() else path.with_suffix(".part")
        if not path.exists():
            with urlopen(f"https://huggingface.co/{repo}/resolve/{revision}/{name}", timeout=120) as response:
                with part.open("wb") as target:
                    copyfileobj(response, target)
        if sha256(part.read_bytes()).hexdigest() != expected:
            raise ValueError(f"{part} 校验失败，保留文件供检查")
        if part != path:
            part.rename(path)
        print(name, "OK")


if __name__ == "__main__":
    fetch(Path("models/vits-base"))
