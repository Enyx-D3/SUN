// Native Capsule parser and readRange + SUN SHA-256 receipt boundary.
const fs=require('node:fs'),crypto=require('node:crypto'),native=require('./capsule_native.cjs');
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
function replay(text,expected,selected){
 if(!/^[a-f0-9]{64}$/.test(expected))throw Error('Pinned trusted index SHA256 required');
 if(Buffer.byteLength(text)>12*1048576)throw Error('Capsule input budget');
 const db=native.parseEnvelope(text);
 function read(p){const n=db.nodes[p];if(!n||n.type!=='file'||n.size>6*1048576)throw Error('Missing/oversize file');const out=Buffer.alloc(n.size);for(let off=0;off<n.size;off+=65536){const r=native.readRange(p,off,Math.min(65536,n.size-off),db);out.set(r.bytes,off);}return out;}
 const b=read('/indexes/sun-integrity.json');if(hash(b)!==expected)throw Error('Trusted index mismatch');const idx=JSON.parse(b);
 if(idx.schema!=='sun.capsule.bridge/1')throw Error('Bad index schema');
 const paths=selected?[selected]:Object.keys(idx.members);let count=0,bytes=0;
 for(const p of paths){if(!Object.hasOwn(idx.members,p))throw Error('Unknown member');const raw=read('/content/'+p),m=idx.members[p];if(raw.length!==m.bytes||hash(raw)!==m.sha256)throw Error('Content mismatch: '+p);count++;bytes+=raw.length;}
 return {membersReplayed:count,bytes,sourceZip:idx.source_zip_sha256,scope:selected?'one member':'all indexed members',integrity:'PASS'};
}
module.exports={replay};if(require.main===module){const [p,h,member]=process.argv.slice(2);console.log(JSON.stringify(replay(fs.readFileSync(p,'utf8'),h,member)));}
