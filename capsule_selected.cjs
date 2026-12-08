// Additive exact selected-byte bridge; native donor is unchanged.
const fs=require('node:fs'),native=require('./donors/capsule_support/capsule_native.cjs'),{replay}=require('./donors/capsule_support/replay.cjs');
const [file,pin,path]=process.argv.slice(2),text=fs.readFileSync(file,'utf8');
const receipt=replay(text,pin,path);if(receipt.integrity!=='PASS')throw Error('Integrity');
const db=native.parseEnvelope(text),p='/content/'+path,n=db.nodes[p];
for(let off=0;off<n.size;off+=65536)process.stdout.write(Buffer.from(native.readRange(p,off,Math.min(65536,n.size-off),db).bytes));
