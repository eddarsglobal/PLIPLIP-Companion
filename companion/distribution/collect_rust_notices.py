"""Collect pinned upstream crate notices; verify every archive against Cargo.lock."""
import hashlib,io,json,pathlib,tarfile,tomllib,urllib.request
ROOT=pathlib.Path(__file__).parent
def main():
 lock=ROOT/'evidence/cryptography-46.0.5-Cargo.lock'
 out=ROOT/'rust-notices';out.mkdir(exist_ok=True)
 records=[]
 for p in tomllib.loads(lock.read_text())['package']:
  if not p.get('source','').startswith('registry+'):continue
  name,version=p['name'],p['version']
  url=f'https://static.crates.io/crates/{name}/{name}-{version}.crate'
  with urllib.request.urlopen(url,timeout=30) as r:data=r.read(30*1024*1024+1)
  if len(data)>30*1024*1024 or hashlib.sha256(data).hexdigest()!=p['checksum']:raise ValueError('Crate integrity mismatch: '+name)
  texts=[]
  with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as archive:
   prefix=f'{name}-{version}/'
   for m in archive.getmembers():
    rel=m.name.removeprefix(prefix)
    if m.isfile() and m.size<1024*1024 and pathlib.PurePosixPath(rel).name.upper().startswith(('LICENSE','COPYING','NOTICE','AUTHORS')):
     texts.append((rel,archive.extractfile(m).read().decode('utf-8','replace')))
   metadata=tomllib.loads(archive.extractfile(prefix+'Cargo.toml').read().decode())
  if not texts:raise ValueError('License text absent: '+name)
  filename=name+'-'+version+'.txt'
  (out/filename).write_text('\n\n'.join('=== '+n+' ===\n'+t for n,t in texts))
  records.append({'name':name,'version':version,'checksum':p['checksum'],'license':metadata['package'].get('license'),'notice':filename,'source':url})
  print('VERIFIED',name,version,flush=True)
 if len(records)!=36:raise ValueError('Expected 36 locked registry crates')
 (out/'inventory.json').write_text(json.dumps({'scope':'all registry packages in upstream cryptography 46.0.5 Cargo.lock; includes build-only crates','crates':records},indent=2))
if __name__=='__main__':main()
