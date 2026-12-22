"""Authenticated, idle-only updates for per-user companion installations."""
import base64, hashlib, json, os, platform, re, shutil, socket, subprocess, sys, tarfile, tempfile, time, urllib.request
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from release_key import RELEASE_PUBLIC_KEY

VERSION="2.2.0"
BASE="https://pliplip.com/companion-releases/"
MAX_ASSET=256*1024*1024
MAX_EXPANDED=768*1024*1024

def platform_id():
    arch=platform.machine().lower()
    arch="arm64" if arch in ("arm64","aarch64") else "x64" if arch in ("amd64","x86_64") else None
    osname={"darwin":"macos","win32":"windows","linux":"linux"}.get(sys.platform)
    return osname+"-"+arch if osname and arch else None

def version(v):
    if not isinstance(v,str) or not re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}",v):raise ValueError("Invalid version")
    return tuple(map(int,v.split(".")))

def canonical(data):
    return json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()

def verify_manifest(raw,key=RELEASE_PUBLIC_KEY,now=None):
    if len(raw)>65536:raise ValueError("Manifest too large")
    envelope=json.loads(raw)
    payload=envelope["payload"]
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(base64.b64decode(envelope["signature"],validate=True),canonical(payload))
    version(payload["version"])
    now=time.time() if now is None else now
    if not isinstance(payload["expires"],int) or not now<payload["expires"]<=now+366*86400:raise ValueError("Expired or invalid manifest")
    for target,asset in payload["artifacts"].items():
        if target not in ("windows-x64","windows-arm64","linux-x64","linux-arm64","macos-x64","macos-arm64"):raise ValueError("Unknown platform")
        if not re.fullmatch(r"pliplip-"+re.escape(target)+r"-"+re.escape(payload["version"])+r"\.(exe|tar\.gz)",asset["name"]):raise ValueError("Invalid asset name")
        if not re.fullmatch(r"[a-f0-9]{64}",asset["sha256"]) or type(asset["size"]) is not int or not 0<asset["size"]<=MAX_ASSET:raise ValueError("Invalid asset")
    return payload

def fetch(name,limit):
    if not re.fullmatch(r"[a-zA-Z0-9.-]+",name) or name in (".",".."):raise ValueError("Invalid filename")
    url=BASE+name
    r=urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"PLIPLIP-Companion/"+VERSION}),timeout=20)
    if r.geturl()!=url:r.close();raise ValueError("Unexpected update redirect")
    return r

def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def validate_file(path,asset):
    if path.stat().st_size!=asset["size"] or digest(path)!=asset["sha256"]:raise ValueError("Update integrity mismatch")

def update_root():
    p=Path.home()/".pliplip-updates";p.mkdir(mode=0o700,exist_ok=True)
    if p.is_symlink():raise ValueError("Unsafe update location")
    return p

def install_target():
    if sys.platform=="darwin":return Path.home()/"Applications"/"PLIPLIP Companion.app"
    if sys.platform=="win32":return Path(os.environ["LOCALAPPDATA"])/"PLIPLIP"/"PLIPLIP Companion.exe"
    return Path.home()/".local"/"bin"/"pliplip-companion"

def installed_here():
    if not getattr(sys,"frozen",False):return False
    target=install_target()
    exe=Path(sys.executable).absolute()
    return exe==target if sys.platform!="darwin" else target in exe.parents

def stage_release():
    if not installed_here():return None
    with fetch("manifest.json",65536) as r:raw=r.read(65537)
    payload=verify_manifest(raw)
    asset=payload["artifacts"].get(platform_id())
    if not asset or version(payload["version"])<=version(VERSION):return None
    stage=Path(tempfile.mkdtemp(prefix="release-",dir=update_root()))
    try:
        path=stage/asset["name"];total=0
        with fetch(asset["name"],asset["size"]) as r,path.open("xb") as f:
            while chunk:=r.read(1024*1024):
                total+=len(chunk)
                if total>asset["size"]:raise ValueError("Oversized update")
                f.write(chunk)
        validate_file(path,asset);(stage/"manifest.json").write_bytes(raw)
        return stage,extract(stage,path)
    except BaseException:shutil.rmtree(stage,ignore_errors=True);raise

def extract(stage,path):
    if sys.platform=="win32":return path
    unpack=stage/"unpacked";unpack.mkdir()
    with tarfile.open(path,"r:gz") as archive:
        members=archive.getmembers()
        if len(members)>20000 or sum(m.size for m in members)>MAX_EXPANDED:raise ValueError("Oversized archive")
        if any(not (m.isfile() or m.isdir() or m.issym() or m.islnk()) for m in members):raise ValueError("Unsupported archive member")
        archive.extractall(unpack,filter="data")
    result=unpack/("PLIPLIP Companion.app" if sys.platform=="darwin" else "pliplip-companion")
    if result.is_symlink() or not result.exists():raise ValueError("Missing update application")
    return result

def command(payload):
    return payload/"Contents/MacOS/PLIPLIP Companion" if sys.platform=="darwin" else payload

def apply_release(path):
    stage=Path(path).resolve()
    if stage.parent!=update_root().resolve() or not stage.name.startswith("release-"):raise ValueError("Invalid stage")
    payload=verify_manifest((stage/"manifest.json").read_bytes())
    if payload["version"]!=VERSION:raise ValueError("Wrong installer version")
    asset=payload["artifacts"][platform_id()];archive=stage/asset["name"];validate_file(archive,asset)
    # Re-extract the verified archive into a fresh private directory before copying.
    if sys.platform=="win32":source=archive
    else:
        verified=stage/"verified";verified.mkdir();source=extract(verified,archive)
    target=install_target()
    if not target.exists() or target.is_symlink():raise ValueError("Existing managed installation required")
    # The previous process closes its own listener. Never terminate unrelated processes.
    for _ in range(60):
        try:
            with socket.create_connection(("127.0.0.1",18767),timeout=.2):pass
        except OSError:break
        time.sleep(.5)
    else:raise ValueError("Companion still running")
    new=target.with_name(target.name+".new-"+stage.name);old=target.with_name(target.name+".previous-"+stage.name)
    if new.exists() or old.exists():raise ValueError("Update path conflict")
    if source.is_dir():shutil.copytree(source,new,symlinks=True)
    else:shutil.copy2(source,new)
    try:
        # Windows can hold the executable briefly after the listening socket closes.
        for attempt in range(60):
            try:os.replace(target,old);break
            except PermissionError:
                if attempt==59:raise
                time.sleep(.5)
        try:os.replace(new,target)
        except BaseException:os.replace(old,target);raise
        try:subprocess.Popen([str(command(target))],env={**os.environ,"PYINSTALLER_RESET_ENVIRONMENT":"1"})
        except BaseException:
            os.replace(target,new);os.replace(old,target);raise
    except BaseException:raise
    # Retain exactly this previous installation for recovery; no blanket deletion.
    return True
