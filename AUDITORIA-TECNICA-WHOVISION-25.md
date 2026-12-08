# WhoVision Cinema — ciclo 25: pins de mídia e governança das integrações

## Base confirmada
Ciclo 24 (5788574d354a62cd0baa7d42f9283b82be5a5a85): 8/8 aprovados nos runs 48100568717, 48100568705 e 48100568787.

## Implementação
- build_media_assets.sh (e0edd52): fixa os hashes SHA-512 de hls.js@1.7.4 e mpegts.js@1.8.2. Valores calculados e confirmados nos logs dos jobs 147598456586 (security audit) e 147598456971 (browser), em execuções distintas contra o mesmo registry. Compara metadados do registry e tarball com o pin versionado; falha antes da extração em caso de divergência.
- test_media_integrity.py (26ef3f7): usa cópia descartável do script com pins de fixtures, testa pacote íntegro, adulteração, metadado inválido e metadado falsificado que coincide com o pacote adulterado. Não usa fixtures em produção.
- Sem alteração das versões de player, identidade visual, esquema do banco, regras de negócio ou infraestrutura.
- Revisão funcional 26ef3f74364e84bf6b9415000adb6db33f0e34e3. Runs 48102647031, 48102647215 e 48102647180. Consulta: [{"name":"migration (production)","status":"completed","conclusion":"success"},{"name":"scale","status":"in_progress","conclusion":null},{"name":"migration (homologation)","status":"completed","conclusion":"success"},{"name":"media","status":"completed","conclusion":"success"},{"name":"python","status":"completed","conclusion":"success"},{"name":"Media Station X native protocol","status":"completed","conclusion":"success"},{"name":"server","status":"in_progress","conclusion":null},{"name":"browser","status":"in_progress","conclusion":null}].

## Ambiente oficial autorizado pelo proprietário
GitHub: versionamento, código, testes e revisão; validado neste ciclo. Railway: infraestrutura e logs; histórico de inspeção anterior, revalidar antes de alterações. Cloudflare: DNS/TLS/cache e segurança; inspecionar antes de mudança e preservar endpoints MSX. Neon: PostgreSQL se houver necessidade arquitetural comprovada; não substituir SQLite existente automaticamente. Vercel: frontend quando houver benefício comprovado, não duplicar Railway sem justificativa. Figma e Product Design: fluxos de UX e protótipos, sem substituir implementação funcional. Context7: documentação técnica pública, sem enviar credenciais ou código privado. Superpowers: planejamento e investigação, verificar disponibilidade ao usar. PostHog: diagnóstico com minimização de dados, consentimento e configuração real previamente verificados. Redis: cache distribuído apenas quando métricas justificarem, evitar redundância. Google Drive: documentação e especificações, sem replicar segredos. Instalação declarada pelo usuário não equivale a serviço configurado; verificar acesso e configuração no momento de cada uso. Somente GitHub usado para alterações nesta etapa.

## Política de operação
Desenvolver na branch whovision-cinema-v1. Produção intocada sem autorização específica. Nenhuma contratação, serviço novo ou migração sem justificativa e permissões necessárias. Consultar documentação oficial (especialmente https://msx.benzac.de/wiki/ para mudanças MSX), revisar fonte antes de alteração, não declarar conclusão sem evidência, priorizar fontes de mídia autorizadas e segurança do cliente. Backup real privado e verificado antes de homologação.

## Limites e continuidade
Pins ancorados em registros CI confiáveis no momento da coleta, não verificação de assinatura do publicador. Não fixa Python transitivo, imagem base ou ferramentas de CI; não equivale a SBOM ou build plenamente reproduzível. Próxima etapa: confirmar oito gates, extrair versões transitivas aprovadas do CI e avaliar lock com hashes e digest da imagem base. Sem deploy, custo adicional, teste físico ou integração de serviços adicionais neste ciclo.
