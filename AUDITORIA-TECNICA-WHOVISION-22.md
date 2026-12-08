# WhoVision Cinema — ciclo 22: auditoria de dependências

## Base confirmada
Ciclo 21 (a7cce584616c65e19644fcbc3e915ddec409d9e9): 6/6 aprovados nos runs 48084130326 e 48084129650. Base documental 1909396dc345788d714dd980ca4197011bc25b3b.

## Inventário e implementação
- requirements.txt: cryptography>=44,<50 e qrcode==8.2. Docker usa Python 3.13-slim e Node 22 Alpine para gerar ativos. build_media_assets.sh empacota hls.js@1.7.4 e mpegts.js@1.8.2 com scripts desabilitados, sem CDN de terceiros em runtime.
- .github/workflows/dependency-security.yml (a2fec31d86c07de4ea3340c748d44a57318756ba): workflow independente em push da branch Cinema e disparo manual. Permissão contents:read, credenciais de checkout não persistidas. Python em venv separado, pip check e pip freeze das dependências resolvidas; pip-audit em outro venv, --strict --no-deps sobre a lista fixada. Media: extrai versões exatas diretamente das declarações npm pack do build, gera manifesto temporário, resolve lock sem scripts e roda npm audit com audit-level low.
- Falha de auditoria ou vulnerabilidade não é ignorada deliberadamente; nenhum upgrade automático. Consulta somente nomes e versões de dependências públicas aos registries. Nenhuma credencial ou dado real de clientes requerido.

## Evidências
Runs da revisão: 48096698739 (gate consolidado), 48096698864 (admin), 48096698954 (auditoria). Consulta da auditoria: [{"name":"python","status":"in_progress","conclusion":null,"id":147584654446},{"name":"media","status":"completed","conclusion":"success","id":147584655043}].
Referências técnicas: https://github.com/pypa/pip-audit e https://docs.npmjs.com/cli/commands/npm-audit/.

## Limites e continuidade
Ainda não comprova ausência de CVEs; resultados pendentes conforme consulta. Resolução CI não é SBOM da imagem implantada: versões transitivas flutuam; npm resolve árvore atual, não necessariamente a árvore interna exata do bundle distribuído. Sem scanner de imagem/SO, fixação por digest, lock de runtime, pentest ou branch protection configurada nesta rodada. Próxima prioridade: confirmar resultados, corrigir achados e tornar build e auditoria reproduzíveis; avaliar integridade dos tarballs e gates de homologação. Nenhum deploy, custo adicional contratado ou alteração de produção.
