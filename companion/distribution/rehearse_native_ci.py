"""Disposable native GitHub Actions runner: test staged replacement and relaunch.
This uses a temporary trust key and the same-version executable as the prior
installation; it is not an OS signing check or a historical upgrade claim.
"""
import base64
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import release_update as u

def main(folder):
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("RUNNER_ENVIRONMENT")!="github-hosted":
        raise RuntimeError("Only disposable GitHub-hosted CI runners")
    target=u.install_target()
    assert not target.exists() and not target.is_symlink()
    with socket.socket() as test:
        assert test.connect_ex(("127.0.0.1",18767)) != 0
    q=json.loads((folder/"qualification.json").read_text())
    archive=next(folder.glob("pliplip-*"+(".exe" if sys.platform=="win32" else ".tar.gz")))
    assert q["sha256"]==u.digest(archive) and q["size"]==archive.stat().st_size
    target.parent.mkdir(parents=True,exist_ok=True)
    old=u.extract(folder,archive)
    if old.is_dir():shutil.copytree(old,target,symlinks=True)
    else:shutil.copy2(old,target)
    key=Ed25519PrivateKey.generate()
    pub=key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
    payload={"version":u.VERSION,"expires":int(time.time())+3600,"artifacts":{
        u.platform_id():{"name":archive.name,"sha256":u.digest(archive),"size":archive.stat().st_size}}}
    manifest=json.dumps({"payload":payload,"signature":base64.b64encode(key.sign(u.canonical(payload))).decode()}).encode()
    verify=u.verify_manifest
    u.verify_manifest=lambda raw:verify(raw,key=pub)
    assert u.verify_manifest(manifest)==payload
    # Simulate previous-version metadata, with the actual candidate as prior
    # executable, and feed the genuine download/stage logic from local bytes.
    current=u.VERSION
    u.VERSION="2.1.99"
    u.installed_here=lambda:True
    u.fetch=lambda name,limit:io.BytesIO(manifest) if name=="manifest.json" else archive.open("rb") if name==archive.name else None
    stage,_=u.stage_release()
    u.VERSION=current
    processes=[]
    popen=subprocess.Popen
    def capture(*args,**kwargs):
        p=popen(*args,**kwargs);processes.append(p);return p
    u.subprocess.Popen=capture
    try:
        assert u.apply_release(stage)
        backup=target.with_name(target.name+".previous-"+stage.name)
        assert backup.exists()
        if target.is_file():assert u.digest(backup)==u.digest(target)
        else:assert u.digest(u.command(backup))==u.digest(u.command(target))
        request=urllib.request.Request("http://127.0.0.1:18767/session",data=b"{}",headers={"Origin":"https://pliplip.com","Content-Type":"application/json"})
        for _ in range(60):
            try:
                with urllib.request.urlopen(request,timeout=2) as res:state=json.load(res)
                if state["media_options"] is True and not state["connected"]:break
            except OSError:time.sleep(1)
        else:raise RuntimeError("Replacement listener did not start")
        report={"platform":u.platform_id(),"scope":"same-version native binary; simulated previous metadata; ephemeral signature and local asset transport",
                "verified_stage":True,"replacement":True,"backup":True,"listener":True,"ffmpeg_ready":state.get("ffmpeg_ready"),
                "historical_upgrade":False,"public_release_approved":False}
        (folder/"native-update-rehearsal.json").write_text(json.dumps(report,indent=2))
        print(json.dumps(report))
    finally:
        u.subprocess.Popen=popen
        for proc in processes:
            if proc.poll() is None:
                if sys.platform=="win32":subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],check=False)
                else:proc.terminate()
            try:proc.wait(timeout=15)
            except subprocess.TimeoutExpired:proc.kill()
if __name__=="__main__":main(Path(sys.argv[1]).resolve())
