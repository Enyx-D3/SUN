"""Minimal host-neutral CP058 local command-line client and peer service."""
import argparse,json,os,sys,hashlib
from pathlib import Path
from federation.store import Store
from .paged import PagedObjects
from .http import start

def main(argv=None):
 p=argparse.ArgumentParser(prog='python -m asifdb.cli')
 p.add_argument('--root',required=True);p.add_argument('--node',default='local')
 subs=p.add_subparsers(dest='action',required=True)
 imp=subs.add_parser('import');imp.add_argument('id');imp.add_argument('path')
 inf=subs.add_parser('inspect');inf.add_argument('id')
 rd=subs.add_parser('range');rd.add_argument('id');rd.add_argument('offset',type=int);rd.add_argument('length',type=int);rd.add_argument('output')
 pat=subs.add_parser('patch');pat.add_argument('id');pat.add_argument('offset',type=int);pat.add_argument('path');pat.add_argument('expected_event')
 srv=subs.add_parser('serve');srv.add_argument('--host',default='127.0.0.1');srv.add_argument('--port',default=8788,type=int)
 args=p.parse_args(argv)
 store=Store(args.root,args.node);objects=PagedObjects(store)
 try:
  if args.action=='import':answer=objects.create_file(args.id,args.path)
  elif args.action=='inspect':answer=objects.get_manifest(args.id)
  elif args.action=='range':
   data=objects.read_range(args.id,args.offset,args.length)
   Path(args.output).write_bytes(data);answer={'written':len(data),'sha256':hashlib.sha256(data).hexdigest(),'output':args.output}
  elif args.action=='patch':answer=objects.patch(args.id,args.offset,Path(args.path).read_bytes(),args.expected_event)
  elif args.action=='serve':
   secret=os.environ.get('ASIF_REPLICATION_TOKEN','')
   if len(secret)<16:raise SystemExit('ASIF_REPLICATION_TOKEN must be set (16+ characters)')
   roles={secret:'readwrite'};scopes={}
   app=os.environ.get('ASIF_APP_READ_TOKEN')
   if app:
    roles[app]='asif-read';scopes[app]=os.environ.get('ASIF_APP_READ_PREFIX','public:').split(',')
   srv=start(store,secret,host=args.host,port=args.port,token_roles=roles,token_scopes=scopes)
   print(json.dumps({'running':True,'host':args.host,'port':srv.server_port,'node':args.node}),flush=True)
   try:
    import threading
    threading.Event().wait()
   except KeyboardInterrupt:pass
   finally:srv.shutdown();srv.server_close()
   return 0
  print(json.dumps(answer,sort_keys=True,indent=2));return 0
 finally:store.close()
if __name__=='__main__':raise SystemExit(main())
