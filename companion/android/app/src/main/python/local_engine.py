"""Android CPython proof: only a progressive MP4, no cookies or access workarounds."""
import re
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

def canonical(value):
    u=urlsplit(value.strip())
    if u.scheme != 'https' or u.username or u.password or u.port not in (None,443):
        raise ValueError('HTTPS YouTube video required')
    h=(u.hostname or '').lower()
    if h in ('youtu.be','www.youtu.be'):
        ident=u.path.strip('/')
    elif h in ('youtube.com','www.youtube.com','m.youtube.com','music.youtube.com'):
        ident=parse_qs(u.query).get('v',[''])[0] if u.path=='/watch' else u.path.rsplit('/',1)[-1] if u.path.startswith(('/shorts/','/embed/')) else ''
    else:
        raise ValueError('YouTube video required')
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}',ident):
        raise ValueError('Invalid video')
    return 'https://www.youtube.com/watch?v='+ident

def self_test():
    from yt_dlp.version import __version__
    assert canonical('https://youtu.be/AbCdEf12345').endswith('AbCdEf12345')
    return 'Python / yt-dlp '+__version__+' ready'

def download(url, folder, progress):
    from yt_dlp import YoutubeDL
    root=Path(folder).resolve()
    root.mkdir(parents=True,exist_ok=True)
    target=root/'video.mp4'
    def hook(d):
        if d.get('status')=='downloading':
            total=d.get('total_bytes') or d.get('total_bytes_estimate')
            if total:progress.update(min(99,int(100*d.get('downloaded_bytes',0)/total)))
    opts={'format':'best[ext=mp4][vcodec!=none][acodec!=none]', 'outtmpl':str(target),
          'noplaylist':True, 'quiet':True, 'no_warnings':True, 'cachedir':False,
          'socket_timeout':15, 'retries':0, 'fragment_retries':0, 'extractor_retries':0,
          'max_filesize':512*1024*1024, 'proxy':'', 'progress_hooks':[hook]}
    try:
        with YoutubeDL(opts) as ydl:
            info=ydl.extract_info(canonical(url),download=True)
        if not target.is_file() or target.stat().st_size==0 or info.get('vcodec') in ('none',None) or info.get('acodec') in ('none',None):
            raise ValueError('A complete progressive MP4 is not available')
        return str(target)
    except Exception:
        for p in root.iterdir():
            if p.is_file():p.unlink()
        raise
