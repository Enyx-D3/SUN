"""Run real local render batches using the recovered read-only SDK graph planner.
The planner advises; SUN owns execution. Not native general-purpose simulation.
"""
from pathlib import Path
import sys,time,hashlib,json
from collections import defaultdict
from html.parser import HTMLParser
sys.path.insert(0,str(Path(__file__).parent/'donors/spiral/vendor/sdk_graph_accuracy_v23'))
from graph_planner import graph_state
from compiler import simulate,render_page

def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

class Inspect(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.h1=0;self.main=0;self.active=0
    def handle_starttag(self,tag,attrs):
        self.h1+=tag=='h1';self.main+=tag=='main'
        if tag in {'script','iframe','object','embed','form','base'} or any(k.startswith('on') for k,v in attrs): self.active+=1

def inspect_render(raw):
    p=Inspect();p.feed(raw.decode('utf-8'))
    if p.h1<1 or p.main!=1 or p.active:raise ValueError('Output does not satisfy local static page contract')
    return hashlib.sha256(raw).hexdigest()

def run(endpoint,order):
    groups=defaultdict(list)
    for i in order:groups[endpoint['pages'][i]['role']].append(i)
    tasks=[]
    def task(id,deps,weight,cost):
        tasks.append({'id':id,'owner':'SUN','status':'READY','depends_on':deps,'operation':'LOCAL_RENDER','criticality':weight,'cost_units':cost,'expected_verified_gain':0,'evidence_confidence':0})
    task('bind',[],2,1)
    ids={}
    for role,indices in groups.items():
        id='render:'+role;ids[id]=indices;task(id,['bind'],1,len(indices))
    task('assemble',list(ids),2,1)
    state={'schema':'MGB.Cascade.1','tasks':tasks}; members={}; receipt=[]
    for _ in range(len(tasks)):
        route=graph_state(state,'SUN',time.monotonic());chosen=route['next_advisory']
        if not chosen:raise ValueError('Recovered planner could not advance: '+str(route['blocked']))
        if chosen=='bind':result=simulate(endpoint)
        elif chosen=='assemble':
            expected={p['path'] for p in endpoint['pages']}
            if set(members)!=expected:raise ValueError('Missing render outputs')
            result={'page_count':len(members),'content_root':digest({p:hashlib.sha256(x).hexdigest() for p,x in members.items()})}
        else:
            hashes={}
            for i in ids[chosen]:
                p=endpoint['pages'][i]; raw=render_page(endpoint,p);hashes[p['path']]=inspect_render(raw);members[p['path']]=raw
            result={'page_count':len(hashes),'content_root':digest(hashes)}
        item=next(t for t in tasks if t['id']==chosen);item['status']='VERIFIED';item['receipt_sha256']=digest(result)
        receipt.append({'task':chosen,'result':result,'receipt_sha256':item['receipt_sha256'],'advisory_graph':route['graph_digest'],'ready_candidates':len(route['ranked'])})
    return members,{'schema':'sun.workforce/1','scope':'Recovered SDK Graph Accuracy v2.3 advisory planner routes actual local render batches; local static structural checks, not independent aesthetic certification','steps':receipt}
