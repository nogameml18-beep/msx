/** Experimental bounded HTTP Range source. No persistent cache or URL logging. */
import {TsCapabilityError} from './ts_transport.mjs';
export function createTsRangeSource({CustomSource},url,{blockSize=131072,innerCache=1048576,prefetch='fileSystem',onSourceError=null,maxActiveReads=8,relayTicket=null}={}){
    if(!Number.isInteger(maxActiveReads)||maxActiveReads<1||maxActiveReads>16)throw Error('Invalid concurrent read policy');
    if(![32768,65536,131072].includes(blockSize)||![524288,1048576].includes(innerCache)||!['none','fileSystem','network'].includes(prefetch))throw Error('Invalid range cache policy');
    const parsed=new URL(url,location.href);
    if(!['http:','https:'].includes(parsed.protocol)||parsed.username||parsed.password||!/\.ts$/i.test(parsed.pathname)||(location.protocol==='https:'&&parsed.protocol!=='https:'))throw Error('Invalid TS range source');
    if(relayTicket!==null&&(!/^[A-Za-z0-9_-]{43}$/.test(relayTicket)||parsed.origin!==location.origin||parsed.pathname!=='/api/device/cinema-range.ts'||parsed.search||parsed.hash))throw Error('Invalid media grant destination');
    if(parsed.pathname==='/api/device/cinema-range.ts'&&!relayTicket)throw Error('Missing media grant');
    url=parsed.href;
    const options={credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer'};
    const controller=new AbortController(), blockLimit=blockSize, cacheLimit=8*1024*1024-innerCache, received={bytes:0,calls:0,hits:0,peakCacheBytes:0,evictions:0,activeReads:0,peakActiveReads:0,rejectedReads:0,peakPendingBlocks:0};
    const blocks=new Map(),pending=new Map(),seen=new Set();let cachedBytes=0,queue=Promise.resolve();
    let total=null,strongEtag=null,terminalError=null;
    async function range(start,end){
        assertActive();
        const request=new AbortController();
        const abort=()=>request.abort();
        controller.signal.addEventListener('abort',abort,{once:true});
        const timer=setTimeout(()=>request.abort(),8000);
        try{return await readRange(start,end,request.signal)}catch(e){if(!controller.signal.aborted&&!terminalError)terminalError=e instanceof Error?e:Error('TS range failed');throw terminalError||e}finally{clearTimeout(timer);controller.signal.removeEventListener('abort',abort)}
    }
    async function readRange(start,end,signal){
        const headers={Range:'bytes='+start+'-'+(end-1)};if(relayTicket)headers['X-WV-Media-Grant']=relayTicket;
        const response=await fetch(url,{...options,signal,headers});
        const match=/^bytes (\d+)-(\d+)\/(\d+)$/.exec(response.headers.get('Content-Range')||'');
        if(response.status!==206||!match||Number(match[1])!==start||Number(match[2])!==end-1||
           !Number.isSafeInteger(Number(match[3]))||Number(match[3])<end||
           (total!==null&&Number(match[3])!==total)||Number(response.headers.get('Content-Length'))!==end-start){
            if(response.body)await response.body.cancel();
            // An initial 200 or malformed 206 proves the exact byte-range contract
            // is not available. Do not classify 4xx/5xx or interrupted reads as permanent.
            if(total===null&&(response.status===200||response.status===206))throw new TsCapabilityError('RANGE_UNAVAILABLE');
            throw Error('Origin did not provide the exact bounded range');
        }
        const etag=response.headers.get('ETag');
        const strong=etag&&/^"[^"\r\n]*"$/.test(etag)?etag:null;
        if(strongEtag!==null&&strong!==strongEtag){if(response.body)await response.body.cancel();throw Error('TS source changed during ranged playback')}
        if(total===null)strongEtag=strong;
        total=Number(match[3]);
        const bytes=new Uint8Array(end-start);
        if(!response.body)throw Error('Missing range body');
        const reader=response.body.getReader();let offset=0;
        try{
            for(;;){
                const {done,value}=await reader.read();if(done)break;
                received.bytes+=value.byteLength;
                if(offset+value.byteLength>bytes.length)throw Error('Oversized range body');
                bytes.set(value,offset);offset+=value.byteLength;
            }
        }finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
        if(offset!==bytes.length)throw Error('Truncated range');
        received.calls++;
        return bytes;
    }
    function assertActive(){if(controller.signal.aborted)throw Error('Source disposed');if(terminalError)throw terminalError;}
    async function block(start){
        assertActive();
        if(blocks.has(start)){
            const bytes=blocks.get(start);blocks.delete(start);blocks.set(start,bytes);received.hits++;return bytes;
        }
        if(pending.has(start)){received.hits++;return pending.get(start)}
        // Serialize network reads and coalesce overlapping requests.
        const job=queue.then(async()=>{
            assertActive();
            const bytes=await range(start,Math.min(total,start+blockLimit));
            if(seen.has(start)){received.repeatedBytes=(received.repeatedBytes||0)+bytes.length;const repeated=received.repeatedBlocks||(received.repeatedBlocks=[]);if(repeated.length<256)repeated.push(start/blockLimit);}
            else if(seen.size<65536){seen.add(start);received.uniqueBytes=(received.uniqueBytes||0)+bytes.length;}else received.telemetryTruncated=true;
            if(controller.signal.aborted)throw Error('Source disposed');
            while(cachedBytes+bytes.length>cacheLimit&&blocks.size){
                // Protect the initial program/track metadata and the tail duration probe
                // from eviction by a sequential read, without increasing combined cache budget.
                let oldest;
                for(const key of blocks.keys()){
                    if(key>=512*1024&&key<total-512*1024){oldest=key;break}
                }
                if(oldest===undefined)oldest=blocks.keys().next().value;
                cachedBytes-=blocks.get(oldest).length;blocks.delete(oldest);received.evictions++;
            }
            blocks.set(start,bytes);cachedBytes+=bytes.length;
            received.peakCacheBytes=Math.max(received.peakCacheBytes,cachedBytes);
            return bytes;
        });
        pending.set(start,job);received.peakPendingBlocks=Math.max(received.peakPendingBlocks,pending.size);queue=job.catch(()=>{});
        try{return await job}finally{pending.delete(start)}
    }
    let sizeRequest=null;
    function size(){
        try{assertActive()}catch(e){return Promise.reject(e)}
        if(total!==null)return Promise.resolve(total);
        if(!sizeRequest)sizeRequest=range(0,1).then(()=>total);
        return sizeRequest;
    }
    const source=new CustomSource({
        maxCacheSize:innerCache,prefetchProfile:prefetch,
        handleUnhandledError:error=>{
            if(controller.signal.aborted)return;
            received.backgroundErrors=(received.backgroundErrors||0)+1;
            if(onSourceError)onSourceError(error);
            else throw error;
        },
        getSize:size,
        read:async(start,end)=>{
            assertActive();
            if(received.activeReads>=maxActiveReads){received.rejectedReads++;throw Error('TS concurrent read limit exceeded');}
            received.activeReads++;received.peakActiveReads=Math.max(received.peakActiveReads,received.activeReads);
            try{
            const length=await size();
            assertActive();
            if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start<0||end<start||end>length||end-start>4*1024*1024)throw Error('Invalid or oversized read');
            const out=new Uint8Array(end-start);
            for(let offset=start;offset<end;){
                const aligned=Math.floor(offset/blockLimit)*blockLimit, bytes=await block(aligned);
                assertActive();
                const begin=offset-aligned,count=Math.min(bytes.length-begin,end-offset);
                if(count<=0)throw Error('Empty block');
                out.set(bytes.subarray(begin,begin+count),offset-start);offset+=count;
            }
            return out;
            }finally{received.activeReads--;}
        },dispose:()=>{controller.abort();blocks.clear();pending.clear();seen.clear();cachedBytes=0;sizeRequest=null}
    });
    // Nonblocking cache-only reader for subtitle analysis. Never requests bytes,
    // changes eviction order, or waits for in-flight network operations.
    function readCached(start,end){
        if(!Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start<0||end<=start||end-start>1048576)throw Error('Invalid cached read');
        if(controller.signal.aborted||terminalError||total===null||end>total)return null;
        const slices=[];
        for(let offset=start;offset<end;){
            const aligned=Math.floor(offset/blockLimit)*blockLimit,bytes=blocks.get(aligned);
            if(!bytes)return null;
            const begin=offset-aligned,count=Math.min(bytes.length-begin,end-offset);
            if(count<=0)return null;
            slices.push(bytes.subarray(begin,begin+count));offset+=count;
        }
        const out=new Uint8Array(end-start);let offset=0;
        for(const slice of slices){out.set(slice,offset);offset+=slice.length}
        return out;
    }
    // Snapshot only: no network requests, no LRU changes, no retained byte copies.
    function cachedRanges(){
        if(controller.signal.aborted||terminalError)return [];
        const ranges=[];
        for(const [start,bytes] of [...blocks.entries()].sort((a,b)=>a[0]-b[0])){
            const end=start+bytes.length,previous=ranges[ranges.length-1];
            if(previous&&previous.end===start)previous.end=end;
            else ranges.push({start,end});
        }
        return ranges;
    }
    return {source,received,readCached,cachedRanges,readPrefix:async()=>{await size();const bytes=await block(0);assertActive();return bytes.slice()}};
}
