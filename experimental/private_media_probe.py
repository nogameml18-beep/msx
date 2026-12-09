"""Private, local diagnostic for an authorized VOD media URL.

Never run with a customer URL in CI, command-line arguments or shared logs.
No proxy, download, playback, persistence, URL output, or automatic redirects.
A single bounded range request tests secure transport and byte-seek prerequisites.
This is a diagnostic, not a substitute for the browser's real decoding tests.
"""
import argparse
import getpass
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request

ORIGIN='https://whovision-teste-homologacao.up.railway.app'
LIMIT=4096

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def secure_url(raw, allow_http=False):
    p=urllib.parse.urlsplit(raw)
    if p.scheme not in ('http','https') or not p.hostname or p.username or p.password or p.fragment:
        raise ValueError('invalid media URL')
    if allow_http:return raw
    if p.scheme=='https':return raw
    # A provider's port 80 does not imply its HTTPS service uses port 80.
    authority=p.hostname
    if ':' in authority:authority='['+authority+']'
    if p.port not in (None,80):authority+=':'+str(p.port)
    return urllib.parse.urlunsplit(('https',authority,p.path,p.query,''))

def detect(data):
    if data.lstrip().startswith(b'#EXTM3U'):return 'HLS_OR_M3U'
    if len(data)>=12 and data[4:8]==b'ftyp':return 'MP4'
    for stride in (188,192,204):
        for start in range(min(stride,len(data))):
            if start+stride*3<len(data) and all(data[start+n*stride]==0x47 for n in range(4)):
                return 'MPEG_TS'
    return 'UNKNOWN'

def inspect(status,headers,data,scheme):
    match=re.fullmatch(r'bytes 0-(\d+)/(\d+)',headers.get('Content-Range',''))
    length=headers.get('Content-Length','')
    exact=bool(status==206 and match and length.isdigit() and int(length)==len(data)==int(match[1])+1 and int(match[2])>=len(data) and len(data)<=LIMIT)
    allow=headers.get('Access-Control-Allow-Origin','')
    exposed={v.strip().lower() for v in headers.get('Access-Control-Expose-Headers','').split(',')}
    return {'status':status,'https':scheme=='https','format':detect(data),
            'exactRange':exact,'corsOrigin':allow in ('*',ORIGIN),
            'corsRangeHeaders':'*' in exposed or 'content-range' in exposed,
            'browserTsPrerequisites':bool(scheme=='https' and exact and allow in ('*',ORIGIN) and ('*' in exposed or 'content-range' in exposed) and detect(data)=='MPEG_TS')}

def probe(raw,allow_http=False):
    url=secure_url(raw,allow_http)
    scheme=urllib.parse.urlsplit(url).scheme
    req=urllib.request.Request(url,headers={'Range':f'bytes=0-{LIMIT-1}','Origin':ORIGIN,'Accept-Encoding':'identity','Cache-Control':'no-store'})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(req,timeout=10) as response:
            # Do not consume an unlimited response from a server ignoring Range.
            if response.status!=206:
                return inspect(response.status,response.headers,b'',scheme)
            data=response.read(LIMIT+1)
            return inspect(response.status,response.headers,data,scheme)
    except urllib.error.HTTPError as e:
        code=e.code;e.close()
        return {'status':code,'https':scheme=='https','browserTsPrerequisites':False}
    except (OSError,urllib.error.URLError,ValueError):
        return {'error':'connection_or_certificate_failed','https':scheme=='https','browserTsPrerequisites':False}

def selftest():
    assert secure_url('http://example.invalid:80/movie/test.ts?key=fixture')=='https://example.invalid/movie/test.ts?key=fixture'
    assert secure_url('http://example.invalid:80/x',True)=='http://example.invalid:80/x'
    data=bytes([0x47])+bytes(187)
    data*=4
    h={'Content-Range':f'bytes 0-{len(data)-1}/100000','Content-Length':str(len(data)),'Access-Control-Allow-Origin':ORIGIN,'Access-Control-Expose-Headers':'Content-Range'}
    assert inspect(206,h,data,'https')['browserTsPrerequisites']
    assert not inspect(206,h,data,'http')['browserTsPrerequisites']
    assert not inspect(200,h,data,'https')['browserTsPrerequisites']
    assert not inspect(206,{**h,'Access-Control-Expose-Headers':''},data,'https')['browserTsPrerequisites']
    assert not inspect(206,{**h,'Content-Range':'bytes 0-8/100000'},data,'https')['browserTsPrerequisites']
    assert detect(b'#EXTM3U\n#EXT-X-VERSION:3')=='HLS_OR_M3U'
    assert detect(b'\x00\x00\x00\x18ftypisom')=='MP4'
    print('WV_PRIVATE_MEDIA_PROBE_SELFTEST PASS')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Private authorized VOD range diagnostic; no credentials in arguments.')
    parser.add_argument('--self-test',action='store_true')
    parser.add_argument('--allow-http',action='store_true',help='Explicitly permit unencrypted transport; HTTPS is the default.')
    args=parser.parse_args()
    if args.self_test:selftest()
    else:
        raw=getpass.getpass('Authorized media URL (hidden): ')
        try:result=probe(raw,args.allow_http)
        except ValueError:result={'error':'invalid_url','browserTsPrerequisites':False}
        print(json.dumps(result,ensure_ascii=False))
