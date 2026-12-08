"""Block-aware incremental anti-entropy for CP052 multiwriter journal.
All referenced CAS fragments arrive before a manifest event becomes visible.
"""
import json
from federation.mesh import Mesh,Client,Peer,PeerError
from .objects import validate_manifest,MAGIC_PAGED

class BlockMesh(Mesh):
    def _refs(self,event,reader):
        if event['op']!='put' or not event['obj'].startswith('asifdb:'):return []
        manifest=validate_manifest(json.loads(reader(event['digest'])))
        if 'asifdb:'+manifest['logical_id']!=event['obj']:raise ValueError('ASIF manifest/object identity mismatch')
        if manifest['format']==MAGIC_PAGED:
            pages=list(manifest['pages'].values())
            block_refs=set(pages)
            for page_sha in pages:
                page=json.loads(reader(page_sha))
                if not isinstance(page,dict) or len(page)>256:raise ValueError('invalid page')
                for b in page.values():block_refs.add(b['stored_sha'])
            return sorted(block_refs)
        return sorted({b['stored_sha'] for b in manifest['blocks'].values()})
    def pull(self,peer:Peer):
        if not peer.permit_pull or peer.role=='search':return {'events':0,'batches':0,'blobs':0,'blocks':0}
        client=Client(peer);accepted=batches=blobs=blocks=0
        for _ in range(10000):
            events=client.events(self.store.clock(),self.batch)
            if not events:break
            for e in events:
                dig=e['digest']
                if dig and not self.store.has_blob(dig):
                    data=client.blob(dig)
                    if len(data)!=e['size']:raise ValueError('event size mismatch')
                    self.store.put_blob(data);blobs+=1
                if dig:
                    def remote_or_local(d):
                        nonlocal blocks
                        try:return self.store.get_blob(d)
                        except (FileNotFoundError,ValueError):
                            result=client.blob(d);self.store.put_blob(result);blocks+=1;return result
                    for block in self._refs(e,remote_or_local):
                        remote_or_local(block)
            accepted+=self.store.ingest(events);batches+=1
            if len(events)<self.batch:break
        else:raise TimeoutError('pull exceeded pagination bound')
        return {'events':accepted,'batches':batches,'blobs':blobs,'blocks':blocks}
    def push(self,peer:Peer):
        if not peer.permit_push or peer.role=='search':return {'events':0,'batches':0,'blobs':0,'blocks':0}
        client=Client(peer);accepted=batches=blobs=blocks=0
        for _ in range(10000):
            events=self.store.changes(client.status()['clock'],self.batch)
            if not events:break
            for e in events:
                dig=e['digest']
                if dig:
                    data=self.store.get_blob(dig)
                    for block in self._refs(e,self.store.get_blob):
                        if not client.has_blob(block):client.send_blob(block,self.store.get_blob(block));blocks+=1
                    client.send_blob(dig,data);blobs+=1
            accepted+=client.send_events(events);batches+=1
            if len(events)<self.batch:break
        else:raise TimeoutError('push exceeded pagination bound')
        return {'events':accepted,'batches':batches,'blobs':blobs,'blocks':blocks}
