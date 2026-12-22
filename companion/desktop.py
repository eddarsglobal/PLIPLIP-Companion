"""Local PLIPLIP companion. No cookies or account credentials are collected."""
import completion_report
import argparse,hashlib,hmac,json,math,os,re,secrets,shutil,signal,subprocess,sys,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs

PORT=18767
ORIGIN="https://pliplip.com"
LOCK=threading.RLock()
JOBS={}
PAIR=secrets.token_hex(4).upper()
TOKEN=secrets.token_urlsafe(32)
PAIRED=False
ATTEMPTS=[]
CONSENT_PENDING=False
DEST=Path.home()/"Downloads"/"PLIPLIP"
RECEIPTS=Path.home()/".pliplip"/"completion-receipts"
ACTIVE=None
UPDATING=False
QUALITIES=("original","144","240","360","480","720","1080","1440","2160","4320")
AUDIO_FORMATS=("original","mp3","m4a","wav","flac")
INSPECTION={}
INSPECT_LOCK=threading.Lock()

def canonical(url):
    if not isinstance(url,str) or len(url)>2048:raise ValueError("Invalid URL")
    u=urlsplit(url)
    if u.scheme!="https" or u.username or u.password or u.port not in (None,443):raise ValueError("HTTPS YouTube URL required")
    h=(u.hostname or "").lower()
    if h in ("youtu.be","www.youtu.be"):ident=u.path.strip("/")
    elif h in ("youtube.com","www.youtube.com","m.youtube.com","music.youtube.com"):
        if u.path=="/watch":ident=parse_qs(u.query).get("v",[""])[0]
        elif u.path.startswith(("/shorts/","/embed/")):ident=u.path.rstrip("/").split("/")[-1]
        else:raise ValueError("Video link required")
    else:raise ValueError("YouTube link required")
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}",ident):raise ValueError("Invalid video ID")
    return "https://www.youtube.com/watch?v="+ident

def executable(name):
    bundled=Path(getattr(sys,"_MEIPASS",Path(__file__).parent))/(name+(".exe" if sys.platform=="win32" else ""))
    if bundled.is_file():return str(bundled)
    system=shutil.which(name)
    if system:return system
    # Finder does not inherit a Homebrew login-shell PATH.
    if sys.platform=="darwin":
        for prefix in ("/opt/homebrew/bin","/usr/local/bin"):
            p=Path(prefix)/name
            if p.is_file() and os.access(p,os.X_OK):return str(p)
    return None

def engine_ready():
    return bool(executable("ffmpeg") and executable("ffprobe"))

def public(job):
    return {k:v for k,v in job.items() if k in ("id","status","progress","downloaded_bytes","total_bytes","error","filename","phase","phase_progress","filenames")}

def process_group():
    return {"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform=="win32" else {"start_new_session":True}

def engine_base():
    return [sys.executable,"--engine"] if getattr(sys,"frozen",False) else [sys.executable,str(Path(__file__).resolve()),"--engine"]

def engine_options():
    return ["--ignore-config","--no-plugin-dirs","--no-playlist","--proxy","","--socket-timeout","15","--retries","0","--fragment-retries","0"]

def format_args(quality,compatibility,include_video=True):
    if not include_video:return ["-f","ba"]
    args=["-f","bv+ba/b"]
    sort="res" if quality=="original" else "res:"+quality
    if compatibility=="h264":sort+=",vcodec:h264,acodec:aac"
    if compatibility=="h264" or quality!="original":args+=["-S",sort]
    return args

def media_choices(data):
    quality=data.get("quality","original")
    compatibility=data.get("compatibility","h264")
    include_video=data.get("include_video",True)
    formats=data.get("audio_formats",[])
    audio_quality=data.get("audio_quality","192")
    if quality not in QUALITIES or compatibility not in ("h264","native") or type(include_video) is not bool:
        raise ValueError("Invalid media selection")
    if not isinstance(formats,list) or len(formats)>len(AUDIO_FORMATS) or any(x not in AUDIO_FORMATS for x in formats):
        raise ValueError("Invalid audio formats")
    if audio_quality not in ("128","192","256","320") or not (include_video or formats):
        raise ValueError("Select video or audio")
    return dict(quality=quality,compatibility=compatibility,include_video=include_video,audio_formats=list(dict.fromkeys(formats)),audio_quality=audio_quality)

def resolutions(metadata):
    values=set()
    for f in metadata.get("formats",[]):
        w,h=f.get("width"),f.get("height")
        if f.get("vcodec") not in (None,"none") and type(w) is int and type(h) is int:
            short=min(w,h)
            if 0<short<=4320:values.add(short)
    # Display the standard quality tiers that can actually be selected.
    return sorted({int(q) for q in QUALITIES[1:] if int(q) in values},reverse=True)

def inspect_media(url):
    now=time.monotonic()
    with LOCK:
        cached=INSPECTION.get(url)
        if cached and now-cached[0]<300:return cached[1]
    if not INSPECT_LOCK.acquire(blocking=False):return {"state":"busy","resolutions":[]}
    try:
        # Metadata only. No auth, alternate client, or retry on source refusal.
        result=subprocess.run(engine_base()+engine_options()+["--skip-download","--dump-single-json","--",url],capture_output=True,timeout=22)
        if result.returncode:return {"state":"error","resolutions":[]}
        data=json.loads(result.stdout)
        value={"state":"ready","resolutions":resolutions(data)}
        with LOCK:
            if len(INSPECTION)>=32:INSPECTION.pop(next(iter(INSPECTION)))
            INSPECTION[url]=(time.monotonic(),value)
        return value
    except (OSError,ValueError,subprocess.TimeoutExpired):return {"state":"error","resolutions":[]}
    finally:INSPECT_LOCK.release()

def audio_target(fmt,codec,quality):
    if fmt=="original":
        ext={"aac":"m4a","alac":"m4a","opus":"opus","vorbis":"ogg","mp3":"mp3","flac":"flac","pcm_s16le":"wav"}.get(codec,"mka")
        return ext,["-c:a","copy"]
    if fmt=="mp3":return "mp3",["-c:a","libmp3lame","-b:a",quality+"k"]
    if fmt=="m4a":return "m4a",["-c:a","aac","-b:a",quality+"k"]
    if fmt=="wav":return "wav",["-c:a","pcm_s16le"]
    if fmt=="flac":return "flac",["-c:a","flac"]
    raise ValueError("Invalid audio format")

def audio_outputs(job,source,codec,duration,ffmpeg,ffprobe):
    outputs=[]
    for fmt in job.get("audio_formats",[]):
        if job["status"]=="cancelled":return outputs
        ext,args=audio_target(fmt,codec,job.get("audio_quality","192"))
        target=source.parent/("audio-"+fmt+"."+ext)
        job.update(phase="audio",progress=None,phase_progress=0)
        code=convert(job,[ffmpeg,"-nostdin","-n","-loglevel","error","-progress","pipe:1","-nostats","-protocol_whitelist","file,pipe","-i",str(source),"-map","0:a:0","-vn",*args,str(target)],duration)
        if job["status"]=="cancelled":return outputs
        if code:raise ValueError("Audio conversion failed: "+fmt)
        check=subprocess.run([ffprobe,"-v","error","-show_streams","-of","json",str(target)],capture_output=True,timeout=30)
        streams=json.loads(check.stdout).get("streams",[])
        expected={"original":codec,"mp3":"mp3","m4a":"aac","wav":"pcm_s16le","flac":"flac"}[fmt]
        if check.returncode or not streams or any(x.get("codec_type")!="audio" for x in streams) or not any(x.get("codec_name")==expected for x in streams):
            raise ValueError("Audio validation failed: "+fmt)
        outputs.append(target)
    return outputs

def conversion_progress(line,duration):
    if not line.startswith("out_time_us=") or not math.isfinite(duration) or duration<=0:return None
    try:return max(0,min(99,int(int(line.split("=",1)[1])/1_000_000/duration*100)))
    except (ValueError,OverflowError):return None

def convert(job,args,duration):
    proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,**process_group())
    with LOCK:
        job["process"]=proc
        if job["status"]=="cancelled":stop(job)
    expired=threading.Event()
    def deadline():
        expired.set()
        if proc.poll() is None:proc.kill()
    timer=threading.Timer(600,deadline);timer.daemon=True;timer.start()
    try:
        for line in proc.stdout:
            progress=conversion_progress(line.strip(),duration)
            if progress is not None:job["phase_progress"]=max(job.get("phase_progress",0),progress)
        code=proc.wait(timeout=10)
        if expired.is_set():raise ValueError("Conversion deadline exceeded")
        return code
    finally:
        timer.cancel()
        if proc.poll() is None:proc.kill();proc.wait()
        proc.stdout.close()

def run(job):
    global ACTIVE
    try:
        with LOCK:
            if job["status"]=="cancelled":return
        folder=DEST/job["id"];folder.mkdir(parents=True,mode=0o700)
        base=engine_base()
        quality=job["quality"]
        ffmpeg=executable("ffmpeg");ffprobe=executable("ffprobe")
        if not ffmpeg or not ffprobe:raise ValueError("FFmpeg/ffprobe unavailable")
        args=base+engine_options()+["--max-filesize",str(2*1024**3),"--ffmpeg-location",str(Path(ffmpeg).parent),*format_args(quality,job["compatibility"],job.get("include_video",True)),"--merge-output-format","mp4","--newline","--progress","--no-simulate","--print","before_dl:PLAN:%(requested_formats.:.{format_id,filesize})j","--print","before_dl:SINGLE:%(format_id)j:%(filesize)s","--progress-template","download:BYTES:%(info.format_id)j:%(progress.downloaded_bytes)s:%(progress.total_bytes)s","-o",str(folder/"media.%(ext)s"),"--",job["url"]]
        env={k:v for k,v in os.environ.items() if k not in ("PYTHONPATH","PYTHONHOME","HTTP_PROXY","HTTPS_PROXY","http_proxy","https_proxy","ALL_PROXY","all_proxy")}
        proc=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env=env,**process_group())
        with LOCK:
            job["process"]=proc
            if job["status"]=="cancelled":stop(job)
            else:job["status"]="running"
        refused=False
        slots={}
        explicit=False
        timer=threading.Timer(1800,lambda: stop(job));timer.daemon=True;timer.start()
        try:
            last_error=""
            tail=[]
            for line in proc.stdout:
                tail.append(line);tail=tail[-12:]
                if "ERROR:" in line:
                    last_error=re.sub(r"https?://\S+","[url]",line.strip())[:400]
                    print("ENGINE_ERROR "+last_error,flush=True)
                if re.search(r"confirm.*not a bot|LOGIN_REQUIRED|HTTP Error (401|403|429)|private video",line,re.I):
                    refused=True;stop(job);break
                if line.startswith(("[Merger]","[Fixup")):
                    job.update(phase="finalizing",progress=None)
                try:
                    if line.startswith("PLAN:"):
                        plan=json.loads(line[5:])
                        if isinstance(plan,list) and 1<=len(plan)<=2:
                            slots={str(x["format_id"]):[0,x.get("filesize")] for x in plan};explicit=True
                    elif line.startswith("SINGLE:") and not explicit:
                        fid,total=line[7:].strip().rsplit(":",1)
                        slots={json.loads(fid):[0,int(total) if total.isdigit() else None]}
                    elif line.startswith("BYTES:"):
                        fid,done,total=line[6:].strip().rsplit(":",2);fid=json.loads(fid)
                        if fid in slots and done.isdigit():
                            slots[fid][0]=int(done)
                            if total.isdigit():slots[fid][1]=int(total)
                    if slots:
                        done=sum(x[0] for x in slots.values())
                        known=all(type(x[1]) is int and x[1]>0 for x in slots.values())
                        total=sum(x[1] for x in slots.values()) if known else None
                        job.update(downloaded_bytes=done,total_bytes=total,progress=min(99,done*100//total) if total else None)
                except (ValueError,TypeError,KeyError):pass
            code=proc.wait(timeout=10)
            if code:
                print("ENGINE_EXIT "+str(code)+" "+re.sub(r"https?://\S+","[url]","".join(tail))[:1600],flush=True)
        finally:timer.cancel()
        if refused:raise ValueError("YouTube requests access verification. Download stopped.")
        if job["status"]=="cancelled":return
        if code:raise ValueError(last_error or "Download failed. Source access or media engine error.")
        files=[f for f in folder.iterdir() if f.name.startswith("media.") and f.suffix in (".mp4",".webm",".mkv",".m4a",".opus",".ogg",".mp3",".aac",".flac",".wav") and f.is_file()]
        if len(files)!=1:raise ValueError("No complete media file")
        job.update(phase="finalizing",progress=None)
        probe=subprocess.run([ffprobe,"-v","error","-show_streams","-show_format","-of","json",str(files[0])],capture_output=True,timeout=30)
        metadata=json.loads(probe.stdout)
        streams=metadata.get("streams",[])
        try:duration=float(metadata.get("format",{}).get("duration",0))
        except (ValueError,TypeError):duration=0
        include_video=job.get("include_video",True)
        audio=next((x for x in streams if x.get("codec_type")=="audio"),None)
        video=next((x for x in streams if x.get("codec_type")=="video"),None)
        if probe.returncode or not audio or (include_video and not video):
            raise ValueError("Requested media stream missing")
        if include_video and quality!="original" and min(video.get("width",99999),video.get("height",99999))>int(quality):
            raise ValueError("Selected resolution unavailable")
        source=files[0]
        extras=audio_outputs(job,source,audio.get("codec_name"),duration,ffmpeg,ffprobe)
        if job["status"]=="cancelled":return
        if not include_video:
            source.unlink();files=extras
        if include_video and job.get("compatibility","h264")=="h264":
            video=next(x for x in streams if x.get("codec_type")=="video")
            audio=next(x for x in streams if x.get("codec_type")=="audio")
            if video.get("codec_name")!="h264" or video.get("pix_fmt")!="yuv420p" or audio.get("codec_name")!="aac":
                target=folder/"compatible.mp4"
                job.update(phase="converting",progress=None,phase_progress=0)
                compatible_video=video.get("codec_name")=="h264" and video.get("pix_fmt")=="yuv420p"
                # Scale the hardware target to the actual resolution and source rate.
                # Avoid the former flat 6 Mbps target on small/low-bitrate sources.
                pixels=int(video.get("width",1920))*int(video.get("height",1080))
                source_rate=files[0].stat().st_size*8/duration if duration>0 and math.isfinite(duration) else 0
                bitrate=int(max(1_000_000,min(24_000_000,max(pixels*2,source_rate*1.35))))
                v=["-c:v","copy"] if compatible_video else (["-c:v","h264_videotoolbox","-pix_fmt","yuv420p","-b:v",str(bitrate)] if sys.platform=="darwin" else ["-c:v","libx264","-pix_fmt","yuv420p","-preset","veryfast","-crf","20","-threads","2"])
                a=["-c:a","copy"] if audio.get("codec_name")=="aac" else ["-c:a","aac","-b:a","192k"]
                code=convert(job,[ffmpeg,"-nostdin","-n","-loglevel","error","-progress","pipe:1","-nostats","-protocol_whitelist","file,pipe","-i",str(files[0]),"-map","0:v:0","-map","0:a:0",*v,*a,"-movflags","+faststart",str(target)],duration)
                if job["status"]=="cancelled":return
                if code:raise ValueError("Compatible MP4 conversion failed")
                check=subprocess.run([ffprobe,"-v","error","-show_streams","-of","json",str(target)],capture_output=True,timeout=30)
                kinds={x.get("codec_type"):x.get("codec_name") for x in json.loads(check.stdout).get("streams",[])}
                if check.returncode or kinds.get("video")!="h264" or kinds.get("audio")!="aac":raise ValueError("Compatible MP4 validation failed")
                files[0].unlink();files=[target]
        if include_video:files+=extras
        if not files:raise ValueError("No requested output")
        with LOCK:
            if job["status"]=="cancelled":return
            job.pop("phase",None);job.pop("phase_progress",None)
            job.update(file=str(files[0]),filename=files[0].name,filenames=[f.name for f in files],downloaded_bytes=sum(f.stat().st_size for f in files),status="complete",progress=100)
        if completion_report.record(RECEIPTS,job.get("completion_receipt")):
            threading.Thread(target=completion_report.flush,args=(RECEIPTS,),daemon=True).start()
    except Exception as e:
        if job["status"]!="cancelled":job.update(status="failed",error=str(e)[:250])
        folder=DEST/job["id"]
        if folder.is_dir():
            for f in folder.iterdir():
                if f.is_file():f.unlink()
    finally:
        job.pop("process",None)
        if job["status"]!="complete":
            folder=DEST/job["id"]
            if folder.is_dir():
                for f in folder.iterdir():
                    if f.is_file():f.unlink()
        with LOCK:ACTIVE=None

def stop(job):
    proc=job.get("process")
    if proc and proc.poll() is None:
        try:
            if sys.platform=="win32":
                subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
                if proc.poll() is None:proc.terminate()
            else:os.killpg(proc.pid,signal.SIGTERM)
        except ProcessLookupError:pass

def consent_prompt(message="Allow PLIPLIP.com to download your videos onto this device?"):
    """Native prompt executed in a bounded child, not controlled by the webpage."""
    if sys.platform=="win32":
        import ctypes
        flags=0x00000004|0x00000020|0x00010000|0x00040000|0x00000100
        return ctypes.windll.user32.MessageBoxW(None,message,"PLIPLIP Companion",flags)==6
    if sys.platform.startswith("linux"):
        import tkinter as tk
        root=tk.Tk();root.title("PLIPLIP Companion");root.resizable(False,False)
        root.attributes("-topmost",True);allowed=False
        def finish(value):
            nonlocal allowed
            allowed=value;root.destroy()
        tk.Label(root,text=message,wraplength=400,padx=22,pady=20).pack()
        row=tk.Frame(root);row.pack(pady=(0,16))
        tk.Button(row,text="Deny",command=lambda:finish(False),width=12).pack(side="left",padx=6)
        tk.Button(row,text="Allow",command=lambda:finish(True),width=12).pack(side="left",padx=6)
        root.protocol("WM_DELETE_WINDOW",lambda:finish(False));root.after(60000,lambda:finish(False));root.mainloop()
        return allowed
    return False

def approve_connection():
    """Consent happens on the device, never in the requesting website."""
    if sys.platform=="darwin":
        script='display dialog "Autoriser PLIPLIP.com à télécharger vos vidéos sur cet appareil ?" buttons {"Refuser", "Autoriser"} default button "Autoriser" cancel button "Refuser" giving up after 60'
        try:
            result=subprocess.run(["osascript","-e",script],capture_output=True,text=True,timeout=65)
            return result.returncode==0 and "button returned:Autoriser" in result.stdout and "gave up:true" not in result.stdout
        except (OSError,subprocess.TimeoutExpired):return False
    if sys.platform=="win32" or sys.platform.startswith("linux"):
        base=[sys.executable] if getattr(sys,"frozen",False) else [sys.executable,str(Path(__file__).resolve())]
        try:return subprocess.run(base+["--consent-prompt"],timeout=65).returncode==0
        except (OSError,subprocess.TimeoutExpired):return False
    return False

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def allowed(self):
        return self.headers.get("Host")==f"127.0.0.1:{PORT}" and self.headers.get("Origin")==ORIGIN
    def reply(self,status,data):
        b=json.dumps(data).encode();self.send_response(status)
        if self.allowed():
            self.send_header("Access-Control-Allow-Origin",ORIGIN)
            self.send_header("Vary","Origin")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    def do_OPTIONS(self):
        if not self.allowed():return self.reply(403,{"error":"Origin denied"})
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin",ORIGIN)
        self.send_header("Access-Control-Allow-Methods","POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers","Content-Type, X-PLIPLIP-Companion")
        self.send_header("Access-Control-Allow-Private-Network","true")
        self.send_header("Vary","Origin");self.end_headers()
    def do_POST(self):
        global PAIRED,ACTIVE,CONSENT_PENDING
        if not self.allowed():return self.reply(403,{"error":"Origin denied"})
        if self.headers.get("Content-Type")!="application/json" or self.headers.get("Transfer-Encoding"):
            return self.reply(400,{"error":"JSON required"})
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=4096:raise ValueError("Invalid size")
            data=json.loads(self.rfile.read(size))
            if not isinstance(data,dict):raise ValueError("Invalid body")
            if self.path=="/session":
                with LOCK:connected=PAIRED and hmac.compare_digest(self.headers.get("X-PLIPLIP-Companion",""),TOKEN)
                return self.reply(200,{"connected":connected,"media_options":True,"ffmpeg_ready":engine_ready()})
            if self.path=="/connect":
                with LOCK:
                    now=time.monotonic();ATTEMPTS[:]=[t for t in ATTEMPTS if now-t<60]
                    if UPDATING or CONSENT_PENDING or len(ATTEMPTS)>=5:return self.reply(429,{"error":"Connection pending or rate limited"})
                    ATTEMPTS.append(now);CONSENT_PENDING=True
                try:
                    if not approve_connection():return self.reply(403,{"error":"Connection not authorized"})
                    with LOCK:PAIRED=True
                    return self.reply(200,{"token":TOKEN,"destination":str(DEST)})
                finally:
                    with LOCK:CONSENT_PENDING=False
            if self.path=="/pair":
                with LOCK:
                    now=time.monotonic();ATTEMPTS[:]=[t for t in ATTEMPTS if now-t<60]
                    if PAIRED or len(ATTEMPTS)>=5:return self.reply(429,{"error":"Pairing unavailable. Restart companion."})
                    ATTEMPTS.append(now)
                    if not hmac.compare_digest(str(data.get("code","")).upper(),PAIR):return self.reply(403,{"error":"Invalid pairing code"})
                    PAIRED=True
                return self.reply(200,{"token":TOKEN,"destination":str(DEST)})
            if not PAIRED or not hmac.compare_digest(self.headers.get("X-PLIPLIP-Companion",""),TOKEN):
                return self.reply(403,{"error":"Pairing required"})
            if self.path=="/inspect":
                return self.reply(200,inspect_media(canonical(data.get("url"))))
            if self.path=="/start":
                if not engine_ready():return self.reply(503,{"error":"FFmpeg and FFprobe required"})
                url=canonical(data.get("url"))
                choices=media_choices(data)
                with LOCK:
                    if ACTIVE or UPDATING:return self.reply(409,{"error":"A download or update is already running"})
                    if len(JOBS)>=20:
                        key=next(iter(JOBS));JOBS.pop(key)
                    ident=secrets.token_hex(8)
                    job=dict(id=ident,url=url,**choices,status="queued",progress=None,completion_receipt=data.get("completion_receipt"))
                    JOBS[ident]=job;ACTIVE=ident
                    threading.Thread(target=run,args=(job,),daemon=True).start()
                return self.reply(202,public(job))
            job=JOBS.get(data.get("id"))
            if not job:return self.reply(404,{"error":"Job not found"})
            if self.path=="/status":return self.reply(200,public(job))
            if self.path=="/cancel":
                with LOCK:
                    if job["status"] in ("queued","running"):job["status"]="cancelled";stop(job)
                    return self.reply(200,public(job))
            if self.path=="/reveal" and job["status"]=="complete":
                path=job["file"]
                if sys.platform=="darwin":subprocess.Popen(["open",str(Path(path).parent)] if len(job.get("filenames",[]))>1 else ["open","-R",path])
                elif sys.platform=="win32":subprocess.Popen(["explorer","/select,",path])
                else:subprocess.Popen(["xdg-open",str(Path(path).parent)])
                return self.reply(200,{"ok":True})
            return self.reply(404,{"error":"Unknown endpoint"})
        except (ValueError,TypeError,json.JSONDecodeError):return self.reply(400,{"error":"Invalid request"})

def update_loop(server):
    global UPDATING
    import release_update as updater
    while True:
        completion_report.flush(RECEIPTS)
        try:
            if updater.installed_here():
                with LOCK:idle=not ACTIVE and not CONSENT_PENDING and not UPDATING
                if idle:
                    staged=updater.stage_release()
                    if staged:
                        stage,payload=staged
                        with LOCK:
                            if not ACTIVE and not CONSENT_PENDING and not UPDATING:
                                UPDATING=True
                                try:subprocess.Popen([str(updater.command(payload)),"--apply-release",str(stage)],env={**os.environ,"PYINSTALLER_RESET_ENVIRONMENT":"1"},**process_group())
                                except BaseException:UPDATING=False;raise
                                server.shutdown();return
                        shutil.rmtree(stage,ignore_errors=True)
        except Exception as e:print("UPDATE_CHECK:",type(e).__name__,flush=True)
        time.sleep(21600)

def main():
    global ORIGIN
    if len(sys.argv)==3 and sys.argv[1]=="--apply-release":
        import release_update
        sys.exit(0 if release_update.apply_release(sys.argv[2]) else 1)
    if len(sys.argv)==3 and sys.argv[1]=="--runtime-test-report":
        result={"ok":False,"ffmpeg_ready":False}
        try:
            import release_update,yt_dlp
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            key=Ed25519PrivateKey.generate();key.public_key().verify(key.sign(b"PLIPLIP"),b"PLIPLIP")
            if sys.platform.startswith("linux"):import tkinter
            result.update(ok=True,ffmpeg_ready=engine_ready())
        except Exception as exc:result["error"]=type(exc).__name__+": "+str(exc)
        Path(sys.argv[2]).write_text(json.dumps(result),encoding="utf-8")
        sys.exit(0 if result["ok"] else 1)
    if sys.argv[1:]==["--self-test"] or (len(sys.argv)==3 and sys.argv[1]=="--self-test-report"):
        result={"ok":False,"engines":{}}
        try:
            import release_update,yt_dlp
            for name in ("ffmpeg","ffprobe"):
                exe=executable(name)
                if not exe:raise RuntimeError("Missing "+name)
                run=subprocess.run([exe,"-version"],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=20)
                result["engines"][name]={"returncode":run.returncode,"output":run.stdout.decode("utf-8","replace")[:500]}
                if run.returncode:raise RuntimeError(name+" failed")
            result["ok"]=True
        except Exception as exc:
            result["error"]=type(exc).__name__+": "+str(exc)
        if len(sys.argv)==3:Path(sys.argv[2]).write_text(json.dumps(result),encoding="utf-8")
        sys.exit(0 if result["ok"] else 1)
    if sys.argv[1:]==["--consent-prompt"]:
        try:sys.exit(0 if consent_prompt() else 1)
        except Exception:sys.exit(1)
    if "--engine" in sys.argv:
        sys.argv=sys.argv[sys.argv.index("--engine")+1:]
        import yt_dlp
        yt_dlp.main(sys.argv);return
    if getattr(sys,"frozen",False) and sys.platform in ("win32","linux"):
        import release_update
        if not release_update.installed_here():
            target=release_update.install_target()
            if not consent_prompt("Install and open PLIPLIP Companion in your user account?"):return
            if target.exists():
                subprocess.Popen([str(target)],env={**os.environ,"PYINSTALLER_RESET_ENVIRONMENT":"1"})
                return
            target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(sys.executable,target)
            subprocess.Popen([str(target)],env={**os.environ,"PYINSTALLER_RESET_ENVIRONMENT":"1"})
            return
    parser=argparse.ArgumentParser()
    parser.add_argument("--origin",default=ORIGIN)
    parser.add_argument("--show-code",action="store_true")
    args=parser.parse_args()
    ORIGIN=args.origin
    if ORIGIN not in ("https://pliplip.com","https://www.pliplip.com","http://127.0.0.1:8766","http://127.0.0.1:18766"):
        raise ValueError("Unapproved origin")
    print("PLIPLIP Companion — "+ORIGIN,flush=True)
    print("Pairing code: "+PAIR,flush=True)
    print("Downloads: "+str(DEST),flush=True)
    server=ThreadingHTTPServer(("127.0.0.1",PORT),Handler)
    server.daemon_threads=True
    if args.show_code and sys.platform=="darwin":
        subprocess.Popen(["osascript","-e",'display dialog "PLIPLIP Companion — code '+PAIR+'" buttons {"OK"} default button "OK"'])

    threading.Thread(target=update_loop,args=(server,),daemon=True).start()
    try:server.serve_forever()
    finally:
        for j in JOBS.values():stop(j)
        server.server_close()
if __name__=="__main__":main()
