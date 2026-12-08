"""Test-only DVB subtitle multiplex fixture, preserving original video/audio TS packets."""
def crc32_mpeg(data):
    crc = 0xffffffff
    for b in data:
        crc ^= b << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04c11db7 if crc & 0x80000000 else 0)) & 0xffffffff
    return crc

def make_dvb_fixture(data):
    assert len(data) % 188 == 0
    pmt_pid, video_pid, sub_pid = 4096, 256, 300
    packets = [bytearray(data[i:i+188]) for i in range(0, len(data), 188)]
    def pid(p): return ((p[1] & 31) << 8) | p[2]
    def payload(p):
        afc = (p[3] >> 4) & 3
        return (5+p[4] if afc & 2 else 4) if afc & 1 else 188
    def pts(p):
        i = payload(p)
        if not p[1] & 64 or i+14 > 188 or p[i:i+3] != b'\x00\x00\x01' or not p[i+7] & 128:
            return None
        h = p[i+9:i+14]
        return ((h[0]&14)*536870912+h[1]*4194304+(h[2]&254)*16384+h[3]*128+(h[4]>>1))
    def seg(t, page, body):
        return bytes([15,t])+page.to_bytes(2,'big')+len(body).to_bytes(2,'big')+bytes(body)
    def display(show):
        page = seg(16,1,[3,0x14,5,0,0,20,0,30] if show else [3,0x20])
        if show:
            region = seg(17,1,[5,0x18,0,4,0,2,4,3,0,8,0,42,0,1,0,0])
            field = bytes([16,0x60,0,240])
            obj = seg(19,1,bytes([0,42,0,0,len(field),0,0])+field)
        else:
            region=obj=b''
        return bytes([32,0])+page+region+obj+seg(128,1,[])+bytes([255])
    def subtitle_packet(t, cc, show):
        stamp = bytes([0x21|(((t>>30)&7)<<1),(t>>22)&255,(((t>>15)&127)<<1)|1,(t>>7)&255,((t&127)<<1)|1])
        body=display(show)
        pes=bytes([0,0,1,189])+(8+len(body)).to_bytes(2,'big')+bytes([128,128,5])+stamp+body
        n=183-len(pes)
        assert n>0
        return bytearray(bytes([71,64|(sub_pid>>8),sub_pid&255,48|cc,n,0])+bytes([255])*(n-1)+pes)
    # Classic DVB subtitle descriptor: Portuguese, normal subtitles, page 1.
    entry=bytes([6,0xe0|(sub_pid>>8),sub_pid&255,0xf0,10,0x59,8,112,111,114,0x10,0,1,0,1])
    first=None; current=None; inserted=[]; pmts=0
    cues=[(1,True),(3,False),(15,True),(17,False)]
    for i,p in enumerate(packets):
        assert p[0]==71
        stream=pid(p)
        if stream==pmt_pid and p[1]&64:
            start=payload(p);start+=1+p[start]
            length=((p[start+1]&15)<<8)|p[start+2]
            section=bytearray(p[start:start+3+length])
            assert section[0]==2 and len(section)==length+3 and crc32_mpeg(section)==0
            section=section[:-4]+entry
            length=len(section)+1
            section[1]=(section[1]&0xf0)|(length>>8);section[2]=length&255
            section+=crc32_mpeg(section).to_bytes(4,'big')
            assert start+len(section)<=188 and crc32_mpeg(section)==0
            p[start:]=section+bytes([255])*(188-start-len(section));pmts+=1
        elif stream==video_pid:
            t=pts(p)
            if t is not None:
                if first is None:first=t
                current=t
        elif stream==8191 and current is not None and len(inserted)<len(cues):
            seconds,show=cues[len(inserted)]
            target=first+seconds*90000
            if current>=target:
                packets[i]=subtitle_packet(target,len(inserted),show)
                inserted.append({'offset':i*188,'pts90k':target,'show':show})
    assert pmts and len(inserted)==len(cues)
    return b''.join(packets),{'firstPts':first,'cues':inserted}
