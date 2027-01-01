"""Offline build & optional real window smoke test for the local .sb3 corpus."""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import tempfile

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / 'out' / 'CppGames'
SOURCES = ('loader.hpp', 'pixels.hpp', 'ob_runtime.hpp', 'main.cpp', 'Makefile')


def compile_game(source, dest, reuse):
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        folder = Path(tmp)
        subprocess.run([sys.executable, 'oneblock-cc', source, '-t', 'cpp', '-o', folder],
                       cwd=BASE, check=True, timeout=240)
        report = json.loads((folder / 'lowering-report.json').read_text())
        assert report['can_emit_output']
        fingerprint = tuple(hashlib.sha256((folder / f).read_bytes()).digest() for f in SOURCES)
        # The generated player's executable is independent of program.ob and assets.
        if fingerprint not in reuse:
            subprocess.run(['make', 'gui'], cwd=folder, check=True, timeout=180)
            reuse[fingerprint] = dest / 'game'
        else:
            shutil.copy2(reuse[fingerprint], folder / 'game')
        (folder / 'play.command').write_text('#!/bin/sh\nset -e\ncd "$(dirname "$0")"\nexec ./game\n')
        (folder / 'play.command').chmod(0o755)
        if dest.exists():
            raise FileExistsError(dest)
        folder.rename(dest)
    return report['summary']


def launch(dest):
    from PIL import Image
    result = {'name':dest.name, 'exit':None, 'frame60':False}
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        snap = Path(tmp)/'frame60.png'
        with tempfile.TemporaryFile(dir=OUT) as log:
            try:
                r = subprocess.run([dest/'game'], cwd=dest, stdout=log, stderr=subprocess.STDOUT,
                                   env=dict(os.environ, OB_CAPTURE=str(snap)), timeout=22)
                result['exit'] = r.returncode
            except subprocess.TimeoutExpired:
                result['exit'] = 'timeout'
            log.seek(0)
            warnings=collections.Counter()
            errors=[]
            for line in log:
                s=line.decode(errors='replace').strip()
                if s.startswith('4108: '):warnings[s[6:]]+=1
                if 'frame=60 fps=' in s:result['timing']=s[s.index('frame=60 fps='):][:50]
                if s.startswith(('WARNING:', 'ERROR:', 'FATAL:', 'libc++abi:','what():')):errors.append(s[:160])
            result['runtime_4108']=warnings
            result['errors']=list(dict.fromkeys(errors))[:4]
        if snap.exists():
            with Image.open(snap) as img:
                img.load(); result.update(frame60=img.size==(480,360),rgb_colors=len(set(img.convert('RGB').getdata())))
            shutil.copyfile(snap,dest/'frame60.png')
    result['seconds']=round(time.monotonic()-start,2)
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--run',action='store_true',help='open each window, capture frame 60 and close at 95')
    ap.add_argument('--reuse',action='store_true',help='use previous builds, do not replace them')
    opts=ap.parse_args()
    OUT.mkdir(parents=True,exist_ok=True)
    sources=sorted((BASE.parent/'fixtures').glob('*.sb3'))
    if not sources:sys.exit('No fixtures')
    cache={};built=[];failures=[]
    for n,source in enumerate(sources,1):
        dest=OUT/f'{n:02} {source.stem.strip()}'
        try:
            if opts.reuse:
                report=json.loads((dest/'lowering-report.json').read_text())['summary']
            else:
                report=compile_game(source,dest,cache)
            built.append(dest);print('built',n,report,flush=True)
        except Exception as e:
            failures.append((n,type(e).__name__));print('FAILED',n,type(e).__name__,flush=True)
    if opts.run:
        with (OUT/'results.jsonl').open('w') as log:
            for dest in built:
                result=launch(dest);print(json.dumps(result,ensure_ascii=False),file=log,flush=True)
                print(dest.name[:2],result['exit'],result['frame60'],result.get('rgb_colors'),result['seconds'],result['errors'][:1],flush=True)
    print(f'{len(built)}/{len(sources)} built; {len(cache)} unique native builds',flush=True)
    if failures:sys.exit(1)


if __name__=='__main__':main()
