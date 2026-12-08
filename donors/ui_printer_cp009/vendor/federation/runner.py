"""Continuous peer mesh anti-entropy service with endpoint config and periodic retries.
Run: python -m federation.runner --config /etc/asif/node.json [--once]
"""
import argparse,json,os,signal,sys,time
from pathlib import Path
from .mesh import Mesh,Peer
from .store import Store
from .server import start

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--config',required=True);ap.add_argument('--once',action='store_true');args=ap.parse_args()
    cfg=json.loads(Path(args.config).read_text());root=cfg['data_dir'];node=cfg['node_id'];interval=max(0.5,float(cfg.get('sync_interval_s',5)))
    secret=os.environ[cfg['listen_token_env']];peers=[]
    for p in cfg.get('peers',[]):
        d=dict(p);d['token']=os.environ[d.pop('token_env')];peers.append(Peer(**d))
    store=Store(root,node)
    srv=start(store,secret,cfg.get('host','127.0.0.1'),int(cfg.get('port',8787)))
    mesh=Mesh(store,peers,batch=int(cfg.get('batch',100)))
    try:
        while True:
            receipt={'node':node,'time':time.time(),'peers':mesh.cycle(),'journal':store.status()}
            print(json.dumps(receipt,sort_keys=True),flush=True)
            if args.once:break
            time.sleep(interval)
    except KeyboardInterrupt:pass
    finally:srv.shutdown();srv.server_close();store.close()
if __name__=='__main__':main()
