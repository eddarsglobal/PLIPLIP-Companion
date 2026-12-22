"""Verify every expected manual beta via the public HTTPS origin (not just HEAD)."""
import argparse
import base64
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sys
import time
import urllib.request
from urllib.parse import urlsplit
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import release_update as u
TARGETS={"windows-x64","linux-x64","macos-x64","macos-arm64","android"}
ORIGIN="https://pliplip.com"
PREFIX=ORIGIN+"/companion-releases/"

class SameOrigin(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        url=urlsplit(newurl)
        if url.scheme!="https" or url.netloc!="pliplip.com":
            raise ValueError("Unexpected redirect origin")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def get(url):
    return urllib.request.build_opener(SameOrigin()).open(
        urllib.request.Request(url,headers={"Cache-Control":"no-cache","User-Agent":"PLIPLIP-release-verifier/1"}),timeout=45)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    with get(PREFIX+"beta-manifest.json") as r:
        envelope=json.loads(r.read(256*1024))
    data=envelope["payload"]
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(u.RELEASE_PUBLIC_KEY)).verify(
        base64.b64decode(envelope["signature"],validate=True),u.canonical(data))
    assert data["channel"]=="beta" and time.time()<data["expires"]<=time.time()+366*86400
    assert set(data["artifacts"])==TARGETS
    def download(item):
        target,a=item
        version=a["version"];u.version(version)
        expected=f"pliplip-{target}-{version}"+(".apk" if target=="android" else ".exe" if target.startswith("windows-") else ".tar.gz")
        assert a["name"]==expected and 0<a["size"]<=u.MAX_ASSET
        h=hashlib.sha256();size=0;started=time.monotonic()
        with get(PREFIX+"beta/"+expected) as r:
            assert r.status==200
            while b:=r.read(1024*1024):
                size+=len(b)
                assert size<=a["size"]
                h.update(b)
        assert size==a["size"] and h.hexdigest()==a["sha256"]
        result={"platform":target,"name":expected,"http_status":200,"size":size,"sha256":h.hexdigest(),"seconds":round(time.monotonic()-started,2)}
        print(json.dumps(result),flush=True)
        return result
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(download,sorted(data["artifacts"].items())))
    with get(PREFIX+"licenses/distribution-review.json") as r:
        review=json.load(r)
    for result in results:
        target=result["platform"];a=review["artifacts"][target]
        assert a["sha256"]==result["sha256"] and a["size"]==result["size"]
        # Also verify the actual downloadable notice archive, not just its URL.
        with get(PREFIX+"licenses/"+target+"-notices.zip") as r:
            assert hashlib.sha256(r.read(16*1024*1024)).hexdigest()==a["notice_sha256"]
    args.output.write_text(json.dumps({"origin":ORIGIN,"signed_beta_catalog":True,"public_downloads":results,"notice_archives_verified":True},indent=2))
    print("ALL_5_PUBLIC_DOWNLOADS_VERIFIED",flush=True)
if __name__=="__main__":main()
