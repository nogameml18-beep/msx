/** Read ISO-639 audio descriptors from a bounded MPEG-TS prefix.
 * No network, decoder or dependency internals. Invalid/ambiguous PSI fails closed.
 */
function crcValid(bytes){
    let crc=0xffffffff;
    for(const byte of bytes){crc=(crc^(byte<<24))>>>0;for(let i=0;i<8;i++)crc=((crc<<1)^((crc&0x80000000)?0x04c11db7:0))>>>0}
    return crc===0;
}
export function parseTsMetadata(bytes){
    const result=new Map(),subtitles=[];
    const empty=()=>({languages:new Map(),subtitles:[]});
    if(!(bytes instanceof Uint8Array)||bytes.length>256*1024)return empty();
    const layout=[[188,0],[192,4],[204,0]].find(([stride,offset])=>[0,1,2,3].every(i=>bytes[offset+i*stride]===0x47));
    if(!layout)return empty();
    const [stride,offset]=layout,states=new Map();
    let program=null,pmtPid=null,completed=false,invalid=false;
    function section(pid,s){
        if(!crcValid(s)||!(s[5]&1)||s[6]!==0||s[7]!==0)return;
        const end=s.length-4;
        if(pid===0&&s[0]===0&&end>=8&&(end-8)%4===0){
            const entries=[];
            for(let i=8;i<end;i+=4){const id=(s[i]<<8)|s[i+1];if(id)entries.push([id,((s[i+2]&31)<<8)|s[i+3]])}
            if(entries.length!==1){invalid=true;return}
            [program,pmtPid]=entries[0];return;
        }
        if(pid!==pmtPid||s[0]!==2||end<12||((s[3]<<8)|s[4])!==program)return;
        const map=new Map();let i=12+(((s[10]&15)<<8)|s[11]);
        if(i>end){invalid=true;return}
        while(i<end){
            if(i+5>end){invalid=true;return}
            const streamPid=((s[i+1]&31)<<8)|s[i+2],limit=i+5+(((s[i+3]&15)<<8)|s[i+4]);
            if(limit>end||map.has(streamPid)){invalid=true;return}
            const streamType=s[i];let langs=new Set();
            for(let j=i+5;j<limit;){
                if(j+2>limit||j+2+s[j+1]>limit){invalid=true;return}
                const tag=s[j],len=s[j+1];
                if(tag===0x0a&&len>0&&len%4===0){
                    for(let k=j+2;k<j+2+len;k+=4){
                        const lang=String.fromCharCode(s[k],s[k+1],s[k+2]);
                        if(/^[a-z]{3}$/.test(lang)&&lang!=='und')langs.add(lang)
                    }
                }
                // DVB subtitles and subtitle teletext pages are signalled by PMT
                // descriptors. Inventory only: no subtitle decoder is implied.
                if(streamType===6&&tag===0x59&&len>0&&len%8===0){
                    for(let k=j+2;k<j+2+len;k+=8){
                        const language=String.fromCharCode(s[k],s[k+1],s[k+2]);
                        if(/^[a-z]{3}$/.test(language))subtitles.push({pid:streamPid,language,kind:'dvb',type:s[k+3],compositionPage:(s[k+4]<<8)|s[k+5],ancillaryPage:(s[k+6]<<8)|s[k+7]});
                    }
                }else if(streamType===6&&tag===0x56&&len>0&&len%5===0){
                    for(let k=j+2;k<j+2+len;k+=5){
                        const language=String.fromCharCode(s[k],s[k+1],s[k+2]),type=s[k+3]>>3,magazine=(s[k+3]&7)||8,page=s[k+4];
                        if(/^[a-z]{3}$/.test(language)&&(type===2||type===5)&&(page>>4)<=9&&(page&15)<=9)
                            subtitles.push({pid:streamPid,language,kind:'teletext',type,magazine,page});
                    }
                }
                j+=2+len;
            }
            map.set(streamPid,langs.size===1?[...langs][0]:'und');i=limit;
        }
        for(const [pid,lang] of map)if(lang!=='und')result.set(pid,lang);
        completed=true;
    }
    function consume(pid,state,data,allowNew){
        for(const byte of data){
            if(!state.buf.length&&(!allowNew||byte===0xff))return;
            state.buf.push(byte);
            if(state.buf.length===3){
                const length=((state.buf[1]&15)<<8)|state.buf[2];
                if(length<9||length>1021){state.buf=[];return}
                state.length=length+3;
            }
            if(state.length&&state.buf.length===state.length){
                section(pid,Uint8Array.from(state.buf));state.buf=[];state.length=0;
                if(completed||invalid||!allowNew)return;
            }
        }
    }
    for(let p=offset;p+188<=bytes.length&&!completed&&!invalid;p+=stride){
        if(bytes[p]!==0x47)break;
        const pid=((bytes[p+1]&31)<<8)|bytes[p+2];
        if(pid!==0&&pid!==pmtPid)continue;
        const flags=bytes[p+3],afc=(flags>>4)&3,cc=flags&15;
        if(bytes[p+1]&0x80||flags&0xc0||!(afc&1)){states.delete(pid);continue}
        let start=p+4;if(afc&2)start+=1+bytes[start];
        if(start>=p+188)continue;
        let state=states.get(pid);
        if(!state||((state.cc+1)&15)!==cc)state={buf:[],length:0,cc};
        state.cc=cc;states.set(pid,state);
        if(bytes[p+1]&0x40){
            const pointer=bytes[start++];if(start+pointer>p+188){states.delete(pid);continue}
            if(state.buf.length)consume(pid,state,bytes.subarray(start,start+pointer),false);
            state.buf=[];state.length=0;consume(pid,state,bytes.subarray(start+pointer,p+188),true)
        }else if(state.buf.length)consume(pid,state,bytes.subarray(start,p+188),false);
    }
    return completed&&!invalid?{languages:result,subtitles:[...new Map(subtitles.map(track=>[JSON.stringify(track),track])).values()]}:empty();
}
export function parseTsLanguages(bytes){return parseTsMetadata(bytes).languages;}
