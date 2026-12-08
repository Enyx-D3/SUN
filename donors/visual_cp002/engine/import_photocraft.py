#!/usr/bin/env python3
"""Pin, import, and audit a PhotoCraft Rust source archive without modifying upstream."""
import argparse
import hashlib
import json
import os
import pathlib
import shutil
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone

UPSTREAM = 'https://github.com/storytold/photocraft'
REVISION = '8d840eab5962b41e4e15b115107eef8384648fb5'
URL = f'https://codeload.github.com/storytold/photocraft/zip/{REVISION}'
MAX_ARCHIVE = 500 * 1024 * 1024
MAX_EXPANDED = 3 * 1024 * 1024 * 1024
MAX_MEMBERS = 150_000


def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block)
    return h.hexdigest()


def validate_zip(path):
    entries=0; expanded=0; names=set(); roots=set()
    with zipfile.ZipFile(path) as z:
        for entry in z.infolist():
            entries+=1
            if entries > MAX_MEMBERS: raise ValueError('Too many entries')
            pp=pathlib.PurePosixPath(entry.filename)
            if entry.filename.startswith('/') or '..' in pp.parts or '\\' in entry.filename:
                raise ValueError('Unsafe entry name: '+entry.filename)
            if entry.filename in names: raise ValueError('Duplicate entry: '+entry.filename)
            names.add(entry.filename);roots.add(pp.parts[0])
            # Prevent Unix symlink entries and link-based escapes.
            mode=(entry.external_attr >> 16) & 0o170000
            if mode == 0o120000: raise ValueError('Symlink not permitted: '+entry.filename)
            expanded+=entry.file_size
            if expanded>MAX_EXPANDED: raise ValueError('Expanded size limit')
        if len(roots)!=1: raise ValueError('Expected exactly one source root')
        if z.testzip() is not None: raise ValueError('ZIP CRC error')
    return dict(entries=entries,expanded_bytes=expanded,root=list(roots)[0])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',type=pathlib.Path,help='Pre-downloaded official commit ZIP (offline-friendly)')
    p.add_argument('--destination',type=pathlib.Path,default=pathlib.Path(__file__).parent)
    p.add_argument('--expected-sha256',help='Optional published SHA-256 from independent transfer')
    p.add_argument('--allow-download',action='store_true',help='Attempt GitHub download if archive missing')
    p.add_argument('--extract',action='store_true',help='Extract source into separate upstream directory after ZIP verification')
    a=p.parse_args(); a.destination.mkdir(parents=True,exist_ok=True)
    target=a.destination / f'photocraft-{REVISION}.zip'
    try:
        if a.archive:
            if not a.archive.is_file(): raise FileNotFoundError(a.archive)
            if a.archive.resolve()!=target.resolve(): shutil.copy2(a.archive,target)
        elif not target.is_file():
            if not a.allow_download: raise RuntimeError('No source archive; enable --allow-download or pass --archive')
            with tempfile.NamedTemporaryFile(dir=a.destination,delete=False) as tmp:
                part=pathlib.Path(tmp.name)
            try:
                request=urllib.request.Request(URL,headers={'User-Agent':'Brain2-PhotoCraft-source-freeze/1.0'})
                with urllib.request.urlopen(request,timeout=30) as response,open(part,'wb') as out:
                    while chunk:=response.read(1024*1024):
                        out.write(chunk)
                        if out.tell()>MAX_ARCHIVE: raise ValueError('ZIP download exceeded limit')
                if not zipfile.is_zipfile(part):raise ValueError('Downloaded content is not ZIP')
                os.replace(part,target)
            finally:
                part.unlink(missing_ok=True)
        if target.stat().st_size>MAX_ARCHIVE:raise ValueError('ZIP size limit exceeded')
        actual=digest(target)
        if a.expected_sha256 and actual!=a.expected_sha256.lower():
            raise ValueError('SHA-256 mismatch from independent transfer')
        details=validate_zip(target)
        result=dict(status='SOURCE_ARCHIVE_VERIFIED',revision=REVISION,upstream=UPSTREAM,source_url=URL,zip_path=str(target),zip_bytes=target.stat().st_size,sha256=actual,verified_utc=datetime.now(timezone.utc).isoformat(),**details)
        if a.extract:
            dest=a.destination/'upstream_source';dest.mkdir(exist_ok=True)
            with zipfile.ZipFile(target) as z:z.extractall(dest)
            result['extracted_dir']=str(dest/details['root'])
        (a.destination/'SOURCE_RECEIPT.json').write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps(result,indent=2));return 0
    except Exception as exc:
        result=dict(status='SOURCE_NOT_IMPORTED',revision=REVISION,upstream=UPSTREAM,source_url=URL,error=str(exc),checked_utc=datetime.now(timezone.utc).isoformat())
        (a.destination/'SOURCE_RECEIPT.json').write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps(result,indent=2));return 1

if __name__=='__main__':raise SystemExit(main())
