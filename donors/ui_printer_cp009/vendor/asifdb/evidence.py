"""Verified Databox v0: exact source-region addresses + snapshot binding."""
import hashlib,json

def evidence_box(objects,logical_id,offset,length):
    info=objects.get_manifest(logical_id);raw=objects.read_range(logical_id,offset,length,expected_manifest_sha=info['manifest_sha'])
    return {'format':'ASIF-DATABOX/1','source_id':logical_id,'event_id':info['event_id'],'manifest_sha':info['manifest_sha'],'offset':offset,'length':length,'range_sha256':hashlib.sha256(raw).hexdigest(),'source_meta':info['manifest']['meta']}
def verify_box(objects,box):
    if box.get('format')!='ASIF-DATABOX/1':raise ValueError('bad box format')
    info=objects.get_manifest(box['source_id'])
    if box['manifest_sha']!=info['manifest_sha'] or box['event_id']!=info['event_id']:return False
    raw=objects.read_range(box['source_id'],box['offset'],box['length'],expected_manifest_sha=box['manifest_sha'])
    return hashlib.sha256(raw).hexdigest()==box['range_sha256']
