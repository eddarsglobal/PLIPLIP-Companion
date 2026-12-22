"""Exercise actual native prompts on a disposable installed candidate."""
import concurrent.futures
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

def post(path, token=None, origin="https://pliplip.com"):
    headers={"Origin":origin,"Content-Type":"application/json"}
    if token:headers["X-PLIPLIP-Companion"]=token
    req=urllib.request.Request("http://127.0.0.1:18767"+path,data=b"{}",headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=70) as r:return r.status,json.load(r)
    except urllib.error.HTTPError as e:return e.code,json.load(e)

def click_windows(allow):
    user=ctypes.windll.user32
    user.FindWindowW.restype=ctypes.c_void_p
    user.GetDlgItem.argtypes=(ctypes.c_void_p,ctypes.c_int)
    user.GetDlgItem.restype=ctypes.c_void_p
    user.SendMessageW.argtypes=(ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_ssize_t)
    for _ in range(100):
        hwnd=user.FindWindowW("#32770","PLIPLIP Companion")
        if hwnd:
            id=6 if allow else 7
            btn=user.GetDlgItem(hwnd,id)
            if btn:
                user.SendMessageW(btn,0x00F5,0,0) # native BM_CLICK
                return
        time.sleep(.2)
    raise RuntimeError("Native Windows prompt not found")

def click_linux(allow):
    for _ in range(100):
        p=subprocess.run(["xdotool","search","--onlyvisible","--name","^PLIPLIP Companion$"],capture_output=True,text=True)
        if p.returncode==0 and p.stdout.strip():
            wid=p.stdout.splitlines()[-1]
            g=subprocess.check_output(["xdotool","getwindowgeometry","--shell",wid],text=True)
            data=dict(line.split("=",1) for line in g.splitlines() if "=" in line)
            w,h=int(data["WIDTH"]),int(data["HEIGHT"])
            # Tk layout: two equal buttons centred horizontally in the bottom row.
            subprocess.run(["xdotool","mousemove","--window",wid,str(w//2+(55 if allow else -55)),str(h-30),"click","1"],check=True)
            return
        time.sleep(.2)
    raise RuntimeError("Native Linux prompt not found")

def click_macos(allow):
    label="Autoriser" if allow else "Refuser"
    script='tell application "System Events"\nrepeat 100 times\ntry\ntell process "osascript"\nclick button "'+label+'" of window 1\nreturn\nend tell\nend try\ndelay 0.2\nend repeat\nerror "Native macOS prompt unavailable"\nend tell'
    subprocess.run(["osascript","-e",script],check=True,timeout=30)

def test(click):
    assert post("/session")[1]["connected"] is False
    assert post("/inspect")[0]==403
    assert post("/connect",origin="https://invalid.example")[0]==403
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(post,"/connect")
        click(False)
        code,body=future.result(timeout=70)
        assert code==403 and "token" not in body
        assert post("/session")[1]["connected"] is False
        future=pool.submit(post,"/connect")
        click(True)
        code,body=future.result(timeout=70)
        assert code==200 and body.get("token")
        assert post("/session",body["token"])[1]["connected"] is True
        assert post("/session")[1]["connected"] is False
    return {"native_denial":True,"native_approval":True,"foreign_origin_denied":True,"unauthenticated_denied":True}

if __name__=="__main__":
    if os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("RUNNER_ENVIRONMENT")!="github-hosted":
        raise RuntimeError("Disposable hosted runner only")
    click=click_windows if sys.platform=="win32" else click_linux if sys.platform.startswith("linux") else click_macos if sys.platform=="darwin" else None
    if click is None:raise RuntimeError("Manual native macOS test required")
    report=test(click)
    Path(sys.argv[1]).write_text(json.dumps(report,indent=2))
    print(report)

