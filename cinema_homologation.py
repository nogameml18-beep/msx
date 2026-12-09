"""Fail-closed identity checks for a future Railway homologation rollout.

Not connected to the HTTP router yet. The local candidate remains loopback-only.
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
