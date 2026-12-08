#!/usr/bin/env python3
from __future__ import annotations
import copy, dataclasses, hashlib, json, math, time, sys
from collections import defaultdict, deque
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

VERSION = "0.1.0"
SUPERFAMILIES = (
    "REALITY","HYPOTHESIS","RESIDUAL","EXPERIMENT","PARAMETER","DECISION",
    "KNOWLEDGE","SEARCH","UNIVERSAL_MEANING","DISTRIBUTED_SYSTEMS","COMPUTE",
    "STREAMING","PATTERN_DISCOVERY","TEMPORAL","META_GRAPHS","REASONING"
)
FUNCTIONS = ("RECORD","PREDICT","COMPARE","FILTER","PERTURB","MAGNIFY","VERIFY","CONTRADICT","GENERALIZE","DECIDE")
LENSES = ("LITERAL","ABSTRACT","SKEPTICAL","RESIDUAL")
EVIDENCE = ("OBSERVED","VERIFIED","INFERRED","HYPOTHESIS","UNKNOWN")

class GraphError(ValueError): pass
class StaleBaseError(GraphError): pass
class VerifyError(GraphError): pass


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def _canon(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",",":"), ensure_ascii=False).encode("utf-8")

@dataclass(frozen=True)
class GraphCoordinate:
    superfamily: str
    function: str
    lens: str
    canonical_id: Optional[str] = None
    def __post_init__(self):
        if self.superfamily not in SUPERFAMILIES: raise VerifyError(f"invalid superfamily {self.superfamily}")
        if self.function not in FUNCTIONS: raise VerifyError(f"invalid function {self.function}")
        if self.lens not in LENSES: raise VerifyError(f"invalid lens {self.lens}")
        if self.canonical_id is not None and not self.canonical_id.strip(): raise VerifyError("empty canonical_id")
    @property
    def local_key(self) -> str:
        # Safe LOCAL key; deliberately not GRAPH_####.
        return f"LOCAL/{self.superfamily}/{self.function}/{self.lens}"

@dataclass(frozen=True)
class GraphNode:
    id: str
    label: str
    kind: str = "state"
    attrs: Dict[str, Any] = field(default_factory=dict)
    evidence_class: str = "UNKNOWN"
    source_refs: Tuple[str, ...] = ()
    def __post_init__(self):
        if not self.id: raise VerifyError("node id empty")
        if self.evidence_class not in EVIDENCE: raise VerifyError(f"bad evidence class {self.evidence_class}")

@dataclass(frozen=True)
class GraphEdge:
    id: str
    src: str
    dst: str
    relation: str
    attrs: Dict[str, Any] = field(default_factory=dict)
    evidence_class: str = "UNKNOWN"
    source_refs: Tuple[str, ...] = ()
    def __post_init__(self):
        if not self.id: raise VerifyError("edge id empty")
        if self.evidence_class not in EVIDENCE: raise VerifyError(f"bad evidence class {self.evidence_class}")

@dataclass(frozen=True)
class GraphSnapshot:
    frame_id: str
    coordinate: GraphCoordinate
    nodes: Tuple[GraphNode, ...]
    edges: Tuple[GraphEdge, ...]
    parent_root: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def canonical_object(self) -> Dict[str, Any]:
        return {
            "frame_id": self.frame_id,
            "coordinate": asdict(self.coordinate),
            "nodes": [asdict(n) for n in sorted(self.nodes, key=lambda x:x.id)],
            "edges": [asdict(e) for e in sorted(self.edges, key=lambda x:x.id)],
            "parent_root": self.parent_root,
            "metadata": self.metadata,
        }
    @property
    def root(self) -> str:
        return _sha(_canon(self.canonical_object()))

@dataclass(frozen=True)
class GraphOperation:
    op: str  # ADD_NODE, UPDATE_NODE, REMOVE_NODE, ADD_EDGE, UPDATE_EDGE, REMOVE_EDGE
    target_id: str
    value: Optional[Dict[str, Any]] = None

@dataclass(frozen=True)
class GraphDelta:
    base_root: str
    operations: Tuple[GraphOperation, ...]
    frame_id: str
    coordinate: Optional[GraphCoordinate] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    @property
    def delta_root(self) -> str:
        return _sha(_canon({
            "base_root": self.base_root,
            "operations": [asdict(x) for x in self.operations],
            "frame_id": self.frame_id,
            "coordinate": asdict(self.coordinate) if self.coordinate else None,
            "metadata": self.metadata,
        }))

@dataclass(frozen=True)
class ResidualEvent:
    type: str
    target_type: str
    target_id: str
    field: Optional[str]
    expected: Any
    observed: Any
    evidence_class: str = "OBSERVED"
    # causal fields deliberately absent from this class.

@dataclass(frozen=True)
class GraphView:
    lens: str
    source_root: str
    nodes: Tuple[GraphNode, ...]
    edges: Tuple[GraphEdge, ...]
    trace: Dict[str, Tuple[str, ...]]
    metadata: Dict[str, Any] = field(default_factory=dict)


def verify_snapshot(s: GraphSnapshot) -> Dict[str, Any]:
    nids=[n.id for n in s.nodes]; eids=[e.id for e in s.edges]
    if len(nids)!=len(set(nids)): raise VerifyError("duplicate node id")
    if len(eids)!=len(set(eids)): raise VerifyError("duplicate edge id")
    known=set(nids)
    bad=sorted({x for e in s.edges for x in (e.src,e.dst) if x not in known})
    if bad: raise VerifyError(f"missing edge refs {bad}")
    return {"nodes":len(nids),"edges":len(eids),"refs_ok":True,"root":s.root}


def _mk_node(d: Dict[str,Any]) -> GraphNode:
    d=dict(d); d["source_refs"]=tuple(d.get("source_refs",()))
    return GraphNode(**d)

def _mk_edge(d: Dict[str,Any]) -> GraphEdge:
    d=dict(d); d["source_refs"]=tuple(d.get("source_refs",()))
    return GraphEdge(**d)


def apply_delta(base: GraphSnapshot, delta: GraphDelta) -> GraphSnapshot:
    verify_snapshot(base)
    if delta.base_root != base.root:
        raise StaleBaseError(f"stale base: got {delta.base_root[:12]} expected {base.root[:12]}")
    nodes={n.id:n for n in base.nodes}; edges={e.id:e for e in base.edges}
    for op in delta.operations:
        if op.op=="ADD_NODE":
            if op.target_id in nodes: raise VerifyError(f"ADD_NODE exists {op.target_id}")
            n=_mk_node(op.value or {})
            if n.id!=op.target_id: raise VerifyError("ADD_NODE target mismatch")
            nodes[n.id]=n
        elif op.op=="UPDATE_NODE":
            if op.target_id not in nodes: raise VerifyError(f"UPDATE_NODE missing {op.target_id}")
            data=asdict(nodes[op.target_id]); data.update(op.value or {}); data["id"]=op.target_id
            nodes[op.target_id]=_mk_node(data)
        elif op.op=="REMOVE_NODE":
            if op.target_id not in nodes: raise VerifyError(f"REMOVE_NODE missing {op.target_id}")
            if any(e.src==op.target_id or e.dst==op.target_id for e in edges.values()):
                raise VerifyError(f"REMOVE_NODE has attached edges {op.target_id}")
            del nodes[op.target_id]
        elif op.op=="ADD_EDGE":
            if op.target_id in edges: raise VerifyError(f"ADD_EDGE exists {op.target_id}")
            e=_mk_edge(op.value or {})
            if e.id!=op.target_id: raise VerifyError("ADD_EDGE target mismatch")
            if e.src not in nodes or e.dst not in nodes: raise VerifyError("ADD_EDGE missing endpoint")
            edges[e.id]=e
        elif op.op=="UPDATE_EDGE":
            if op.target_id not in edges: raise VerifyError(f"UPDATE_EDGE missing {op.target_id}")
            data=asdict(edges[op.target_id]); data.update(op.value or {}); data["id"]=op.target_id
            e=_mk_edge(data)
            if e.src not in nodes or e.dst not in nodes: raise VerifyError("UPDATE_EDGE missing endpoint")
            edges[op.target_id]=e
        elif op.op=="REMOVE_EDGE":
            if op.target_id not in edges: raise VerifyError(f"REMOVE_EDGE missing {op.target_id}")
            del edges[op.target_id]
        else:
            raise VerifyError(f"unknown op {op.op}")
    out=GraphSnapshot(
        frame_id=delta.frame_id,
        coordinate=delta.coordinate or base.coordinate,
        nodes=tuple(sorted(nodes.values(),key=lambda x:x.id)),
        edges=tuple(sorted(edges.values(),key=lambda x:x.id)),
        parent_root=base.root,
        metadata={**base.metadata,**delta.metadata,"applied_delta_root":delta.delta_root},
    )
    verify_snapshot(out)
    return out


def _field_diff(a: Dict[str,Any], b: Dict[str,Any], ignore=("source_refs",)) -> List[Tuple[str,Any,Any]]:
    keys=sorted((set(a)|set(b))-set(ignore))
    return [(k,a.get(k),b.get(k)) for k in keys if a.get(k)!=b.get(k)]


def derive_residual(expected: GraphSnapshot, observed: GraphSnapshot) -> Tuple[ResidualEvent,...]:
    verify_snapshot(expected); verify_snapshot(observed)
    ev=[]
    en={n.id:n for n in expected.nodes}; on={n.id:n for n in observed.nodes}
    ee={e.id:e for e in expected.edges}; oe={e.id:e for e in observed.edges}
    for nid in sorted(en.keys()-on.keys()):
        ev.append(ResidualEvent("NODE_MISSING","node",nid,None,asdict(en[nid]),None))
    for nid in sorted(on.keys()-en.keys()):
        ev.append(ResidualEvent("NODE_UNEXPECTED","node",nid,None,None,asdict(on[nid])))
    for nid in sorted(en.keys()&on.keys()):
        for fld,a,b in _field_diff(asdict(en[nid]),asdict(on[nid])):
            ev.append(ResidualEvent("NODE_ATTR_MISMATCH","node",nid,fld,a,b))
    for eid in sorted(ee.keys()-oe.keys()):
        ev.append(ResidualEvent("EDGE_MISSING","edge",eid,None,asdict(ee[eid]),None))
    for eid in sorted(oe.keys()-ee.keys()):
        ev.append(ResidualEvent("EDGE_UNEXPECTED","edge",eid,None,None,asdict(oe[eid])))
    for eid in sorted(ee.keys()&oe.keys()):
        for fld,a,b in _field_diff(asdict(ee[eid]),asdict(oe[eid])):
            ev.append(ResidualEvent("EDGE_ATTR_MISMATCH","edge",eid,fld,a,b))
    # Safety invariant: residual schema cannot smuggle diagnosis/cause.
    for x in ev:
        if any(k in asdict(x) for k in ("cause","diagnosis","because")):
            raise VerifyError("residual illegally contains causal semantics")
    return tuple(ev)


def compile_view(snapshot: GraphSnapshot, lens: str, *, expected: Optional[GraphSnapshot]=None) -> GraphView:
    if lens not in LENSES: raise VerifyError("bad lens")
    verify_snapshot(snapshot)
    if lens=="LITERAL":
        trace={f"node:{n.id}":(n.id,) for n in snapshot.nodes}
        trace.update({f"edge:{e.id}":(e.id,) for e in snapshot.edges})
        return GraphView(lens,snapshot.root,snapshot.nodes,snapshot.edges,trace,{"projection":"identity"})
    if lens=="SKEPTICAL":
        nodes=tuple(n for n in snapshot.nodes if n.evidence_class!="VERIFIED" or bool(n.attrs.get("contradiction")))
        keep={n.id for n in nodes}
        edges=tuple(e for e in snapshot.edges if e.src in keep and e.dst in keep and (e.evidence_class!="VERIFIED" or bool(e.attrs.get("contradiction"))))
        trace={f"node:{n.id}":(n.id,) for n in nodes}; trace.update({f"edge:{e.id}":(e.id,) for e in edges})
        return GraphView(lens,snapshot.root,nodes,edges,trace,{"projection":"weak_or_contradictory"})
    if lens=="ABSTRACT":
        groups=defaultdict(list)
        for n in snapshot.nodes: groups[n.kind].append(n)
        anodes=[]; trace={}; node_to_group={}
        for kind, members in sorted(groups.items()):
            gid=f"ABSTRACT::{kind}"
            anodes.append(GraphNode(gid,f"{kind} ({len(members)})","abstract",{"member_count":len(members)},"INFERRED",tuple(sorted({r for n in members for r in n.source_refs}))))
            trace[f"node:{gid}"]=tuple(sorted(n.id for n in members))
            for n in members: node_to_group[n.id]=gid
        counts=defaultdict(list)
        for e in snapshot.edges:
            a,b=node_to_group[e.src],node_to_group[e.dst]
            if a!=b: counts[(a,b,e.relation)].append(e.id)
        aedges=[]
        for i,((a,b,rel),members) in enumerate(sorted(counts.items())):
            eid=f"ABSTRACT_EDGE::{i:04d}"
            aedges.append(GraphEdge(eid,a,b,f"{rel} ×{len(members)}",{"member_count":len(members)},"INFERRED"))
            trace[f"edge:{eid}"]=tuple(sorted(members))
        return GraphView(lens,snapshot.root,tuple(anodes),tuple(aedges),trace,{"projection":"group_by_kind"})
    # RESIDUAL lens requires expected state.
    if expected is None: raise VerifyError("RESIDUAL lens requires expected snapshot")
    residuals=derive_residual(expected,snapshot)
    union_nodes={n.id:n for n in expected.nodes}; union_nodes.update({n.id:n for n in snapshot.nodes})
    union_edges={e.id:e for e in expected.edges}; union_edges.update({e.id:e for e in snapshot.edges})
    touched_nodes=set(); touched_edges=set()
    for r in residuals:
        (touched_nodes if r.target_type=="node" else touched_edges).add(r.target_id)
    # Include endpoints for touched edges so residual remains readable.
    for eid in list(touched_edges):
        e=union_edges[eid]; touched_nodes|={e.src,e.dst}
    rnodes=[]; trace={}
    rtypes=defaultdict(list)
    for r in residuals: rtypes[(r.target_type,r.target_id)].append(r.type)
    for nid in sorted(touched_nodes):
        n=union_nodes[nid]
        attrs={**n.attrs,"residual_types":sorted(set(rtypes.get(("node",nid),[])))}
        rnodes.append(GraphNode(n.id,n.label,n.kind,attrs,n.evidence_class,n.source_refs)); trace[f"node:{nid}"]=(nid,)
    redges=[]
    for eid in sorted(touched_edges):
        e=union_edges[eid]
        attrs={**e.attrs,"residual_types":sorted(set(rtypes.get(("edge",eid),[])))}
        redges.append(GraphEdge(e.id,e.src,e.dst,e.relation,attrs,e.evidence_class,e.source_refs)); trace[f"edge:{eid}"]=(eid,)
    return GraphView(lens,snapshot.root,tuple(rnodes),tuple(redges),trace,{"residual_count":len(residuals),"events":[asdict(x) for x in residuals]})

# ---------- deterministic layout/render ----------
@dataclass(frozen=True)
class Box:
    id: str; x: float; y: float; w: float; h: float; rank: int; order: int

def _rank(nodes: Tuple[GraphNode,...], edges: Tuple[GraphEdge,...]) -> Dict[str,int]:
    sys.setrecursionlimit(max(10000, len(nodes)*4+100))
    ids={n.id for n in nodes}; adj=defaultdict(list); indeg={i:0 for i in ids}
    # feedback-like relations are overlays, not rank constraints.
    rank_edges=[e for e in edges if e.relation.lower() not in {"feedback","contradicts","contradiction"}]
    # SCC condense for cycle safety.
    index=0; stack=[]; on=set(); idx={}; low={}; comps=[]
    def dfs(v):
        nonlocal index
        idx[v]=low[v]=index; index+=1; stack.append(v); on.add(v)
        for e in rank_edges:
            if e.src!=v: continue
            w=e.dst
            if w not in idx: dfs(w); low[v]=min(low[v],low[w])
            elif w in on: low[v]=min(low[v],idx[w])
        if low[v]==idx[v]:
            c=[]
            while True:
                w=stack.pop(); on.remove(w); c.append(w)
                if w==v: break
            comps.append(tuple(sorted(c)))
    for v in sorted(ids):
        if v not in idx: dfs(v)
    ci={n:i for i,c in enumerate(comps) for n in c}; cadj=defaultdict(set); cind=[0]*len(comps)
    for e in rank_edges:
        a,b=ci[e.src],ci[e.dst]
        if a!=b and b not in cadj[a]: cadj[a].add(b); cind[b]+=1
    q=deque(sorted([i for i,d in enumerate(cind) if d==0],key=lambda i:comps[i][0])); cr=[0]*len(comps)
    while q:
        a=q.popleft()
        for b in sorted(cadj[a],key=lambda i:comps[i][0]):
            cr[b]=max(cr[b],cr[a]+1); cind[b]-=1
            if cind[b]==0: q.append(b)
    return {n:cr[ci[n]] for n in ids}

def layout_view(view: GraphView, width_min=1000) -> Tuple[Dict[str,Box],int,int]:
    ranks=_rank(view.nodes,view.edges); by=defaultdict(list)
    for n in view.nodes: by[ranks[n.id]].append(n)
    boxes={}; margin=70; rgap=260; vgap=36; nw=190; nh=72
    maxn=max((len(x) for x in by.values()),default=1)
    height=max(360,margin*2+maxn*nh+max(0,maxn-1)*vgap)
    for r in sorted(by):
        ns=sorted(by[r],key=lambda n:(n.kind,n.id)); span=len(ns)*nh+max(0,len(ns)-1)*vgap; y=margin+(height-2*margin-span)/2
        for order,n in enumerate(ns):
            boxes[n.id]=Box(n.id,margin+r*rgap,y,nw,nh,r,order); y+=nh+vgap
    width=max(width_min, margin*2+(max(ranks.values()) if ranks else 0)*rgap+nw)
    return boxes,int(width),int(height)

def _state_for_node(n:GraphNode)->str:
    rs=set(n.attrs.get("residual_types",[]))
    if "NODE_MISSING" in rs: return "missing"
    if "NODE_UNEXPECTED" in rs: return "unexpected"
    if any("MISMATCH" in x for x in rs): return "changed"
    return "normal"

def _state_for_edge(e:GraphEdge)->str:
    rs=set(e.attrs.get("residual_types",[]))
    if "EDGE_MISSING" in rs: return "missing"
    if "EDGE_UNEXPECTED" in rs: return "unexpected"
    if any("MISMATCH" in x for x in rs): return "changed"
    return "normal"

def render_svg(view:GraphView, title:str) -> Tuple[bytes,Dict[str,Any]]:
    boxes,w,h=layout_view(view)
    colors={"normal":"#8C9AA8","missing":"#FF6B6B","unexpected":"#42D392","changed":"#F6C453"}
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
         '<defs><marker id="a" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto"><path d="M0,0 L0,6 L9,3 z" fill="#8290A0"/></marker></defs>',
         '<rect width="100%" height="100%" fill="#0B0F14"/>',
         f'<text x="34" y="36" fill="#F5F7FA" font-family="DejaVu Sans" font-size="21" font-weight="700">{escape(title)}</text>',
         f'<text x="34" y="56" fill="#73808F" font-family="DejaVu Sans" font-size="10">R1 GraphOS {VERSION} · lens {escape(view.lens)} · source {view.source_root[:12]}</text>']
    # edges
    visible_edge_ids=[]
    for e in sorted(view.edges,key=lambda x:x.id):
        a,b=boxes[e.src],boxes[e.dst]; x1=a.x+a.w; y1=a.y+a.h/2; x2=b.x; y2=b.y+b.h/2; mid=(x1+x2)/2
        st=_state_for_edge(e); c=colors[st]; dash=' stroke-dasharray="7 5"' if st=="missing" else ''
        out.append(f'<g data-edge-id="{escape(e.id)}"><polyline points="{x1:.1f},{y1:.1f} {mid:.1f},{y1:.1f} {mid:.1f},{y2:.1f} {x2:.1f},{y2:.1f}" fill="none" stroke="{c}" stroke-width="2"{dash} marker-end="url(#a)"/><text x="{mid:.1f}" y="{(y1+y2)/2-5:.1f}" text-anchor="middle" fill="#AAB3C0" font-family="DejaVu Sans" font-size="9">{escape(e.relation)}</text></g>')
        visible_edge_ids.append(e.id)
    visible_node_ids=[]
    for n in sorted(view.nodes,key=lambda x:x.id):
        b=boxes[n.id]; st=_state_for_node(n); c=colors[st]
        dash=' stroke-dasharray="7 5"' if st=="missing" else ''
        out.append(f'<g data-node-id="{escape(n.id)}"><rect x="{b.x:.1f}" y="{b.y:.1f}" width="{b.w}" height="{b.h}" rx="12" fill="#151C24" stroke="{c}" stroke-width="2"{dash}/><text x="{b.x+b.w/2:.1f}" y="{b.y+31:.1f}" text-anchor="middle" fill="#F5F7FA" font-family="DejaVu Sans" font-size="13" font-weight="700">{escape(n.label)}</text><text x="{b.x+b.w/2:.1f}" y="{b.y+52:.1f}" text-anchor="middle" fill="{c}" font-family="DejaVu Sans" font-size="9">{escape(n.kind)} · {st}</text></g>')
        visible_node_ids.append(n.id)
    out.append(f'<text x="{w-18}" y="{h-14}" text-anchor="end" fill="#56616E" font-family="monospace" font-size="9">red=missing · green=unexpected · amber=changed</text></svg>')
    svg="\n".join(out).encode("utf-8")
    # correspondence verifier independent of geometry semantics.
    txt=svg.decode("utf-8")
    for nid in visible_node_ids:
        if f'data-node-id="{nid}"' not in txt: raise VerifyError(f"render missing node {nid}")
    for eid in visible_edge_ids:
        if f'data-edge-id="{eid}"' not in txt: raise VerifyError(f"render missing edge {eid}")
    return svg,{"visible_nodes":visible_node_ids,"visible_edges":visible_edge_ids,"correspondence_ok":True,"width":w,"height":h}


def save_render(view:GraphView, out_prefix:Path, title:str) -> Dict[str,Any]:
    svg,rv=render_svg(view,title); out_prefix.parent.mkdir(parents=True,exist_ok=True)
    svg_p=out_prefix.with_suffix(".svg"); svg_p.write_bytes(svg)
    png_p=out_prefix.with_suffix(".png"); png_sha=None
    try:
        import cairosvg
        cairosvg.svg2png(bytestring=svg,write_to=str(png_p))
        png_sha=_sha(png_p.read_bytes())
    except Exception:
        png_p=None
    evidence={"engine":"R1 GraphOS","version":VERSION,"lens":view.lens,"source_root":view.source_root,
              "view_sha256":_sha(_canon({"lens":view.lens,"nodes":[asdict(x) for x in view.nodes],"edges":[asdict(x) for x in view.edges],"trace":view.trace,"metadata":view.metadata})),
              "svg_sha256":_sha(svg),"png_sha256":png_sha,"render_verification":rv}
    evp=out_prefix.with_suffix(".evidence.json"); evp.write_text(json.dumps(evidence,indent=2,sort_keys=True))
    return {"svg":str(svg_p),"png":str(png_p) if png_p else None,"evidence":str(evp),**evidence}


def snapshot_from_dict(d:Dict[str,Any])->GraphSnapshot:
    c=GraphCoordinate(**d["coordinate"])
    return GraphSnapshot(d["frame_id"],c,tuple(_mk_node(x) for x in d.get("nodes",[])),tuple(_mk_edge(x) for x in d.get("edges",[])),d.get("parent_root"),d.get("metadata",{}))

# ---------- incremental materialization / stable-layout research ----------
def delta_affected_ids(base: GraphSnapshot, delta: GraphDelta) -> Dict[str,Tuple[str,...]]:
    """Return semantic elements that must be rematerialized for this delta.
    Includes directly changed items and endpoint nodes of changed edges, but not the entire graph.
    """
    if delta.base_root != base.root: raise StaleBaseError("stale base")
    nodes=set(); edges=set()
    bedges={e.id:e for e in base.edges}
    for op in delta.operations:
        if op.op.endswith("NODE"):
            nodes.add(op.target_id)
        elif op.op.endswith("EDGE"):
            edges.add(op.target_id)
            if op.op=="REMOVE_EDGE" and op.target_id in bedges:
                e=bedges[op.target_id]; nodes|={e.src,e.dst}
            elif op.value:
                if op.value.get("src"): nodes.add(op.value["src"])
                if op.value.get("dst"): nodes.add(op.value["dst"])
    return {"nodes":tuple(sorted(nodes)),"edges":tuple(sorted(edges))}

def stable_layout_view(view: GraphView, prior: Optional[Dict[str,Box]]=None) -> Tuple[Dict[str,Box],int,int]:
    """Preserve positions for existing nodes; place new nodes deterministically.
    This is a local-stability layout candidate, not yet a universal layout optimum.
    """
    fresh,w,h=layout_view(view)
    if not prior: return fresh,w,h
    out={}
    occupied=[]
    # Existing nodes remain exactly pinned.
    for n in sorted(view.nodes,key=lambda x:x.id):
        if n.id in prior:
            out[n.id]=prior[n.id]; occupied.append(prior[n.id])
    # New nodes start at fresh rank x, then choose nearest non-overlap slot to neighbor centroid/fresh y.
    incoming=defaultdict(list); outgoing=defaultdict(list)
    for e in view.edges: outgoing[e.src].append(e.dst); incoming[e.dst].append(e.src)
    for n in sorted(view.nodes,key=lambda x:x.id):
        if n.id in out: continue
        f=fresh[n.id]
        neighbor_boxes=[out[x] for x in incoming[n.id]+outgoing[n.id] if x in out]
        target_y=(sum(b.y+b.h/2 for b in neighbor_boxes)/len(neighbor_boxes)-f.h/2) if neighbor_boxes else f.y
        candidates=[target_y]
        for k in range(1,20): candidates.extend([target_y+k*108,target_y-k*108])
        chosen=None
        for y in candidates:
            y=max(70,y); b=Box(n.id,f.x,y,f.w,f.h,f.rank,f.order)
            if all(b.x+b.w<=o.x or o.x+o.w<=b.x or b.y+b.h<=o.y or o.y+o.h<=b.y for o in occupied):
                chosen=b; break
        chosen=chosen or f; out[n.id]=chosen; occupied.append(chosen)
    w=max(1000,int(max((b.x+b.w for b in out.values()),default=900)+70))
    h=max(360,int(max((b.y+b.h for b in out.values()),default=290)+70))
    return out,w,h

def incremental_patch(base:GraphSnapshot, delta:GraphDelta, updated:GraphSnapshot) -> Dict[str,Any]:
    affected=delta_affected_ids(base,delta)
    full_elements=len(updated.nodes)+len(updated.edges)
    changed_elements=len(affected["nodes"])+len(affected["edges"])
    return {
        "base_root":base.root,"updated_root":updated.root,"delta_root":delta.delta_root,
        "affected_nodes":affected["nodes"],"affected_edges":affected["edges"],
        "full_elements":full_elements,"incremental_elements":changed_elements,
        "avoided_elements":full_elements-changed_elements,
        "avoided_fraction":(full_elements-changed_elements)/full_elements if full_elements else 0.0,
    }

# ---------- E012-E015 special graph operators ----------
def compile_evidence_view(snapshot:GraphSnapshot) -> GraphView:
    """Evidence/contradiction view: preserves semantic items with evidence or contradiction relations."""
    verify_snapshot(snapshot)
    keep_edges=tuple(e for e in snapshot.edges if e.relation.lower() in {"supports","contradicts","evidence","provenance"} or e.source_refs)
    keep_nodes=set()
    for e in keep_edges: keep_nodes|={e.src,e.dst}
    keep_nodes|={n.id for n in snapshot.nodes if n.source_refs or bool(n.attrs.get("contradiction"))}
    nodes=tuple(n for n in snapshot.nodes if n.id in keep_nodes)
    trace={f"node:{n.id}":(n.id,) for n in nodes}; trace.update({f"edge:{e.id}":(e.id,) for e in keep_edges})
    return GraphView("EVIDENCE",snapshot.root,nodes,keep_edges,trace,{"projection":"evidence_and_contradiction"})

def compile_temporal_view(before:GraphSnapshot, after:GraphSnapshot) -> GraphView:
    """A transition view over two frames; does not infer causality."""
    verify_snapshot(before); verify_snapshot(after)
    residual=derive_residual(before,after)
    nodes=(
      GraphNode(f"FRAME::{before.frame_id}",before.frame_id,"frame",{"root":before.root},"VERIFIED"),
      GraphNode(f"FRAME::{after.frame_id}",after.frame_id,"frame",{"root":after.root,"residual_count":len(residual)},"OBSERVED"),
    )
    edge=GraphEdge(f"TRANSITION::{before.frame_id}->{after.frame_id}",nodes[0].id,nodes[1].id,"NEXT_FRAME",{"residual_count":len(residual)},"OBSERVED")
    trace={f"node:{nodes[0].id}":tuple(n.id for n in before.nodes),f"node:{nodes[1].id}":tuple(n.id for n in after.nodes),f"edge:{edge.id}":tuple(f"{r.target_type}:{r.target_id}" for r in residual)}
    return GraphView("TEMPORAL",after.root,nodes,(edge,),trace,{"from_root":before.root,"to_root":after.root,"events":[asdict(r) for r in residual]})

def dependency_blast_radius(snapshot:GraphSnapshot, start_ids:Tuple[str,...], relations:Tuple[str,...]=("depends_on","feeds","requires","next","gates","allows","produces","routes")) -> Dict[str,Any]:
    verify_snapshot(snapshot)
    known={n.id for n in snapshot.nodes}
    if any(s not in known for s in start_ids): raise VerifyError("blast radius unknown start")
    rels={x.lower() for x in relations}; adj=defaultdict(list)
    for e in snapshot.edges:
        if e.relation.lower() in rels: adj[e.src].append((e.dst,e.id))
    seen=set(start_ids); q=deque(start_ids); edges=set()
    while q:
        u=q.popleft()
        for v,eid in sorted(adj[u]):
            edges.add(eid)
            if v not in seen: seen.add(v); q.append(v)
    return {"start":tuple(sorted(start_ids)),"affected_nodes":tuple(sorted(seen-set(start_ids))),"affected_edges":tuple(sorted(edges)),"affected_count":len(seen-set(start_ids))}

class LazyCoordinateRegistry:
    """All 640 descriptors exist; graph snapshots materialize only when activated."""
    def __init__(self):
        self._descriptors=tuple(GraphCoordinate(s,f,l) for s in SUPERFAMILIES for f in FUNCTIONS for l in LENSES)
        self._active:Dict[str,GraphSnapshot]={}
    @property
    def descriptor_count(self): return len(self._descriptors)
    @property
    def active_count(self): return len(self._active)
    @property
    def descriptors(self): return self._descriptors
    def activate(self,coord:GraphCoordinate,frame_id:str="INIT") -> GraphSnapshot:
        key=coord.local_key
        if key not in self._active:
            self._active[key]=GraphSnapshot(frame_id,coord,(),(),None,{"lazy_materialized":True})
        return self._active[key]
    def deactivate(self,coord:GraphCoordinate): self._active.pop(coord.local_key,None)
    def manifest_hash(self)->str:
        return _sha(_canon([{"local_key":c.local_key,"canonical_id":c.canonical_id} for c in self._descriptors]))

# ---------- E016/E017 + incremental layout v0.2 ----------
def compile_graph_of_graphs(snapshots:Tuple[GraphSnapshot,...], coordinate:Optional[GraphCoordinate]=None) -> GraphView:
    """Summarize graph snapshots as meta-nodes while retaining drill-down trace."""
    if not snapshots: raise VerifyError("graph-of-graphs empty")
    for s in snapshots: verify_snapshot(s)
    nodes=[]; trace={}; root_material=[]
    for i,s in enumerate(sorted(snapshots,key=lambda x:(x.coordinate.local_key,x.frame_id,x.root))):
        mid=f"META::{i:04d}"
        label=f"{s.coordinate.superfamily}/{s.coordinate.function}/{s.coordinate.lens}"
        nodes.append(GraphNode(mid,label,"meta",{"node_count":len(s.nodes),"edge_count":len(s.edges),"graph_root":s.root},"VERIFIED"))
        trace[f"node:{mid}"]=tuple([f"root:{s.root}"]+[f"node:{n.id}" for n in s.nodes]+[f"edge:{e.id}" for e in s.edges])
        root_material.append(s.root)
    # Metadata links only when parent_root corresponds to another included snapshot.
    byroot={s.root:i for i,s in enumerate(sorted(snapshots,key=lambda x:(x.coordinate.local_key,x.frame_id,x.root)))}
    edges=[]
    sorted_snaps=sorted(snapshots,key=lambda x:(x.coordinate.local_key,x.frame_id,x.root))
    for i,s in enumerate(sorted_snaps):
        if s.parent_root in byroot:
            j=byroot[s.parent_root]; eid=f"META_EDGE::{j:04d}->{i:04d}"
            edges.append(GraphEdge(eid,f"META::{j:04d}",f"META::{i:04d}","DERIVED_FROM",{},"VERIFIED")); trace[f"edge:{eid}"]=(s.parent_root,s.root)
    src=_sha(_canon(root_material))
    return GraphView("META_GRAPHS",src,tuple(nodes),tuple(edges),trace,{"graph_count":len(snapshots)})

class GraphLedger:
    """Immutable content-addressed snapshot ledger."""
    def __init__(self): self._by_root:Dict[str,GraphSnapshot]={}; self._order=[]
    def commit(self,s:GraphSnapshot)->str:
        verify_snapshot(s); r=s.root
        if r not in self._by_root: self._by_root[r]=s; self._order.append(r)
        return r
    def reopen(self,root:str)->GraphSnapshot:
        if root not in self._by_root: raise VerifyError("unknown graph root")
        s=self._by_root[root]
        if s.root!=root: raise VerifyError("ledger corruption")
        return s
    def rollback(self,root:str)->GraphSnapshot: return self.reopen(root)
    @property
    def roots(self): return tuple(self._order)

def stable_layout_view_fast(view:GraphView, prior:Optional[Dict[str,Box]]=None) -> Tuple[Dict[str,Box],int,int]:
    """Incremental candidate that never calls full layout when prior positions exist.
    Pins existing nodes and places only new nodes from local neighbors.
    """
    if not prior: return layout_view(view)
    out={n.id:prior[n.id] for n in view.nodes if n.id in prior}
    occupied=list(out.values()); incoming=defaultdict(list); outgoing=defaultdict(list)
    for e in view.edges: outgoing[e.src].append(e.dst); incoming[e.dst].append(e.src)
    NW,NH,RGAP,VGAP=190,72,260,36
    for n in sorted(view.nodes,key=lambda x:x.id):
        if n.id in out: continue
        ins=[out[x] for x in incoming[n.id] if x in out]; outs=[out[x] for x in outgoing[n.id] if x in out]
        if ins:
            x=max(b.x+b.w for b in ins)+70
            target_y=sum(b.y+b.h/2 for b in ins)/len(ins)-NH/2
            rank=max(b.rank for b in ins)+1
        elif outs:
            x=max(70,min(b.x for b in outs)-NW-70)
            target_y=sum(b.y+b.h/2 for b in outs)/len(outs)-NH/2
            rank=max(0,min(b.rank for b in outs)-1)
        else:
            # isolated new node: append to right of prior extent.
            x=max((b.x+b.w for b in occupied),default=70)+70; target_y=70; rank=max((b.rank for b in occupied),default=-1)+1
        candidates=[target_y]
        for k in range(1,64): candidates.extend([target_y+k*(NH+VGAP),target_y-k*(NH+VGAP)])
        chosen=None
        for y in candidates:
            y=max(70,y); b=Box(n.id,x,y,NW,NH,rank,0)
            if all(b.x+b.w<=o.x or o.x+o.w<=b.x or b.y+b.h<=o.y or o.y+o.h<=b.y for o in occupied): chosen=b; break
        if chosen is None: raise VerifyError("incremental placement exhausted")
        out[n.id]=chosen; occupied.append(chosen)
    w=max(1000,int(max((b.x+b.w for b in out.values()),default=900)+70)); h=max(360,int(max((b.y+b.h for b in out.values()),default=290)+70))
    return out,w,h
