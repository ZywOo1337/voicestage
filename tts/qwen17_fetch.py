"""固定版本，分段下载，检查所有模型文件。"""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import requests
import shutil
import time

REV='fd4b254389122332181a7c3db7f27e918eec64e3'
REPO='Qwen/Qwen3-TTS-12Hz-1.7B-Base'
DEST=Path('models/qwen17')
RUN=Path('runs/qwen17')
PIECE=32*1024*1024


def verify(path,info):
    if not path.exists() or path.stat().st_size!=info['size']:
        return False
    if 'lfs' in info:
        with path.open('rb') as f:
            return hashlib.file_digest(f,'sha256').hexdigest()==info['lfs']['sha256']
    return hashlib.sha1(b'blob '+str(info['size']).encode()+b'\0'+path.read_bytes()).hexdigest()==info['blobId']


def part(i):
    start=i*PIECE
    end=min(start+PIECE,size)-1
    path=RUN/f'piece{i:03d}'
    urls=[f'https://huggingface.co/{REPO}/resolve/{REV}/model.safetensors',
          f'https://huggingface.co/{REPO}/resolve/main/model.safetensors',
          f'https://modelscope.cn/models/{REPO}/resolve/master/model.safetensors']
    for attempt in range(8):
        pos=start+(path.stat().st_size if path.exists() else 0)
        if pos==end+1:break
        try:
            with requests.get(urls[attempt%3],headers={'Range':f'bytes={pos}-{end}'},stream=True,timeout=(12,30)) as res:
                if res.status_code!=206 or res.headers.get('Content-Range','')!=f'bytes {pos}-{end}/{size}':
                    print(i,attempt,res.status_code,res.headers.get('Content-Range',''),flush=True)
                    continue
                with path.open('ab') as f:
                    for b in res.iter_content(262144):
                        f.write(b)
        except requests.RequestException as e:
            print(i,attempt,type(e).__name__,flush=True)
            time.sleep(1)
    if not path.exists() or path.stat().st_size!=end-start+1:raise ValueError(i)
    print('ok',i,flush=True)
    return path


if __name__=='__main__':
    RUN.mkdir(exist_ok=True,parents=True)
    DEST.mkdir(exist_ok=True,parents=True)
    meta=RUN/'repo.json'
    if not meta.exists():
        r=requests.get(f'https://huggingface.co/api/models/{REPO}/revision/{REV}?blobs=true',timeout=30)
        r.raise_for_status()
        meta.write_bytes(r.content)
    j=json.loads(meta.read_text(encoding='utf8'))
    assert j['sha']==REV and j['id']==REPO
    data={f['rfilename']:f for f in j['siblings']}
    weight=data['model.safetensors']
    assert weight['lfs']['sha256']=='38fc7fc51c5e776e840414b6fd443962e9411b9654888fd7913e4da643cb857c'
    size=weight['size']
    dst=DEST/'model.safetensors'
    with concurrent.futures.ThreadPoolExecutor(9) as pool:
        jobs=[] if verify(dst,weight) else [pool.submit(part,i) for i in range((size+PIECE-1)//PIECE)]
        for name,info in data.items():
            if name.startswith('.') or name=='model.safetensors':continue
            f=DEST/name
            if verify(f,info):continue
            f.parent.mkdir(exist_ok=True,parents=True)
            old=Path('models/qwen')/name
            if verify(old,info):shutil.copyfile(old,f)
            else:
                r=requests.get(f'https://huggingface.co/{REPO}/resolve/{REV}/{name}',timeout=35)
                r.raise_for_status()
                f.write_bytes(r.content)
            assert verify(f,info),name
        if jobs:
            tmp=DEST/'model.partial'
            with tmp.open('wb') as f:
                for job in jobs:
                    with job.result().open('rb') as src:shutil.copyfileobj(src,f)
            assert verify(tmp,weight)
            tmp.replace(dst)
            for job in jobs:job.result().unlink()
    print('verified',flush=True)
