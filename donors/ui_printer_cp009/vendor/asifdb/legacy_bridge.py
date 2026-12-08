"""CP059 exact-byte bridge to recovered Sept 15 original ASIF V1 reference format.
Uses legacy reader/packer verbatim; conversion via bounded file interface.
The original V1 reader keeps chunks in its own cache, limiting huge model imports.
"""
import hashlib,os,tempfile
from pathlib import Path
from .paged import PagedObjects
from .legacy.asif_v1_reference import ASIFReader,ASIFPacker,sha256_file

def import_legacy(pkg_path,database:PagedObjects,namespace='legacy:'):
    package=Path(pkg_path)
    digest=sha256_file(package)
    reader=ASIFReader(package)
    result=[]
    try:
        for asset_id,asset in reader.assets.items():
            if len(asset_id)>160 or not asset_id or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-' for c in asset_id):raise ValueError('legacy alias requires safe name')
            logical_id=namespace+asset_id
            with tempfile.TemporaryDirectory(prefix='asif-legacy-import-') as folder:
                outfile=Path(folder)/'original.bin'
                exact_sha=reader.extract(asset_id,outfile)
                if exact_sha!=asset['sha256']:raise ValueError('legacy SHA mismatch')
                meta={'format_source':'ASIFV1','source_package_sha256':digest,'source_asset_sha256':exact_sha,'source_asset_id':asset_id,'source_name':asset.get('name',''),'legacy_chunk_size':reader.header['chunk_size']}
                out=database.create_file(logical_id,outfile,meta=meta)
                result.append({'logical_id':logical_id,'size':out['size'],'source_sha256':exact_sha,'manifest_sha':out['manifest_sha']})
    finally:reader.close()
    return result

def export_legacy(database:PagedObjects,logical_id,destination,alias='converted'):
    target=Path(destination);target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='asif-legacy-export-') as folder:
        raw=Path(folder)/'exact.bin'
        receipt=database.materialize(logical_id,raw)
        ASIFPacker().pack(target,(alias,raw),[])
        reader=ASIFReader(target)
        try:
            ok=reader.verify(alias)
            if len(ok)!=1 or not ok[0][1] or ok[0][2]!=receipt['sha256']:raise ValueError('legacy export exact verification failed')
        finally:reader.close()
    return {'asif_v1_path':str(target),'asset_id':alias,'asset_sha256':receipt['sha256'],'asif_v1_sha256':sha256_file(target)}
