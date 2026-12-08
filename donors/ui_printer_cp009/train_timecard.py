#!/usr/bin/env python3
"""Software Train CP007: operator-stopwatch and strict deterministic UI comparator.

Append-only SQLite evidence events. All measurements are host-local; no fake benchmarks.
This is an additive module for the experimental Software Train, not Train V10.
"""
from __future__ import annotations
import argparse, hashlib, io, json, os, platform, sqlite3, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path

STAGES = ('input_submitted', 'first_feedback', 'first_useful_output', 'final_output', 'human_verdict')
STATUS = ('PASS', 'FAIL', 'NEEDS_REVIEW')


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def boot_id() -> str:
    p = Path('/proc/sys/kernel/random/boot_id')
    try:
        return p.read_text().strip()
    except (FileNotFoundError, PermissionError):
        return 'UNVERIFIED_BOOT_ID'


class Clock:
    def mono(self): return time.monotonic_ns()
    def utc(self): return datetime.now(timezone.utc).isoformat()
    def host(self): return platform.node()
    def boot(self): return boot_id()


class Ledger:
    def __init__(self, file: Path, clock: Clock | None = None):
        self.file, self.clock = Path(file), (clock or Clock())
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.file, timeout=10, check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS runs (
              run_id TEXT PRIMARY KEY, task TEXT NOT NULL, source_hash TEXT,
              input_hash TEXT, operator TEXT NOT NULL,
              host TEXT NOT NULL, boot_id TEXT NOT NULL, created_utc TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events (
              event_id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL,
              stage TEXT NOT NULL, mono_ns INTEGER NOT NULL, utc TEXT NOT NULL,
              evidence_hash TEXT, note TEXT NOT NULL DEFAULT '', verdict TEXT,
              FOREIGN KEY(run_id) REFERENCES runs(run_id));
            CREATE UNIQUE INDEX IF NOT EXISTS unique_run_stage ON events(run_id,stage);
            CREATE TRIGGER IF NOT EXISTS no_event_update BEFORE UPDATE ON events
              BEGIN SELECT RAISE(ABORT,'append-only timecard'); END;
            CREATE TRIGGER IF NOT EXISTS no_event_delete BEFORE DELETE ON events
              BEGIN SELECT RAISE(ABORT,'append-only timecard'); END;
            CREATE TRIGGER IF NOT EXISTS no_run_update BEFORE UPDATE ON runs
              BEGIN SELECT RAISE(ABORT,'append-only timecard'); END;
            CREATE TRIGGER IF NOT EXISTS no_run_delete BEFORE DELETE ON runs
              BEGIN SELECT RAISE(ABORT,'append-only timecard'); END;
        ''')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.commit()

    def close(self): self.db.close()

    def start(self, task: str, operator: str, input_path=None, source_path=None) -> str:
        if not task.strip() or not operator.strip(): raise ValueError('task/operator required')
        inp = sha256_file(input_path) if input_path else None
        source = sha256_file(source_path) if source_path else None
        run = uuid.uuid4().hex
        now, utc = self.clock.mono(), self.clock.utc()
        with self.db:
            self.db.execute('INSERT INTO runs VALUES(?,?,?,?,?,?,?,?)',
                            (run, task, source, inp, operator, self.clock.host(), self.clock.boot(), utc))
            self.db.execute('INSERT INTO events(run_id,stage,mono_ns,utc,note) VALUES(?,?,?,?,?)',
                            (run, 'input_submitted', now, utc, 'manually started stopwatch'))
        return run

    def mark(self, run: str, stage: str, evidence_path=None, note='', verdict=None):
        if stage not in STAGES or stage == 'input_submitted': raise ValueError('bad stage')
        if (stage == 'human_verdict') != (verdict is not None):
            raise ValueError('verdict only on human_verdict stage')
        if verdict is not None and verdict not in STATUS: raise ValueError('bad verdict')
        rec = self.db.execute('SELECT host,boot_id FROM runs WHERE run_id=?',(run,)).fetchone()
        if not rec: raise ValueError('unknown run')
        if rec != (self.clock.host(), self.clock.boot()) or rec[1]=='UNVERIFIED_BOOT_ID':
            raise ValueError('cannot continue stopwatch on a new/unverified host or boot')
        evs = self.db.execute('SELECT stage,mono_ns FROM events WHERE run_id=? ORDER BY event_id',
                              (run,)).fetchall()
        existing={a for a,b in evs}
        if stage in existing: raise ValueError('stage already recorded')
        if len(evs)>=len(STAGES) or STAGES.index(stage)!=len(evs):
            raise ValueError('stages must be recorded in order; no fabricated/skipped milestones')
        if 'human_verdict' in existing: raise ValueError('run is closed')
        if stage=='human_verdict' and 'final_output' not in existing:
            raise ValueError('final output required before human verdict')
        if stage=='final_output' and 'first_useful_output' not in existing:
            raise ValueError('first useful output required before final output')
        if stage=='first_useful_output' and 'first_feedback' not in existing:
            raise ValueError('first feedback required before useful output')
        now, utc=self.clock.mono(), self.clock.utc()
        if now < max(b for a,b in evs): raise ValueError('non-monotonic clock')
        evidence=sha256_file(evidence_path) if evidence_path else None
        try:
            with self.db:
                self.db.execute('''INSERT INTO events(run_id,stage,mono_ns,utc,evidence_hash,note,verdict)
                                   VALUES(?,?,?,?,?,?,?)''', (run,stage,now,utc,evidence,note,verdict))
        except sqlite3.IntegrityError as exc: raise ValueError('duplicate stage') from exc
        return {'run_id':run,'stage':stage,'elapsed_ms':round((now-evs[0][1])/1_000_000,3)}

    def report(self, run: str) -> dict:
        base=self.db.execute('SELECT task,source_hash,input_hash,operator,host,boot_id,created_utc FROM runs WHERE run_id=?', (run,)).fetchone()
        if not base: raise ValueError('unknown run')
        events=self.db.execute('''SELECT stage,mono_ns,utc,evidence_hash,note,verdict FROM events
                                  WHERE run_id=? ORDER BY event_id''',(run,)).fetchall()
        base_ns=events[0][1]; stage_times={e[0]:round((e[1]-base_ns)/1e6,3) for e in events}
        verdict=next((e[5] for e in events if e[0]=='human_verdict'),None)
        return dict(run_id=run,task=base[0],source_sha256=base[1],input_sha256=base[2],
                    operator=base[3],host=base[4],boot_id=base[5],created_utc=base[6],
                    milestones_ms=stage_times,manual_verdict=verdict, complete=(verdict is not None),
                    events=[dict(stage=e[0],elapsed_ms=stage_times[e[0]],utc=e[2],
                                 evidence_sha256=e[3],note=e[4],verdict=e[5]) for e in events],
                    evidence_class='MANUAL_HOST_LOCAL_TIMING_NOT_AUTO_SYSTEM_INSTRUMENTATION')

    def latest(self, max_results=20):
        ids=self.db.execute('SELECT run_id FROM runs ORDER BY rowid DESC LIMIT ?', (max_results,)).fetchall()
        return [self.report(v[0]) for v in ids]


def compare_ui(reference: Path, observed: Path, tolerance: int=0, exclusions=()) -> dict:
    """Compare same-size pixels. Exclusions are explicit rectangles x0,y0,x1,y1."""
    if not isinstance(tolerance,int) or not 0<=tolerance<=255:
        raise ValueError('tolerance out of range')
    try: from PIL import Image
    except ImportError as e: raise RuntimeError('Pillow is required for visual comparison') from e
    ref, obs=Image.open(reference).convert('RGBA'),Image.open(observed).convert('RGBA')
    if ref.size!=obs.size: raise ValueError('viewport mismatch: cannot silently resize or align')
    w,h=ref.size; boxes=[]
    for coords in exclusions:
        if len(coords)!=4: raise ValueError('exclusion must have four coordinates')
        x0,y0,x1,y1=map(int,coords)
        if not (0<=x0<x1<=w and 0<=y0<y1<=h): raise ValueError('invalid exclusion')
        boxes.append((x0,y0,x1,y1))
    p=ref.load();q=obs.load(); tested=0;changed=0;max_diff=0;sum_diff=0
    for y in range(h):
        for x in range(w):
            if any(x0<=x<x1 and y0<=y<y1 for x0,y0,x1,y1 in boxes):continue
            tested+=1
            diffs=[abs(a-b) for a,b in zip(p[x,y],q[x,y])]
            d=max(diffs); max_diff=max(max_diff,d);sum_diff+=sum(diffs)/4
            changed+=int(d>tolerance)
    return dict(schema='b2.software_train.ui_calibration.v1',
                reference_sha256=sha256_file(reference), observed_sha256=sha256_file(observed),
                width=w,height=h,channel_tolerance=tolerance,masked_rectangles=boxes,
                pixels_tested=tested,pixels_changed=changed,
                changed_fraction=round(changed/tested,8) if tested else None,
                mean_absolute_channel_delta=round(sum_diff/tested,6) if tested else None,
                max_channel_delta=max_diff,within_tolerance_pass=changed==0 if tested else False,
                exact_pass=(changed==0 and tolerance==0) if tested else False,
                evidence_class='DETERMINISTIC_PIXEL_DIFF_NOT_HUMAN_TASTE_OR_GEOMETRY_PROOF')


def main(argv=None):
    ap=argparse.ArgumentParser(description='Software Train CP007 industrial stopwatch')
    ap.add_argument('--db',type=Path,default=Path('timecards.sqlite3'))
    sub=ap.add_subparsers(dest='action',required=True)
    p=sub.add_parser('start');p.add_argument('--task',required=True);p.add_argument('--operator',required=True);p.add_argument('--input');p.add_argument('--source')
    p=sub.add_parser('mark');p.add_argument('--run',required=True);p.add_argument('--stage',choices=STAGES[1:-1],required=True);p.add_argument('--evidence');p.add_argument('--note',default='')
    p=sub.add_parser('verdict');p.add_argument('--run',required=True);p.add_argument('--status',choices=STATUS,required=True);p.add_argument('--evidence');p.add_argument('--note',default='')
    p=sub.add_parser('report');p.add_argument('--run')
    p=sub.add_parser('compare-ui');p.add_argument('--reference',type=Path,required=True);p.add_argument('--observed',type=Path,required=True);p.add_argument('--tolerance',type=int,default=0);p.add_argument('--exclude',action='append',default=[],help='x0,y0,x1,y1')
    args=ap.parse_args(argv)
    if args.action=='compare-ui':
        boxes=[[int(v) for v in x.split(',')] for x in args.exclude]
        print(json.dumps(compare_ui(args.reference,args.observed,args.tolerance,boxes),indent=2));return
    led=Ledger(args.db)
    try:
        if args.action=='start':out={'run_id':led.start(args.task,args.operator,args.input,args.source)}
        elif args.action=='mark':out=led.mark(args.run,args.stage,args.evidence,args.note)
        elif args.action=='verdict':out=led.mark(args.run,'human_verdict',args.evidence,args.note,args.status)
        else:out=led.report(args.run) if args.run else led.latest()
        print(json.dumps(out,indent=2))
    finally:led.close()

if __name__=='__main__':main()
