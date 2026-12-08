#!/usr/bin/env python3
"""Crash-recoverable living .ASIF compatibility store.

This is a NEW compatibility implementation, not an original historical runtime.
Architecture:
  immutable .ASIF delta segments
  + append/fsync WAL
  + atomic ROOT.json publication
  + tombstones
  + compaction
  + read-committed process-local semantics

The purpose is to exercise the recovered P1 durability contract while preserving
exact .ASIF segment reconstruction and explicit crash-recovery boundaries.
"""
from __future__ import annotations
import argparse, hashlib, json, os, threading, time, uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
try:
    from .asif_runtime import ASIFReader, convert, sha256_bytes
except ImportError:  # direct CLI execution
    from asif_runtime import ASIFReader, convert, sha256_bytes

STORE_FORMAT='ASIF_LIVING_COMPAT_V1'
ROOT_VERSION=1


def _jsonb(x:Any)->bytes:
    return (json.dumps(x,separators=(',',':'),sort_keys=True,ensure_ascii=False)+'\n').encode('utf-8')

def _fsync_file(path:Path)->None:
    with path.open('rb') as f: os.fsync(f.fileno())

def _fsync_dir(path:Path)->None:
    if hasattr(os,'O_DIRECTORY'):
        fd=os.open(str(path),os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)

def _atomic_json(path:Path,obj:Any,crash_phase:Optional[str]=None)->None:
    tmp=path.with_name(path.name+'.tmp-'+uuid.uuid4().hex)
    with tmp.open('wb') as f:
        f.write(_jsonb(obj));f.flush();os.fsync(f.fileno())
    if crash_phase=='after_root_temp_fsync': os._exit(71)
    os.replace(tmp,path)
    _fsync_dir(path.parent)
    if crash_phase=='after_root_publish': os._exit(72)

def _atomic_bytes(path:Path,data:bytes)->None:
    tmp=path.with_name(path.name+'.tmp-'+uuid.uuid4().hex)
    with tmp.open('wb') as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path);_fsync_dir(path.parent)

class LivingASIFStore:
    """Small durable reference store using immutable .ASIF delta segments.

    Consistency model: process-local READ COMMITTED.
    - commit() returns only after WAL fsync.
    - committed entries are visible from the in-memory memtable immediately.
    - ROOT publication is atomic for flushed segment state.
    - restart replays WAL records above ROOT.high_txid.
    - no MVCC/time-travel snapshot API is claimed in this checkpoint.
    """
    def __init__(self, root:Path, block_size:int=16*1024, auto_flush_ops:int=0):
        self.dir=Path(root);self.dir.mkdir(parents=True,exist_ok=True)
        self.segdir=self.dir/'segments';self.segdir.mkdir(exist_ok=True)
        self.root_path=self.dir/'ROOT.json';self.wal_path=self.dir/'WAL.jsonl'
        self.block_size=block_size;self.auto_flush_ops=max(0,int(auto_flush_ops))
        self.lock=threading.RLock();self.mem:Dict[str,Dict[str,Any]]={};self.pending_ops=0
        self.root=self._load_or_init_root();self.next_txid=int(self.root.get('high_txid',0))+1
        self._replay_wal()

    def _empty_root(self)->Dict[str,Any]:
        return {'format':STORE_FORMAT,'root_version':ROOT_VERSION,'generation':0,'high_txid':0,'segments':[],'created_at_ns':time.time_ns()}

    def _load_or_init_root(self)->Dict[str,Any]:
        if not self.root_path.exists():
            r=self._empty_root();_atomic_json(self.root_path,r);return r
        r=json.loads(self.root_path.read_text())
        if r.get('format')!=STORE_FORMAT: raise ValueError('unsupported living store root')
        for seg in r.get('segments',[]): self._verify_segment_metadata(seg)
        return r

    def _verify_segment_metadata(self,seg:Dict[str,Any])->None:
        p=self.dir/seg['path']
        if not p.exists(): raise ValueError(f"missing committed segment {p}")
        actual=sha256_bytes(p.read_bytes())
        if actual!=seg['container_sha256']: raise ValueError(f"segment container hash mismatch {p.name}")

    def _iter_wal(self)->Iterable[Dict[str,Any]]:
        if not self.wal_path.exists(): return []
        out=[]
        with self.wal_path.open('rb') as f:
            for no,line in enumerate(f,1):
                if not line.strip(): continue
                try: rec=json.loads(line)
                except json.JSONDecodeError:
                    # Only tolerate a torn final record. A malformed interior record is corruption.
                    tail=f.read()
                    if tail.strip(): raise ValueError(f'corrupt WAL line {no}')
                    break
                if rec.get('format')!='ASIF_WAL_TX_V1': raise ValueError(f'bad WAL format line {no}')
                payload=dict(rec);checksum=payload.pop('sha256',None)
                if sha256_bytes(_jsonb(payload).rstrip(b'\n'))!=checksum: raise ValueError(f'WAL checksum mismatch line {no}')
                out.append(rec)
        return out

    def _apply_tx(self,rec:Dict[str,Any])->None:
        txid=int(rec['txid'])
        for op in rec['ops']:
            k=str(op['key'])
            if op['kind']=='put': self.mem[k]={'kind':'put','value':op['value'],'txid':txid}
            elif op['kind']=='del': self.mem[k]={'kind':'del','value':None,'txid':txid}
            else: raise ValueError('unknown op')
        self.pending_ops += len(rec['ops'])
        self.next_txid=max(self.next_txid,txid+1)

    def _replay_wal(self)->None:
        high=int(self.root.get('high_txid',0))
        for rec in self._iter_wal():
            if int(rec['txid'])>high: self._apply_tx(rec)

    def commit(self,ops:List[Dict[str,Any]],crash_phase:Optional[str]=None)->int:
        """Group-commit one transaction: one WAL append+fsync for N operations."""
        if not ops: raise ValueError('empty transaction')
        normalized=[]
        for op in ops:
            kind=op.get('kind');key=str(op.get('key',''))
            if not key: raise ValueError('empty key')
            if kind=='put': normalized.append({'kind':'put','key':key,'value':op.get('value')})
            elif kind in ('del','delete'): normalized.append({'kind':'del','key':key})
            else: raise ValueError('bad op kind')
        with self.lock:
            txid=self.next_txid
            payload={'format':'ASIF_WAL_TX_V1','txid':txid,'created_at_ns':time.time_ns(),'ops':normalized}
            rec=dict(payload);rec['sha256']=sha256_bytes(_jsonb(payload).rstrip(b'\n'))
            self.wal_path.parent.mkdir(exist_ok=True)
            with self.wal_path.open('ab') as f:
                f.write(_jsonb(rec));f.flush();os.fsync(f.fileno())
            if crash_phase=='after_wal_fsync': os._exit(70)
            self._apply_tx(rec)
            if self.auto_flush_ops and self.pending_ops>=self.auto_flush_ops: self.flush(crash_phase=crash_phase)
            return txid

    def put(self,key:str,value:Any,**kw)->int:return self.commit([{'kind':'put','key':key,'value':value}],**kw)
    def delete(self,key:str,**kw)->int:return self.commit([{'kind':'del','key':key}],**kw)

    def _segment_rows(self,path:Path)->List[Dict[str,Any]]:
        with ASIFReader(path,cache_budget_bytes=0) as rd:
            tmp=self.dir/('.read-'+uuid.uuid4().hex+'.jsonl')
            try:
                rd.reconstruct(tmp); data=tmp.read_text()
            finally:
                try: tmp.unlink()
                except: pass
        rows=[]
        for line in data.splitlines():
            if line.strip(): rows.append(json.loads(line))
        return rows

    def _find_in_segments(self,key:str,segments:Optional[List[Dict[str,Any]]]=None)->Optional[Dict[str,Any]]:
        segs=list(self.root.get('segments',[]) if segments is None else segments)
        for seg in reversed(segs):
            rows=self._segment_rows(self.dir/seg['path'])
            # segment is one latest record/key per flush; newest match wins.
            for row in rows:
                if row['key']==key:return row
        return None

    def get(self,key:str)->Any:
        with self.lock:
            if key in self.mem:
                e=self.mem[key];return None if e['kind']=='del' else e['value']
            row=self._find_in_segments(key)
            if row is None or row['kind']=='del': return None
            return row['value']

    def flush(self,crash_phase:Optional[str]=None)->Optional[Dict[str,Any]]:
        with self.lock:
            if not self.mem:return None
            high=max(int(v['txid']) for v in self.mem.values())
            rows=[{'key':k,'kind':v['kind'],'value':v['value'],'txid':v['txid']} for k,v in sorted(self.mem.items())]
            stem=f"seg-{int(self.root['generation'])+1:08d}-{high:016d}"
            src=self.segdir/(stem+'.jsonl.tmp')
            segp=self.segdir/(stem+'.asif')
            with src.open('wb') as f:
                for row in rows:f.write(_jsonb(row))
                f.flush();os.fsync(f.fileno())
            meta=convert(src,segp,block_size=self.block_size,level=6)
            _fsync_file(segp);_fsync_dir(self.segdir)
            try: src.unlink()
            except: pass
            if crash_phase=='after_segment_fsync': os._exit(73)
            seg={'path':str(segp.relative_to(self.dir)),'source_sha256':meta['source_sha256'],'container_sha256':sha256_bytes(segp.read_bytes()),'record_count':len(rows),'high_txid':high,'created_at_ns':time.time_ns()}
            newroot=dict(self.root);newroot['generation']=int(self.root['generation'])+1;newroot['high_txid']=max(int(self.root['high_txid']),high);newroot['segments']=list(self.root['segments'])+[seg];newroot['published_at_ns']=time.time_ns()
            _atomic_json(self.root_path,newroot,crash_phase=crash_phase)
            self.root=newroot;self.mem.clear();self.pending_ops=0
            self._truncate_wal_committed()
            return seg

    def _truncate_wal_committed(self)->None:
        high=int(self.root['high_txid'])
        kept=[r for r in self._iter_wal() if int(r['txid'])>high]
        _atomic_bytes(self.wal_path,b''.join(_jsonb(r) for r in kept))

    def compact(self,crash_phase:Optional[str]=None)->Dict[str,Any]:
        with self.lock:
            self.flush()
            state:Dict[str,Dict[str,Any]]={}
            old=list(self.root.get('segments',[]))
            for seg in old:
                for row in self._segment_rows(self.dir/seg['path']): state[row['key']]=row
            # Keep tombstones in this reference checkpoint: safe and simple. GC policy needs retention semantics.
            high=int(self.root['high_txid'])
            rows=[state[k] for k in sorted(state)]
            stem=f"compact-{int(self.root['generation'])+1:08d}-{high:016d}"
            src=self.segdir/(stem+'.jsonl.tmp');segp=self.segdir/(stem+'.asif')
            with src.open('wb') as f:
                for row in rows:f.write(_jsonb(row))
                f.flush();os.fsync(f.fileno())
            meta=convert(src,segp,block_size=self.block_size,level=6);_fsync_file(segp);_fsync_dir(self.segdir)
            try:src.unlink()
            except:pass
            if crash_phase=='after_compact_segment_fsync':os._exit(74)
            seg={'path':str(segp.relative_to(self.dir)),'source_sha256':meta['source_sha256'],'container_sha256':sha256_bytes(segp.read_bytes()),'record_count':len(rows),'high_txid':high,'compacted_from':len(old),'created_at_ns':time.time_ns()}
            newroot=dict(self.root);newroot['generation']=int(self.root['generation'])+1;newroot['segments']=[seg];newroot['published_at_ns']=time.time_ns()
            _atomic_json(self.root_path,newroot,crash_phase=crash_phase)
            self.root=newroot
            for o in old:
                try:(self.dir/o['path']).unlink()
                except FileNotFoundError:pass
            _fsync_dir(self.segdir)
            return seg

    def snapshot(self)->Dict[str,Any]:
        with self.lock:
            return {'format':STORE_FORMAT,'consistency':'PROCESS_LOCAL_READ_COMMITTED','generation':self.root['generation'],'high_txid':self.root['high_txid'],'segments':list(self.root['segments']),'memtable_keys':len(self.mem),'pending_ops':self.pending_ops,'next_txid':self.next_txid,'wal_bytes':self.wal_path.stat().st_size if self.wal_path.exists() else 0}


def cli():
    ap=argparse.ArgumentParser();ap.add_argument('store');sub=ap.add_subparsers(dest='cmd',required=True)
    c=sub.add_parser('commit');c.add_argument('ops_json');c.add_argument('--crash-phase')
    p=sub.add_parser('put');p.add_argument('key');p.add_argument('value_json');p.add_argument('--crash-phase')
    d=sub.add_parser('delete');d.add_argument('key');d.add_argument('--crash-phase')
    g=sub.add_parser('get');g.add_argument('key')
    f=sub.add_parser('flush');f.add_argument('--crash-phase')
    x=sub.add_parser('compact');x.add_argument('--crash-phase')
    sub.add_parser('state')
    a=ap.parse_args();s=LivingASIFStore(Path(a.store))
    if a.cmd=='commit':out={'txid':s.commit(json.loads(a.ops_json),crash_phase=a.crash_phase)}
    elif a.cmd=='put':out={'txid':s.put(a.key,json.loads(a.value_json),crash_phase=a.crash_phase)}
    elif a.cmd=='delete':out={'txid':s.delete(a.key,crash_phase=a.crash_phase)}
    elif a.cmd=='get':out={'key':a.key,'value':s.get(a.key)}
    elif a.cmd=='flush':out={'segment':s.flush(crash_phase=a.crash_phase)}
    elif a.cmd=='compact':out={'segment':s.compact(crash_phase=a.crash_phase)}
    else:out=s.snapshot()
    print(json.dumps(out,indent=2,ensure_ascii=False))
if __name__=='__main__':cli()
