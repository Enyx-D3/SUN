from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, List, Dict, Set, Tuple
import hashlib, json, re

class Reality(str, Enum):
    REAL_REPRODUCED='REAL_REPRODUCED'; REAL_VERIFIED='REAL_VERIFIED'; REAL_UNVERIFIED='REAL_UNVERIFIED'
    SIMULATED='SIMULATED'; SYNTHETIC='SYNTHETIC'; ESTIMATED='ESTIMATED'; EXTRAPOLATED='EXTRAPOLATED'
    PROPOSED='PROPOSED'; INFERRED='INFERRED'; REMEMBERED_UNCONFIRMED='REMEMBERED_UNCONFIRMED'
    UNSUPPORTED='UNSUPPORTED'; CONTRADICTED='CONTRADICTED'; UNKNOWN='UNKNOWN'

class Disposition(str, Enum):
    CONTINUE_EXISTING='CONTINUE_EXISTING'; MERGE='MERGE'; REUSE='REUSE'; SUPERSEDE='SUPERSEDE'
    NEGATIVE='NEGATIVE'; NEW='NEW'; BLOCKED='BLOCKED'; VERIFY='VERIFY'; QUARANTINE='QUARANTINE'

@dataclass(frozen=True)
class EvidenceCoordinate:
    source_id: str
    project: str
    event_type: str
    reality: Reality
    content: str
    aliases: Tuple[str,...]=()
    ancestors: Tuple[str,...]=()
    descendants: Tuple[str,...]=()
    failures: Tuple[str,...]=()
    later_completion: Tuple[str,...]=()
    timestamp: str='UNKNOWN'

@dataclass
class SearchWave:
    name: str
    queries: List[str]

@dataclass
class ArchaeologyResult:
    object_name: str
    waves: List[SearchWave]
    matched_source_ids: List[str]
    disposition: Disposition
    reasons: List[str]
    negative_memory: List[str]
    completion_links: List[str]
    saturation_zero_waves: int

TOKEN_RE = re.compile(r"[a-z0-9_.+-]+", re.I)
GENERIC = {'failed','rejected','do','not','repeat','runtime','hash','checkpoint','alias','rename','ancestor','predecessor','descendant','successor','completed','contradiction','missing','evidence','unsupported','source','file','zip'}

def norm(s: str) -> str:
    return ' '.join(TOKEN_RE.findall(s.lower()))

def tokens(s: str) -> Set[str]:
    return set(TOKEN_RE.findall(s.lower()))

def build_waves(name: str, aliases: Iterable[str]=(), concepts: Iterable[str]=(), failures: Iterable[str]=()) -> List[SearchWave]:
    base=[name,*aliases]
    waves=[
        SearchWave('EXACT_IDENTITY', list(dict.fromkeys([x for x in base if x]))),
        SearchWave('ALIASES_RENAMES', list(dict.fromkeys([*aliases, *(f'{x} rename' for x in base), *(f'{x} alias' for x in base)]))),
        SearchWave('ANCESTOR_GENEALOGY', list(dict.fromkeys([*(f'{x} ancestor' for x in base), *(f'{x} predecessor' for x in base)]))),
        SearchWave('DESCENDANT_LATER_COMPLETION', list(dict.fromkeys([*(f'{x} descendant' for x in base), *(f'{x} successor' for x in base), *(f'{x} completed' for x in base)]))),
        SearchWave('FUNCTIONAL_PARAPHRASE', list(dict.fromkeys(concepts))),
        SearchWave('NEGATIVE_FAILURE', list(dict.fromkeys([*failures, *(f'{x} failed' for x in base), *(f'{x} rejected' for x in base), *(f'{x} do not repeat' for x in base)]))),
        SearchWave('ARTIFACT_SYMBOL', list(dict.fromkeys([*(f'{x}.zip' for x in base), *(f'{x} hash' for x in base), *(f'{x} checkpoint' for x in base), *(f'{x} runtime' for x in base)]))),
        SearchWave('CONTRADICTION_MISSED_EVIDENCE', list(dict.fromkeys([*(f'{x} contradiction' for x in base), *(f'{x} missing evidence' for x in base), *(f'{x} unsupported' for x in base)]))),
    ]
    return [w for w in waves if w.queries]

def score(query: str, ev: EvidenceCoordinate) -> float:
    q=tokens(query)
    c=tokens(' '.join([ev.content,*ev.aliases,*ev.ancestors,*ev.descendants,*ev.failures,*ev.later_completion]))
    if not q: return 0.0
    distinctive={t for t in q if t not in GENERIC and len(t) > 2}
    exact=1.5 if norm(query) in norm(ev.content) else 0.0
    alias=0.75 if any(norm(query) in norm(a) or norm(a) in norm(query) for a in ev.aliases if a) else 0.0
    # Generic archaeology words must not fabricate lineage; require distinctive identity evidence.
    shared_distinctive = distinctive & c
    if exact == 0 and alias == 0:
        if not distinctive or not shared_distinctive:
            return 0.0
        # A single broad shared word (e.g. `MRS`, `image`, `runtime`) is not enough to
        # establish genealogy for a multi-token identity. Multi-token queries require
        # at least two distinctive overlaps and >= 2/3 distinctive-token coverage.
        if len(distinctive) >= 2:
            if len(shared_distinctive) < 2 or len(shared_distinctive) / len(distinctive) < (2/3):
                return 0.0
        # Single-token identity probes remain legal when the token itself is distinctive.
    return len(q & c)/len(q)+exact+alias

def search(corpus: Iterable[EvidenceCoordinate], wave: SearchWave, threshold: float=0.34) -> List[EvidenceCoordinate]:
    out=[]
    for ev in corpus:
        if max((score(q,ev) for q in wave.queries), default=0) >= threshold:
            out.append(ev)
    return out

def anti_reinvention_decision(name: str, hits: Iterable[EvidenceCoordinate]):
    hits=list(hits); reasons=[]
    neg=[f'{h.source_id}:{f}' for h in hits for f in h.failures]
    completions=[f'{h.source_id}:{x}' for h in hits for x in h.later_completion]
    if not hits: return Disposition.NEW,['No evidence after diversified waves; NEW remains provisional until saturation.'],neg,completions
    verified=[h for h in hits if h.reality in {Reality.REAL_VERIFIED,Reality.REAL_REPRODUCED}]
    if completions:
        reasons.append('Later completion evidence exists; rerun denied until completion lineage is reconciled.')
        return Disposition.CONTINUE_EXISTING,reasons,neg,completions
    if neg and not verified:
        reasons.append('Negative/failure history exists without verified superseding success; preserve DO_NOT_REPEAT boundary.')
        return Disposition.NEGATIVE,reasons,neg,completions
    if verified:
        reasons.append('Verified/reproduced ancestor exists; default is CONTINUE_EXISTING/REUSE rather than greenfield.')
        return Disposition.REUSE,reasons,neg,completions
    reasons.append('Relevant lineage exists but authority is unresolved; verify/reconcile before new implementation.')
    return Disposition.VERIFY,reasons,neg,completions

def run(name: str, corpus: Iterable[EvidenceCoordinate], aliases=(), concepts=(), failures=(), saturation_required=3) -> ArchaeologyResult:
    waves=build_waves(name,aliases,concepts,failures)
    all_hits: Dict[str,EvidenceCoordinate]={}; zero=0
    for w in waves:
        hits=search(corpus,w)
        if hits: zero=0
        else: zero+=1
        for h in hits: all_hits[h.source_id]=h
    disp,reasons,neg,comp=anti_reinvention_decision(name,all_hits.values())
    if disp==Disposition.NEW and zero<saturation_required:
        disp=Disposition.VERIFY
        reasons.append(f'Insufficient zero-novelty saturation: {zero}/{saturation_required}; widen search before NEW.')
    return ArchaeologyResult(name,waves,sorted(all_hits),disp,reasons,neg,comp,zero)

def stable_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(',',':'), ensure_ascii=False)

def result_hash(r: ArchaeologyResult) -> str:
    payload={'object_name':r.object_name,'matched_source_ids':r.matched_source_ids,'disposition':r.disposition.value,'reasons':r.reasons,'negative_memory':r.negative_memory,'completion_links':r.completion_links,'saturation_zero_waves':r.saturation_zero_waves,'waves':[{'name':w.name,'queries':w.queries} for w in r.waves]}
    return hashlib.sha256(stable_json(payload).encode()).hexdigest()
