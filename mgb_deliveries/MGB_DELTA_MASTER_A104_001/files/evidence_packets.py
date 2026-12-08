"""A104-compatible provisional port, not the original universal A104 runtime.
Uses SUN's existing native LiveLab/CP064 evidence retrieval. Source text is data.
"""
import hashlib
from pathlib import PurePosixPath
from compiler import source_parts

# Intersection of the current SUN and native LiveLab indexing extensions.
INDEXED = {'.txt','.md','.csv','.json','.html','.css','.js'}
MAX_LINE = 16384
MAX_SOURCE = 1_000_000

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def extract(package, fields, limit=10):
    import sun
    if not isinstance(fields,dict) or not 1 <= len(fields) <= 16:
        raise ValueError('1–16 named field queries required')
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError('limit must be 1–20 per field')
    for key, q in fields.items():
        if not isinstance(key,str) or not key.strip() or len(key)>100 or not isinstance(q,str) or not q.strip() or len(q)>200:
            raise ValueError('Invalid field name or lexical query')
    if package not in sun.GRAPHS or package not in sun.MANIFESTS:
        raise ValueError('Locally manufactured package required')
    approval=sun.MANIFESTS[package].get('approval')
    if not approval or approval not in sun.BRIEFS or approval not in sun.APPROVALS:
        raise ValueError('Approved source brief required')
    brief=sun.BRIEFS[approval]
    if sun.digest(brief)!=approval:
        raise ValueError('Approved brief digest mismatch')
    for record in brief['sources']:
        if sha(sun.FILES[record['sha256']])!=record['sha256']:
            raise ValueError('Approved source digest mismatch')
    sources={}; coverage=[]
    for path,raw,parent in source_parts(brief,sun.FILES):
        identity=(parent,path)
        if identity in sources:
            if sources[identity]!=raw: raise ValueError('Ambiguous source identity')
            continue
        sources[identity]=raw
        ext=PurePosixPath(path).suffix.lower()
        reason=None
        if ext not in INDEXED: reason='unsupported_by_current_lexical_port'
        elif len(raw)>MAX_SOURCE: reason='source_size_limit'
        else:
            try: raw.decode('utf-8')
            except UnicodeDecodeError: reason='not_utf8'
        omitted=0 if reason else sum(len(p.rstrip(b'\r\n'))>MAX_LINE for p in raw.splitlines(keepends=True))
        coverage.append({'parent_sha256':parent,'path':path,'source_sha256':sha(raw),'bytes':len(raw),'status':'not_indexed' if reason else 'partial' if omitted else 'eligible','reason':reason,'oversized_lines':omitted})
    incomplete=any(c['status']!='eligible' for c in coverage)
    out={}
    for name, query in fields.items():
        result=sun.source_search(package,query,limit)
        packets=[]
        for hit in result['results']:
            if hit['project']!=approval or not hit.get('verified_against_asif'):
                raise ValueError('Untrusted retrieval scope')
            ident=(hit['parent_sha256'],hit['path']); raw=sources.get(ident)
            if raw is None or sha(raw)!=hit['source_sha256']:
                raise ValueError('Evidence source identity mismatch')
            start,length=hit['byte_start'],hit['byte_length']
            if type(start) is not int or type(length) is not int or start<0 or length<0 or start+length>len(raw):
                raise ValueError('Invalid evidence span')
            span=raw[start:start+length]
            # Independently establish the exact line and coordinates from the original bytes.
            lines=raw.splitlines(keepends=True); line=hit['line']
            if type(line) is not int or not 1<=line<=len(lines) or start!=sum(map(len,lines[:line-1])) or span!=lines[line-1].rstrip(b'\r\n'):
                raise ValueError('Evidence line coordinate mismatch')
            content=span.decode('utf-8')
            if content[:500]!=hit['text']:
                raise ValueError('Evidence display excerpt mismatch')
            packets.append({'schema':'sun.evidence_packet/1','provider':'LiveLab CP004 + CP064; provisional A104 port','approval':approval,'package':package,'source':{'parent_sha256':ident[0],'path':ident[1],'sha256':sha(raw),'logical_id':hit['logical_id']},'span':{'line':line,'byte_start':start,'byte_length':length,'sha256':sha(span),'text':content},'display_excerpt':hit['text'],'authority':'approved-source lexical candidate; not a verified factual claim','semantic_confidence':None})
        out[name]={'query':query,'status':'candidates' if packets else 'no_lexical_candidate','packets':packets,'missing_field_diagnostic':None if packets else 'Unresolved field; absence of lexical matches is not evidence of absence.','limit_reached':len(packets)==limit,'partial_source_coverage':incomplete}
    return {'schema':'sun.evidence_batch/1','package':package,'approval':approval,'coverage':coverage,'fields':out,'scope':'Authorized local source brief only; UTF-8 lexical candidates; PDF/Office/semantic extraction not implemented.'}
