/** Experimental single-PID subtitle PES reassembly for aligned 188-byte MPEG-TS packets. Raw PTS, not a media timeline; no rendering or network reads. */
export class TsSubtitlePes {
  constructor(pid) {
    if (!Number.isInteger(pid) || pid < 32 || pid >= 8191) throw Error('Invalid subtitle PID');
    this.pid = pid;
    this.reset();
  }
  reset() { this.last = null; this.lastPacket = null; this.clear(); }
  clear() { this.buffer = null; this.used = 0; this.expected = 0; }
  push(packet) {
    if (!(packet instanceof Uint8Array) || packet.length !== 188 || packet[0] !== 0x47) { this.reset(); return null; }
    if (((packet[1]&31)*256+packet[2]) !== this.pid) return null;
    const afc=(packet[3]>>4)&3, cc=packet[3]&15, start=!!(packet[1]&64);
    if ((packet[1]&128)||(packet[3]&192)||!afc) { this.reset(); return null; }
    let offset=4;
    if (afc&2) {
      const n=packet[4]; offset=5+n;
      if (offset>188 || ((afc&1)&&offset===188)) { this.reset(); return null; }
      if(n && (packet[5]&128)) this.reset();
    }
    if (!(afc&1)) return null;
    if (this.last!==null) {
      if (cc===this.last && this.lastPacket && packet.every((v,i)=>v===this.lastPacket[i])) return null;
      if (cc!==((this.last+1)&15)) this.clear();
    }
    this.last=cc; this.lastPacket=packet.slice();
    if(start) { this.clear(); this.buffer=new Uint8Array(65541); }
    if(!this.buffer) return null;
    const payload=packet.subarray(offset);
    const count=Math.min(payload.length, this.buffer.length-this.used);
    this.buffer.set(payload.subarray(0,count),this.used); this.used+=count;
    const b=this.buffer;
    if(!this.expected&&this.used>=6) {
      const len=b[4]*256+b[5];
      if(b[0]!==0||b[1]!==0||b[2]!==1||b[3]!==0xbd||len<8) {this.clear();return null;}
      this.expected=6+len;
    }
    if(!this.expected||this.used<this.expected) return null;
    const end=this.expected, headerEnd=9+b[8], flags=b[7]>>6;
    let result=null;
    if((b[6]&192)===128 && (flags===2||flags===3) && b[8]>=(flags===3?10:5) && headerEnd<end &&
      (b[9]>>4)===flags && (b[9]&1) && (b[11]&1) && (b[13]&1)) {
      const pts90k=(b[9]&14)*536870912+b[10]*4194304+(b[11]&254)*16384+b[12]*128+(b[13]>>1);
      result={pid:this.pid,pts90k,payload:b.slice(headerEnd,end)};
    }
    this.clear();return result;
  }
}
