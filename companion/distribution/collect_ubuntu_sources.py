import concurrent.futures,hashlib,json,pathlib,re,urllib.parse,urllib.request,os
root=pathlib.Path(__file__).parent
packages=json.loads((root/'packages.json').read_text())
def fetch(url,out,max_bytes,hash_expected=None,size_expected=None):
    if out.exists() and hash_expected and out.stat().st_size==size_expected:
        if hashlib.file_digest(out.open('rb'),'sha256').hexdigest()==hash_expected:return
    tmp=out.with_suffix(out.suffix+'.part')
    h=hashlib.sha256();num=0
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'PLIPLIP-source-compliance/1.0'})
        with urllib.request.urlopen(req,timeout=45) as response,tmp.open('wb') as f:
            if urllib.parse.urlparse(response.geturl()).hostname not in ('launchpad.net','launchpadlibrarian.net','launchpadlibrarian.net.','api.launchpad.net') and not urllib.parse.urlparse(response.geturl()).hostname.endswith('.launchpadlibrarian.net'):
                raise ValueError('unexpected redirect')
            while block:=response.read(1024*1024):
                num+=len(block)
                if num>max_bytes:raise ValueError('size limit')
                h.update(block);f.write(block)
        if hash_expected and (h.hexdigest()!=hash_expected or num!=size_expected):raise ValueError('integrity mismatch')
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
def source(pair):
    pkg,version=pair
    if not re.fullmatch(r'[a-z0-9+.-]+',pkg) or not re.fullmatch(r'[a-zA-Z0-9:+.~_-]+',version):raise ValueError('invalid package')
    d=root/pkg;d.mkdir(exist_ok=True)
    name=pkg+'_'+version.split(':')[-1]+'.dsc'
    base='https://launchpad.net/ubuntu/+archive/primary/+sourcefiles/'+urllib.parse.quote(pkg,safe='')+'/'+urllib.parse.quote(version,safe='')+'/'
    desc=d/name;fetch(base+urllib.parse.quote(name,safe=''),desc,1024*1024)
    text=desc.read_text()
    m=re.search(r'^Checksums-Sha256:\s*\n((?: [^\n]+\n)+)',text,re.M)
    if not m:raise ValueError('no SHA256 manifest')
    files=[]
    for line in m.group(1).splitlines():
        sha,size,filename=line.split()
        if not re.fullmatch(r'[a-f0-9]{64}',sha) or not re.fullmatch(r'[a-zA-Z0-9.+~_-]+',filename):raise ValueError('bad source member')
        size=int(size)
        if size>400*1024*1024:raise ValueError('member too large')
        fetch(base+urllib.parse.quote(filename,safe=''),d/filename,size,sha,size)
        files.append({'name':filename,'sha256':sha,'size':size})
    print('VERIFIED',pkg,version,len(files),flush=True)
    return {'package':pkg,'version':version,'dsc':name,'files':files}
results=[];errors=[]
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    jobs={pool.submit(source,p):p for p in packages}
    for future in concurrent.futures.as_completed(jobs):
        try:results.append(future.result())
        except Exception as e:errors.append({'package':jobs[future],'error':str(e)});print('FAILED',jobs[future],str(e),flush=True)
(root/'source-report.json').write_text(json.dumps({'source_packages':results,'failures':errors,'publisher':'Ubuntu Launchpad HTTPS; .dsc SHA256 verified; PGP signature not independently checked'},indent=2))
print('RESULT',len(results),len(errors),flush=True)

