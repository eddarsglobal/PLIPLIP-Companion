"""Anonymous one-use completion receipts. No media, URLs, credentials or filenames sent."""
import hashlib,json,os,re,ssl,tempfile,threading,time
import urllib.error,urllib.request
from pathlib import Path

BASE="https://pliplip.com"
LOCK=threading.RLock()

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def post(action,body):
    if action not in ("begin","complete"):raise ValueError("Invalid receipt action")
    try:
        try:
            import certifi
            context=ssl.create_default_context(cafile=certifi.where())
        except ImportError:context=ssl.create_default_context()
        opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=context))
        req=urllib.request.Request(BASE+"/api/companion/"+action,data=json.dumps(body).encode(),headers={"Content-Type":"application/json","Origin":BASE},method="POST")
        with opener.open(req,timeout=4) as response:
            if response.status not in (200,201):return None
            raw=response.read(4097)
            if len(raw)>4096:return None
            return json.loads(raw)
    except urllib.error.HTTPError as error:
        return {"terminal":True} if error.code in (400,403) else None
    except (OSError,ValueError,TypeError):return None

def valid(row):
    return isinstance(row,dict) and isinstance(row.get("receipt"),str) and bool(re.fullmatch(r"[a-f0-9]{64}",row["receipt"])) and type(row.get("expires")) is int and time.time()<row["expires"]<=time.time()+49*3600

def begin():
    try:
        row=post("begin",{})
        return row if valid(row) else None
    except Exception:return None

def record(directory,row):
    """Call only after every requested output is finalized and validated."""
    if not valid(row):return False
    try:
        with LOCK:
            directory=Path(directory);directory.mkdir(mode=0o700,parents=True,exist_ok=True)
            record_id=hashlib.sha256(row["receipt"].encode()).hexdigest()
            target=directory/(record_id+".json")
            # Refuse unbounded storage. Existing queued receipts can still retry.
            if not target.exists() and len(list(directory.glob("*.json")))>=64:return False
            fd,tmp=tempfile.mkstemp(prefix=".receipt-",dir=directory)
            try:
                with os.fdopen(fd,"w") as f:json.dump({"receipt":row["receipt"],"expires":row["expires"]},f)
                os.replace(tmp,target)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
        return True
    except OSError:return False

def flush(directory,max_items=8):
    """Retry idempotently; transport failure does not invalidate a local download."""
    try:
        with LOCK:
            for path in sorted(Path(directory).glob("*.json"))[:max_items]:
                try:
                    row=json.loads(path.read_text())
                    if not valid(row):path.unlink(missing_ok=True);continue
                    result=post("complete",{"receipt":row["receipt"]})
                    if result and (result.get("accepted") is True or result.get("terminal")):path.unlink(missing_ok=True)
                    elif result is None:break
                except (OSError,ValueError,TypeError):continue
    except Exception:pass

def complete(directory,row):
    if record(directory,row):flush(directory)
