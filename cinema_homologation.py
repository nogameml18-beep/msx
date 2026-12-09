"""Fail-closed identity checks for a future Railway homologation rollout.

The local candidate remains loopback-only. Public opt-in is a separate route.
Only the existing dedicated test service and its Railway-generated HTTPS hostname
are eligible; the custom domain is deliberately excluded from this first rollout.
"""
from collections.abc import Mapping

# Railway-provided deployment identities, verified against the existing test project.
_EXPECTED={
    'RAILWAY_PROJECT_ID':'30097b25-3176-475d-b148-0f7bebb4e3bc',
    'RAILWAY_ENVIRONMENT_ID':'12ad4c39-d385-47b3-92ab-277c369f6b49',
    'RAILWAY_SERVICE_ID':'47214e19-ab0b-40f1-86c1-db38ee95ac2e',
    'RAILWAY_ENVIRONMENT_NAME':'homologacao',
}
HOST='whovision-teste-homologacao.up.railway.app'
ORIGIN='https://'+HOST

def eligible(environ, origins, host_values):
    """Check explicit opt-in, platform identity and the exact allowed request host.

    Does not grant application authentication or bypass HTTPS/authorization.
    Caller must retain normal server origin validation and media authorization.
    """
    if environ.get('WV_CINEMA_TS_HOMOLOGATION')!='1':
        return False
    if any(environ.get(k)!=v for k,v in _EXPECTED.items()):
        return False
    if environ.get('RAILWAY_PUBLIC_DOMAIN')!=HOST:
        return False
    if not isinstance(origins,Mapping) or origins.get(HOST)!=ORIGIN:
        return False
    if not isinstance(host_values,(list,tuple)) or len(host_values)!=1:
        return False
    host=host_values[0]
    return isinstance(host,str) and host.lower() in (HOST,HOST+':443')

# Fixed distribution assets, not paths supplied by the caller or environment.
PUBLIC_FILES={
    'mediabunny.LICENSE':'text/plain; charset=utf-8',
    'NOTICE.txt':'text/plain; charset=utf-8',
    'mediabunny-1.66.5.tgz':'application/gzip',
}
def response(path, html, base):
    from pathlib import Path
    from cinema_candidate import response as candidate_response, MARKER, MODULES
    root=Path(base)/'vendor'/'cinema-ts'
    bundle=root/'mediabunny.mjs'
    prefix='/lab-ts/'
    name=path[len(prefix):] if path.startswith(prefix) else None
    if path!='/tv' and name not in PUBLIC_FILES and name not in MODULES and name!='mediabunny.mjs':
        return None
    unavailable=(503,{'error':'Pacote Cinema de homologação indisponível'},'application/json; charset=utf-8')
    try:
        if not all(p.is_file() and p.stat().st_size>0 for p in (bundle,*(root/n for n in PUBLIC_FILES))):
            return unavailable
        if name in PUBLIC_FILES:
            return (200,(root/name).read_bytes(),PUBLIC_FILES[name])
        result=candidate_response(path,html,base,verified_bundle=bundle)
        if path=='/tv' and result and result[0]==200:
            # Make the unmodified upstream source and license discoverable in
            # the actual app's technical report, without changing player layout.
            notice="""var wvOriginalTechnicalSettings=technicalSettings;
technicalSettings=function(){wvOriginalTechnicalSettings();var field=document.querySelector('.diagnosticReport');if(!field||!field.parentNode)return;var row=document.createElement('p');row.className='caption';row.appendChild(document.createTextNode('Mediabunny 1.66.5 · MPL-2.0 · '));[['Licença','mediabunny.LICENSE'],['Código-fonte original','mediabunny-1.66.5.tgz'],['Avisos','NOTICE.txt']].forEach(function(item,i){if(i)row.appendChild(document.createTextNode(' · '));var a=document.createElement('a');a.textContent=item[0];a.href='/lab-ts/'+item[1];a.target='_blank';a.rel='noopener noreferrer';row.appendChild(a)});field.parentNode.appendChild(row)};
$('playDiagnostics').onclick=technicalSettings;
"""
            return (200,result[1].replace(MARKER,notice+MARKER,1),result[2])
        return result
    except OSError:
        return unavailable
