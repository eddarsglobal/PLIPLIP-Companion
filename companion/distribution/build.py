"""Build and smoke-test only on the target OS/architecture."""
import pathlib,os,sys,subprocess,shutil,platform,tarfile,json,time,urllib.request
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import release_update as updater
from collect_notices import collect
from audit_native import audit, windows_external_runtime
external="--external-engine" in sys.argv
target=updater.platform_id()
assert target in ("windows-x64","windows-arm64","linux-x64","linux-arm64","macos-x64","macos-arm64")
os.chdir(ROOT)
folder=ROOT/"build"/("external-release" if external else "release")/target;folder.mkdir(parents=True,exist_ok=True)
dist=folder/"dist"
(folder/"native-consent.json").unlink(missing_ok=True)
notices=collect(folder/"notices")
shutil.copytree(ROOT/"distribution"/"rust-notices",notices/"rust",dirs_exist_ok=True)
args=[sys.executable,"-m","PyInstaller","--noconfirm","--clean","--name","PLIPLIP Companion" if sys.platform=="darwin" else "pliplip-companion","--distpath",str(dist),"--workpath",str(folder/"work"),"--specpath",str(folder),"--collect-all","yt_dlp"]
# Chocolatey puts launcher shims on PATH, not redistributable engine binaries.
if external:
 binaries=[]
elif sys.platform=="win32":
 tools=pathlib.Path(os.environ.get("ChocolateyInstall",r"C:\ProgramData\chocolatey"))/"lib"/"ffmpeg"/"tools"
 pairs=[p for p in tools.rglob("ffmpeg.exe") if p.stat().st_size>1000000 and p.with_name("ffprobe.exe").is_file() and p.with_name("ffprobe.exe").stat().st_size>1000000]
 if len(pairs)!=1:raise RuntimeError(f"Expected one native FFmpeg pair, found {len(pairs)}")
 binaries=[pairs[0],pairs[0].with_name("ffprobe.exe")]
else:
 binaries=[shutil.which(name) for name in ("ffmpeg","ffprobe")]
# The non-interactive application does not need GNU Readline. Exclude its
# Python extension and let the native inventory check confirm it is absent.
args+=["--exclude-module","readline"]
args+=["--add-data",str(notices)+os.pathsep+"notices"]
for path in binaries:
 if not path:raise SystemExit("Missing FFmpeg engine")
 subprocess.run([str(path),"-version"],check=True,timeout=20,stdout=subprocess.DEVNULL)
 args+=["--add-binary",str(path)+os.pathsep+"."]
if sys.platform=="darwin":args+=["--onedir","--windowed","--icon",str(ROOT/"pliplip.icns"),"--osx-bundle-identifier","com.pliplip.companion"]
else:args+=["--onefile"]+(["--windowed","--icon",str(ROOT/"pliplip.ico")] if sys.platform=="win32" else [])
args+=[str(ROOT/"desktop.py")]
subprocess.run(args,check=True)
toc=next((folder/"work").rglob("Analysis-00.toc"))
external_windows=sys.platform=="win32" and external
audit(toc,notices/"native",external_windows)
# Do not redistribute Microsoft system/runtime DLLs with the free external-engine build.
# Supported Windows systems must provide the official VC++ runtime independently.
if external_windows:
 spec=folder/"pliplip-companion.spec"
 code=spec.read_text(encoding="utf-8")
 marker="pyz = PYZ(a.pure)"
 if code.count(marker)!=1:raise RuntimeError("Unexpected generated spec; refusing runtime exclusion")
 code=code.replace(marker,'from pathlib import PureWindowsPath\ndef ms_external(name):\n    name=PureWindowsPath(name).name.lower()\n    return name.startswith(("api-ms-win-", "vcruntime")) or name in ("ucrtbase.dll", "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "concrt140.dll")\na.binaries=[entry for entry in a.binaries if not ms_external(entry[0])]\na.datas=[entry for entry in a.datas if not ms_external(entry[0])]\n'+marker)
 spec.write_text(code,encoding="utf-8")
 (notices/"WINDOWS_EXTERNAL_RUNTIME.txt").write_text("Windows 10/11 x64: Microsoft Visual C++ Redistributable must be installed separately from Microsoft. https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist ; FFmpeg and ffprobe separately from their official distributors.",encoding="utf-8")
 subprocess.run([sys.executable,"-m","PyInstaller","--noconfirm","--clean","--distpath",str(dist),"--workpath",str(folder/"work"),str(spec)],check=True)
else:
 subprocess.run(args,check=True)
second=audit(next((folder/"work").rglob("Analysis-00.toc")),folder/"native-recheck",external_windows)
first=json.loads((notices/"native"/"native-inventory.json").read_text())
if second!=first:raise RuntimeError("Native inventory changed during packaging")
payload=dist/("PLIPLIP Companion.app" if sys.platform=="darwin" else "pliplip-companion.exe" if sys.platform=="win32" else "pliplip-companion")
exe=updater.command(payload)
if external_windows:
 from PyInstaller.archive.readers import CArchiveReader
 forbidden=[name for name in CArchiveReader(str(exe)).toc if windows_external_runtime(name)]
 if forbidden:raise RuntimeError(f"Microsoft runtime still embedded: {forbidden}")
report=folder/"self-test.json"
report.unlink(missing_ok=True)
result=subprocess.run([str(exe),"--runtime-test-report" if external else "--self-test-report",str(report)],timeout=120)
print(report.read_text() if report.is_file() else "No self-test report written",flush=True)
result.check_returncode()
engine_test=not external
if external and shutil.which("ffmpeg") and shutil.which("ffprobe"):
 engine_report=folder/"external-engine-test.json"
 subprocess.run([str(exe),"--self-test-report",str(engine_report)],check=True,timeout=120)
 engine_test=json.loads(engine_report.read_text()).get("ok") is True
if not report.is_file() or not json.loads(report.read_text()).get("ok"):raise RuntimeError("Engine self-test missing or failed")
# Validate installation and launch in a disposable runner account.
installed=updater.install_target()
if installed.exists():raise SystemExit("Smoke test requires a clean runner, not an existing installation")
installed.parent.mkdir(parents=True,exist_ok=True)
if payload.is_dir():shutil.copytree(payload,installed,symlinks=True)
else:shutil.copy2(payload,installed)
proc=subprocess.Popen([str(updater.command(installed))],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
 for _ in range(60):
  try:
   req=urllib.request.Request("http://127.0.0.1:18767/session",data=b"{}",headers={"Origin":"https://pliplip.com","Content-Type":"application/json"})
   state=json.load(urllib.request.urlopen(req,timeout=2))
   assert state["connected"] is False and state["media_options"] is True
   break
  except (OSError,ValueError):time.sleep(1)
 else:raise RuntimeError("Installed companion listener unavailable")
 if os.environ.get("GITHUB_ACTIONS")=="true" and sys.platform in ("win32","linux","darwin"):
  subprocess.run([sys.executable,str(ROOT/"distribution"/"consent_native_ci.py"),str(folder/"native-consent.json")],check=True,timeout=170)
finally:
 if sys.platform=="win32" and proc.poll() is None:
  subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 else:proc.terminate()
 try:proc.wait(15)
 except subprocess.TimeoutExpired:proc.kill();proc.wait()
 # Windows may retain the one-file executable briefly while its own child
 # exits and antivirus scans the just-created temporary bundle.
 for attempt in range(30):
  try:
   if installed.is_dir():shutil.rmtree(installed)
   else:installed.unlink(missing_ok=True)
   break
  except PermissionError:
   if sys.platform!="win32" or attempt==29:raise
   time.sleep(1)
out=folder/("pliplip-"+target+"-"+updater.VERSION+(".exe" if sys.platform=="win32" else ".tar.gz"))
if sys.platform=="win32":shutil.copy2(payload,out)
else:
 with tarfile.open(out,"w:gz") as archive:archive.add(payload,arcname=payload.name)
(folder/"qualification.json").write_text(json.dumps({"platform":target,"version":updater.VERSION,"architecture":platform.machine(),"engine_self_test":engine_test,"runtime_self_test":True,"external_ffmpeg":external,"installed_listener":True,"interactive_consent":(folder/"native-consent.json").exists(),"public_release_approved":False,"sha256":updater.digest(out),"size":out.stat().st_size},indent=2))
print(out)
