# WhoVision Cinema — ciclo 24: integridade dos pacotes de mídia

## Base confirmada
Ciclo 23 (8d8acadbce96082b74e18443cee2005606dd8f4f): 8/8 grupos aprovados nos runs 48099734792, 48099734676 e 48099734757. Auditoria Python corrigida, incluindo gates de backup/criptografia.

## Implementação
- build_media_assets.sh (af8a301): usa registry público npm explicitamente; consulta dist.integrity de cada versão exata, valida formato SRI SHA-512, calcula digest do tarball baixado com Node crypto e compara antes de extrair qualquer arquivo. Registra somente nome e hash públicos. Mantém versões HLS.js 1.7.4 e MPEGTS.js 1.8.2 e scripts npm desabilitados.
- test_media_integrity.py (7786552): teste offline com tarballs descartáveis e registry simulado; verifica sucesso, metadado inválido e adulteração do segundo pacote antes de qualquer sobrescrita de ativos.
- .github/workflows/dependency-security.yml (5788574): executa fixture offline e build real, além de auditoria npm existente; Docker e browser CI usam o mesmo script de build.
- A consulta direta aos registries por web/container não retornou hashes; coleta ocorre em CI. Não foram inventados hashes.

## Evidências
Revisão funcional 5788574d354a62cd0baa7d42f9283b82be5a5a85. Consulta dos workflows: [{"run":48100568717,"name":"Consolidated release gate","jobs":[{"name":"scale","status":"in_progress","conclusion":null,"id":147598456459},{"name":"migration (homologation)","status":"completed","conclusion":"success","id":147598456973},{"name":"migration (production)","status":"completed","conclusion":"success","id":147598457089}]},{"run":48100568705,"name":"Dependency security audit","jobs":[{"name":"python","status":"in_progress","conclusion":null,"id":147598455948},{"name":"media","status":"in_progress","conclusion":null,"id":147598456586}]},{"run":48100568787,"name":"Admin verification","jobs":[{"name":"browser","status":"in_progress","conclusion":null,"id":147598456971},{"name":"server","status":"in_progress","conclusion":null,"id":147598457586},{"name":"Media Station X native protocol","status":"completed","conclusion":"success","id":147598457698}]}].

## Limites e continuidade
A comparação usa metadados do mesmo registry, não constitui pin independente contra comprometimento do registry. Próxima etapa: consultar logs de CI, revisar hashes observados, fixá-los no repositório e testar divergência; posteriormente lock Python e imagem por digest. A extração não é transacional contra falha de disco; a validação dos dois hashes ocorre antes de qualquer extração. Sem alteração de produção, deploy, custo adicional ou teste físico. Backup privado verificado segue condição de homologação.
