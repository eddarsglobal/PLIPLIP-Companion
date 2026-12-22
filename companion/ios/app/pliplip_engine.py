"""Signed-in-app Python engine: progressive MP4 only, no cookies or access evasion."""
import json,re,ssl,sys,os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

LIMIT=512*1024*1024
def canonical(value):
    u=urlsplit(value.strip())
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443):
        raise ValueError('HTTPS YouTube video required')
    h=(u.hostname or '').lower()
    if h in ('youtu.be','www.youtu.be'):
        ident=u.path.strip('/')
    elif h in ('youtube.com','www.youtube.com','m.youtube.com','music.youtube.com'):
        ident=parse_qs(u.query).get('v',[''])[0] if u.path=='/watch' else u.path.rsplit('/',1)[-1] if u.path.startswith(('/shorts/','/embed/')) else ''
    else: raise ValueError('YouTube video required')
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}',ident):raise ValueError('Invalid video')
    return 'https://www.youtube.com/watch?v='+ident

def select_format(cap):
    if cap not in (0,144,240,360,480,720,1080,1440,2160):
        raise ValueError('Unsupported quality')
    fmt='best[ext=mp4][vcodec!=none][acodec!=none][protocol=https]'
    return fmt+f'[height<={cap}]' if cap else fmt

def reply(**v):return json.dumps(v,ensure_ascii=False)
def selftest(_):
    from yt_dlp.version import __version__
    import yt_dlp
    import certifi
    ctx=ssl.create_default_context(cafile=certifi.where())
    assert canonical('https://youtu.be/AbCdEf12345').endswith('AbCdEf12345')
    try:canonical('https://youtube.com.evil.example/watch?v=AbCdEf12345')
    except ValueError:pass
    else:raise AssertionError('unsafe hostname')
    print('PLIPLIP_IOS_PYTHON_READY',sys.version.split()[0],__version__,flush=True)
    return reply(ok=True,python=sys.version.split()[0],yt_dlp=__version__,tls_verify=ctx.verify_mode==ssl.CERT_REQUIRED)
class QuietLogger:
    def debug(self,_):pass
    def warning(self,_):pass
    def error(self,_):pass

def download(request):
    from yt_dlp import YoutubeDL
    from yt_dlp.utils import DownloadCancelled
    r=json.loads(request)
    root=Path(r['folder']).resolve()
    # Caller supplies a unique application-owned job directory.
    root.mkdir(exist_ok=True,parents=True)
    target=root/'video.mp4'
    progress=root/'progress.json'
    def publish(**data):
        tmp=progress.with_suffix('.tmp')
        tmp.write_text(json.dumps(data));tmp.replace(progress)
    def hook(d):
        if (root/'cancel').exists():raise DownloadCancelled('Cancelled locally')
        n=d.get('downloaded_bytes',0)
        if n>LIMIT:raise DownloadCancelled('Local size limit')
        total=d.get('total_bytes') or d.get('total_bytes_estimate')
        if total and total>LIMIT:raise DownloadCancelled('Local size limit')
        if d.get('status')=='downloading':
            publish(bytes=n,percent=min(99,int(100*n/total)) if total else None)
    try:
        cap=int(r.get('height',0))
        fmt=select_format(cap)
        opts={'format':fmt,'outtmpl':str(target),'noplaylist':True,'quiet':True,
          'logger':QuietLogger(),'no_warnings':True,'cachedir':False,'socket_timeout':15,
          'retries':0,'fragment_retries':0,'extractor_retries':0,'skip_unavailable_fragments':False,
          'max_filesize':LIMIT,'proxy':'','progress_hooks':[hook],'postprocessors':[],
          'nooverwrites':True,'fixup':'never','nopart':False}
        publish(bytes=0,percent=None)
        with YoutubeDL(opts) as ydl:info=ydl.extract_info(canonical(r['url']),download=True)
        if not target.is_file() or not 0<target.stat().st_size<=LIMIT or info.get('vcodec') in ('none',None) or info.get('acodec') in ('none',None):raise ValueError('Incomplete progressive MP4')
        return reply(ok=True,file=str(target),bytes=target.stat().st_size,height=info.get('height'))
    except Exception as e:
        for p in root.iterdir():
            if p.is_file() and p.name not in ('progress.json','cancel'):p.unlink()
        reason=str(e).lower()
        blocked=any(x in reason for x in ('confirm you','sign in','403','429','not a bot','login','private','not available','access denied'))
        cancelled=(root/'cancel').exists()
        return reply(ok=False,code='cancelled' if cancelled else 'source_refused' if blocked else 'unavailable',exception_type=type(e).__name__,message='Source refused access' if blocked else 'No compatible complete progressive MP4')


# Only the Swift model calls record after native AVFoundation track/export validation.
def begin_receipt(_):
    import completion_report
    return reply(receipt=completion_report.begin())

def record_receipt(request):
    import completion_report
    r=json.loads(request)
    return reply(ok=completion_report.record(r["directory"],r.get("receipt")))

def flush_receipts(request):
    import completion_report
    completion_report.flush(json.loads(request)["directory"])
    return reply(ok=True)
