"""Recovered GraphOS CP002 used before rendering and on content-bound revisions."""
from donors.r1_graphos import GraphCoordinate,GraphNode,GraphEdge,GraphSnapshot,dependency_blast_radius,verify_snapshot,snapshot_from_dict,GraphDelta,GraphOperation,apply_delta
import hashlib

def plan(brief,pages,endpoint=None):
    endpoint=endpoint or {};nodes=[GraphNode('endpoint',endpoint.get('title','Published static site'),'endpoint',{'profile':endpoint.get('profile'),'style':endpoint.get('style'),'gaps':endpoint.get('gaps',[])},'HYPOTHESIS')];edges=[]
    for k,v in brief['fields'].items():nodes.append(GraphNode('brief:'+k,k,'obligation',{'origin':v['origin'],'value':v['value']},'OBSERVED'))
    for source in endpoint.get('inventory',[]):
        sid='source:'+source['id'];
        if not any(n.id==sid for n in nodes):nodes.append(GraphNode(sid,source['name'],'source',{'sha256':source['sha256'],'parent_sha256':source['parent_sha256']},'OBSERVED'))
    providers=set()
    for i,page in enumerate(pages):
        pid='page:'+str(i);nodes.append(GraphNode(pid,page['title'],'artifact',{'path':page['path'],'role':page.get('role'),'provider':page.get('provider'),'items':page.get('items',[])},'HYPOTHESIS'));edges.append(GraphEdge(pid+':out',pid,'endpoint','feeds'))
        provider=page.get('provider')
        if provider:
            jid='joint:'+provider
            if jid not in providers:nodes.append(GraphNode(jid,provider,'provider',{'scope':'local bounded renderer'},'OBSERVED'));providers.add(jid)
            edges.append(GraphEdge(pid+':provider',jid,pid,'feeds'))
        for j,sid in enumerate(dict.fromkeys(page.get('items',[]))):edges.append(GraphEdge(pid+':source:'+str(j),'source:'+sid,pid,'feeds'))
        for k in brief['fields']:edges.append(GraphEdge(pid+':'+k,'brief:'+k,pid,'feeds'))
    s=GraphSnapshot('SUN-static',GraphCoordinate('REASONING','RECORD','LITERAL'),tuple(nodes),tuple(edges));return pack(s)

def pack(s):return {'snapshot':s.canonical_object(),'root':s.root,'structure':verify_snapshot(s),'scope':'bounded local endpoint-first GraphOS graph, not native backward compiler'}
def impact(graph,n):return dependency_blast_radius(snapshot_from_dict(graph['snapshot']),('page:'+str(n),))
def bind(graph,pages,members):
    base=snapshot_from_dict(graph['snapshot']);ops=[];nodes={x.id:x for x in base.nodes}
    for n,page in enumerate(pages):
        pid='page:'+str(n);node=nodes[pid];ops.append(GraphOperation('UPDATE_NODE',pid,{'attrs':{**node.attrs,'content_sha256':hashlib.sha256(members[page['path']]).hexdigest()},'evidence_class':'OBSERVED'}))
    return pack(apply_delta(base,GraphDelta(base.root,tuple(ops),base.frame_id)))
def revise(graph,n,title,content):
    base=snapshot_from_dict(graph['snapshot']);pid='page:'+str(n);node=next(x for x in base.nodes if x.id==pid)
    delta=GraphDelta(base.root,(GraphOperation('UPDATE_NODE',pid,{'label':title,'attrs':{**node.attrs,'content_sha256':hashlib.sha256(content).hexdigest()}}),),base.frame_id)
    return pack(apply_delta(base,delta))


def backward_order(graph):
    """Traverse required predecessors from the endpoint; local acyclic schedule."""
    s=snapshot_from_dict(graph['snapshot']);incoming={n.id:[] for n in s.nodes};nodes={n.id:n for n in s.nodes}
    for e in s.edges:incoming[e.dst].append(e.src)
    order=[];done=set();active=set()
    def visit(k):
        if k in done:return
        if k in active:raise ValueError('Cyclic local scaffold')
        active.add(k)
        for x in incoming[k]:visit(x)
        active.remove(k);done.add(k);order.append(k)
    visit('endpoint')
    return [int(x.split(':')[1]) for x in order if nodes[x].kind=='artifact']
