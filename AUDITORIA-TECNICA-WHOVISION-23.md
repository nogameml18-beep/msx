# WhoVision Cinema — ciclo 23: correção de dependência criptográfica

## Base confirmada
Ciclo 22 (a2fec31d86c07de4ea3340c748d44a57318756ba): seis gates existentes e auditoria npm aprovados; auditoria Python falhou. Runs 48096698739, 48096698864 e 48096698954. Job 147584654446 reportou duas ocorrências do mesmo ID PYSEC-2026-3552, em cryptography 49.0.0, fix 50.0.0. Não interpretar como dois CVEs distintos.

## Implementação
- requirements.txt (8d8acadbce96082b74e18443cee2005606dd8f4f): substitui faixa >=44,<50 (que impedia versão corrigida) por cryptography==51.0.1, release de 03/12/2026. qrcode==8.2 preservado. Escolhida versão de correção atual, não release de desenvolvimento.
- Referências: https://osv.dev/vulnerability/PYSEC-2026-3552 e https://cryptography.io/en/stable/changelog/ . O advisory indica correção em 50.0.0; o changelog 51.0.1 também corrige regressões de Fernet da 51.0.0. Inspecionados imports de secure_backup.py (Cipher/AES/GCM/PBKDF2HMAC) e source_vault.py (AESGCM). O projeto não usa PKCS7 nesses módulos. Não se conclui explorabilidade do WhoVision somente pelo alerta.
- Nenhum algoritmo, formato de backup, chave, banco ou configuração de produção alterados. Mantidos testes de backup, restauração e source vault; nova validação precisa comprovar compatibilidade.

## Evidências
Revisão funcional 8d8acadbce96082b74e18443cee2005606dd8f4f. Consulta dos workflows: [{"run":48099734792,"name":"Admin verification","jobs":[{"name":"browser","status":"in_progress","conclusion":null,"id":147595441736},{"name":"Media Station X native protocol","status":"completed","conclusion":"success","id":147595442343},{"name":"server","status":"in_progress","conclusion":null,"id":147595442376}]},{"run":48099734676,"name":"Dependency security audit","jobs":[{"name":"python","status":"in_progress","conclusion":null,"id":147595440284},{"name":"media","status":"in_progress","conclusion":null,"id":147595440672}]},{"run":48099734757,"name":"Consolidated release gate","jobs":[{"name":"scale","status":"in_progress","conclusion":null,"id":147595441015},{"name":"migration (homologation)","status":"in_progress","conclusion":null,"id":147595441434},{"name":"migration (production)","status":"completed","conclusion":"success","id":147595441553}]}]. Não suprimir advisory ou afrouxar auditoria.

## Limites e próxima prioridade
Correção ainda depende de auditoria e seis gates. Não houve deploy, custo adicional, benchmark ou teste físico. A fixação da versão direta melhora previsibilidade, mas ainda não fixa transitivas, hashes ou imagem base. Priorizar confirmação da auditoria e integridade de tarballs/lock de build; backup privado verificado continua condição de homologação. Produção preservada.
