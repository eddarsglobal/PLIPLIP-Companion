"""Record actual PyInstaller native bundle files and package provenance.
An inventory is evidence for review, not a redistribution approval.
"""
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

def entries(value):
    if isinstance(value, tuple) and len(value)==3 and all(isinstance(v,str) for v in value):
        if value[2] in ("BINARY","EXTENSION"):
            yield value
    elif isinstance(value,(list,tuple)):
        for part in value:
            yield from entries(part)

def run(*args):
    p=subprocess.run(args,capture_output=True,text=True,timeout=10)
    return p.stdout.strip() if p.returncode==0 else ""

def linux_owner(path):
    resolved=str(path.resolve())
    options=list(dict.fromkeys((str(path),resolved,resolved.removeprefix("/usr") if resolved.startswith("/usr/lib/") else resolved)))
    for candidate in options:
        result=run("dpkg-query","-S",candidate)
        for line in result.splitlines():
            if ": " not in line:continue
            pkg,matched=line.split(": ",1)
            if matched!=candidate or "," in pkg:continue
            fmt=r"\t".join(chr(36)+"{"+field+"}" for field in ("binary:Package","Version","source:Package","source:Version"))
            fields=run("dpkg-query","-W","-f="+fmt,pkg).split("\t")
            if len(fields)==4:return fields
    return None

def windows_external_runtime(name):
    name=Path(name.replace(chr(92),"/")).name.lower()
    return name.startswith(("api-ms-win-","vcruntime")) or name in ("ucrtbase.dll", "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "concrt140.dll")

def audit(toc, output, external_windows=False):
    output.mkdir(parents=True,exist_ok=True)
    records=[];seen=set()
    for dest,source,kind in entries(ast.literal_eval(toc.read_text())):
        if external_windows and windows_external_runtime(dest):continue
        if (dest,source) in seen:continue
        seen.add((dest,source));p=Path(source)
        item={"destination":dest,"name":p.name,"type":kind,"sha256":hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None}
        if sys.platform.startswith("linux") and p.is_file():
            owner=linux_owner(p)
            if owner:
                pkg,version,src,srcver=owner
                item.update(package=pkg,version=version,source_package=src,source_version=srcver)
                base=pkg.split(":")[0]
                notice=Path("/usr/share/doc")/base/"copyright"
                if notice.is_file():
                    name=re.sub(r"[^A-Za-z0-9._-]","_",pkg)+"-copyright.txt"
                    (output/name).write_bytes(notice.read_bytes())
                    item["copyright"]=name
                    for ref in re.findall(r"/usr/share/common-licenses/([A-Za-z0-9._+-]+)",notice.read_text(errors="replace")):
                        license=Path("/usr/share/common-licenses")/ref
                        if license.is_file():(output/("common-"+ref+".txt")).write_bytes(license.read_bytes())
        if not item.get("package"):
            try:
                item["python_runtime_path"]=str(p.relative_to(Path(sys.base_prefix)))
            except ValueError:
                item["origin"]="unresolved"
        records.append(item)
    records.sort(key=lambda item: (item["destination"],item["name"],item["type"],item["sha256"] or ""))
    report={"platform":sys.platform,"python":sys.version.split()[0],"native_files":records,
            "distribution_review_complete":False,"note":"Package notices and exact hashes do not by themselves establish redistribution rights or source obligations."}
    (output/"native-inventory.json").write_text(json.dumps(report,indent=2))
    print("Native inventory:",len(records),"files;",sum("copyright" in item for item in records),"with package notices")
    return report

if __name__=="__main__":
    audit(Path(sys.argv[1]),Path(sys.argv[2]))

