"""Local, private Xtream diagnostic; run only for authorized content.

Paste a list URL at the hidden prompt, never into a shell command or CI.
Reports only aggregate counts/statuses. No redirects, proxies, recording,
catalog persistence, cover URL logging or playback claims. HTTPS by default.
HTTP is allowed only with explicit --allow-http (credentials unencrypted).
"""
import argparse
import getpass
import json
import re
import ssl
import urllib.error
import urllib.parse as u
import urllib.request as req
from private_media_probe import NoRedirect, secure_url, detect, ORIGIN

MAX_JSON=4*1024*1024
MAX_SAMPLE=4096

def parse(raw,allow_http=False):
    p=u.urlsplit(secure_url(raw,allow_http))
    if p.path!='/get.php':raise ValueError('not_xtream')
    q=u.parse_qs(p.query,keep_blank_values=True)
    if set(q)-{'username','password','output','type'} or any(len(v)!=1 for v in q.values()):
        raise ValueError('invalid_parameters')
    if not q.get('username',[''])[0] or not q.get('password',[''])[0]:
        raise ValueError('missing_credentials')
    output=q.get('output',['mpegts'])[0]
    if output not in ('hls','m3u8','mpegts'):raise ValueError('invalid_output')
    return p.scheme+'://'+p.netloc,dict(username=q['username'][0],password=q['password'][0]),'ts' if output=='mpegts' else 'm3u8'

def fetch(opener,url,limit,media=False):
    headers={'Origin':ORIGIN,'Accept-Encoding':'identity','Cache-Control':'no-store'}
    if media:headers['Range']='bytes=0-4095'
    try:
        with opener.open(req.Request(url,headers=headers),timeout=8) as r:
            data=r.read(limit+1)
            if len(data)>limit and not media:return None,{'status':r.status,'error':'response_limit'}
            info={'status':r.status}
            if media:
                info.update(format=detect(data[:limit]),cors=r.headers.get('Access-Control-Allow-Origin','') in ('*',ORIGIN),
                    range=r.status==206 and bool(re.fullmatch(r'bytes 0-\d+/\d+',r.headers.get('Content-Range',''))))
            return data[:limit],info
    except urllib.error.HTTPError as e:
        status=e.code;e.close();return None,{'status':status}
    except (OSError,ValueError):return None,{'error':'connection_failed'}

def audit(raw,allow_http=False,opener=None):
    base,auth,live_ext=parse(raw,allow_http)
    opener=opener or req.build_opener(req.ProxyHandler({}),NoRedirect(),req.HTTPSHandler(context=ssl.create_default_context()))
    result={'https':base.startswith('https:'),'liveFormat':live_ext,'checks':{}}
    def api(action=None,**params):
        query=dict(auth,**params)
        if action:query['action']=action
        body,info=fetch(opener,base+'/player_api.php?'+u.urlencode(query),MAX_JSON)
        try:return json.loads(body) if body is not None else None,info
        except (ValueError,TypeError):return None,{'error':'invalid_json'}
    def identifier(value):
        return str(value) if re.fullmatch(r'[0-9]{1,18}',str(value)) else None
    def sample(kind,ident,ext):
        if not ident or not isinstance(ext,str) or not re.fullmatch(r'[A-Za-z0-9]{1,8}',ext):
            return {'error':'invalid_media_identity'}
        path='/'+kind+'/'+u.quote(auth['username'],safe='')+'/'+u.quote(auth['password'],safe='')+'/'+ident+'.'+ext
        _,info=fetch(opener,base+path,MAX_SAMPLE,media=True)
        return info
    data,info=api()
    user=data.get('user_info') if isinstance(data,dict) else None
    active=isinstance(user,dict) and str(user.get('auth'))=='1' and str(user.get('status','')).lower()=='active'
    result['checks']['auth']={**info,'active':active}
    if not active:return result
    for kind,action,id_key in (('live','get_live_streams','stream_id'),('movie','get_vod_streams','stream_id'),('series','get_series','series_id')):
        cats,info=api('get_'+('vod' if kind=='movie' else kind)+'_categories')
        entry={'categories':len(cats) if isinstance(cats,list) else None,'categoryResponse':info}
        result['checks'][kind]=entry
        cat=next((identifier(c.get('category_id')) for c in cats if isinstance(c,dict) and identifier(c.get('category_id'))),None) if isinstance(cats,list) else None
        if not cat:continue
        rows,info=api(action,category_id=cat)
        entry['sampleCategoryResponse']=info
        if not isinstance(rows,list):continue
        entry['sampleCategoryItems']=len(rows)
        valid=[r for r in rows if isinstance(r,dict) and identifier(r.get(id_key))]
        entry['coverFieldsPresent']=sum(bool(r.get('stream_icon') or r.get('cover')) for r in valid)
        if not valid:continue
        item=valid[0];ident=identifier(item[id_key])
        if kind=='live':
            entry['media']=sample('live',ident,live_ext)
            epg,info=api('get_short_epg',stream_id=ident,limit=8)
            listings=epg.get('epg_listings') if isinstance(epg,dict) else None
            entry['epg']={**info,'entries':len(listings) if isinstance(listings,list) else None}
        elif kind=='movie':
            entry['media']=sample('movie',ident,item.get('container_extension') or 'mp4')
        else:
            details,info=api('get_series_info',series_id=ident)
            seasons=details.get('episodes') if isinstance(details,dict) else None
            entry['seriesInfo']=info
            if isinstance(seasons,dict):
                episodes=[e for rows in seasons.values() if isinstance(rows,list) for e in rows if isinstance(e,dict) and identifier(e.get('id'))]
                entry['seasons']=len(seasons);entry['episodes']=len(episodes)
                if episodes:entry['media']=sample('series',identifier(episodes[0]['id']),episodes[0].get('container_extension') or 'mp4')
    return result

def selftest():
    assert parse('http://example.invalid:80/get.php?username=fixture&password=secret&output=hls')==('https://example.invalid',{'username':'fixture','password':'secret'},'m3u8')
    assert parse('http://example.invalid/get.php?username=fixture&password=secret&output=mpegts',True)[2]=='ts'
    from io import BytesIO
    class Reply(BytesIO):
        status=200
        headers={}
    class Fake:
        def open(self,request,timeout):
            p=u.urlsplit(request.full_url);q=u.parse_qs(p.query);action=q.get('action',[''])[0]
            if p.path!='/player_api.php':
                return Reply(b'#EXTM3U\n#EXT-X-VERSION:3\n')
            if not action:data={'user_info':{'auth':1,'status':'Active'}}
            elif action.endswith('_categories'):data=[{'category_id':'1'}]
            elif action=='get_short_epg':data={'epg_listings':[{}]}
            elif action=='get_series_info':data={'episodes':{'1':[{'id':'9','container_extension':'mp4'}]}}
            else:data=[{'stream_id':1,'series_id':1,'stream_icon':'https://example.invalid/cover','container_extension':'mp4'}]
            return Reply(json.dumps(data).encode())
    r=audit('https://example.invalid/get.php?username=fixture&password=secret&output=hls',opener=Fake())
    assert r['checks']['auth']['active']
    assert r['checks']['live']['epg']['entries']==1
    assert r['checks']['series']['episodes']==1
    assert r['checks']['movie']['coverFieldsPresent']==1
    assert all(r['checks'][kind]['media']['status']==200 for kind in ('live','movie','series'))
    assert all(s not in json.dumps(r) for s in ('fixture','secret','example.invalid'))
    print('WV_PRIVATE_CATALOG_AUDIT_SELFTEST PASS')

if __name__=='__main__':
    p=argparse.ArgumentParser(description='Private, bounded Xtream connectivity and catalogue sample diagnostic')
    p.add_argument('--self-test',action='store_true')
    p.add_argument('--allow-http',action='store_true',help='Permit unencrypted provider requests explicitly')
    args=p.parse_args()
    if args.self_test:selftest()
    else:
        try:
            print(json.dumps(audit(getpass.getpass('Authorized list URL (hidden): '),args.allow_http),indent=2))
        except (ValueError,OSError,EOFError):
            print(json.dumps({'error':'invalid_list_or_connection'}))
