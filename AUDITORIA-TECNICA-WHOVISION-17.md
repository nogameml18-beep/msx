# WhoVision Cinema — ciclo 17: autorização de dispositivos e escrita SQLite

## Base
Ciclo 16 a25e0119a5053d27e4157fddc4988873d482fa20: seis grupos concluídos com sucesso (48079383500, 48079383376). Base documental 79e20a5aa04e413ecd56ad58e9cf3eaaa453f988.

## Inspeção e implementação
- server.py (aead36a): centraliza consulta da identidade do dispositivo e autorização do catálogo V3, inclusive a revalidação após chamadas ao provedor. Verifica explicitamente client_meta.archived, independentemente do bit blocked, e mantém verificação da expiração e bloqueio financeiro. Status reporta blocked para arquivados e não entrega catálogo. Impede coerção de tipos JSON em credencial; tokens devem ser strings não vazias de até 256 caracteres. Rota de conexão/status do provedor aplica o mesmo limite e já verificava arquivamento.
- touch_device evita UPDATE de seen repetido no mesmo segundo, preservando granularidade original; status não repete escrita de first_used_at quando preenchido e o UPSERT preserva o primeiro valor em concorrência. Nenhuma mudança de esquema.
- test_catalog_api.py (0765a4c): teste de integração com fixture descartável de metadados inconsistentes (arquivado mas não bloqueado), status, rotas de catálogo e seleção de lista, tokens inválidos. Teste com relógio controlado e triggers SQLite verifica escritas e preservação de first_used_at. Os demais testes existentes continuam habilitados.
- Inspecionados limites de conexão, orçamento de corpos HTTP, validação JSON, CSRF, sessão e rate registry; sem mudança nos limites comerciais ou na política de rate limit. requirements.txt contém cryptography>=44,<50 e qrcode==8.2; não foi executado scanner de CVEs nem verificada resolução de dependências em produção nesta rodada.

## Evidências
Revisão funcional 0765a4c6ff37476a85fd39ec267d24e58c395ffd, workflows 48080176270 e 48080176404: protocolo MSX e duas migrações aprovados; servidor, navegador e escalabilidade em execução na consulta final. Novos testes Python ainda pendentes de confirmação. Não houve benchmark comparativo, teste físico, alteração de infraestrutura, contratação ou deploy. A auditoria é incremental e não comprova ausência de vulnerabilidades.

## Continuidade
Confirmar seis grupos e corrigir regressões. Revisar a política de limites por identidade e operação para proteção do provedor sem prejudicar a navegação legítima. Avaliar auditoria de dependências, segurança de cabeçalhos e escopo administrativo. Consolidar candidato e backup privado verificado antes de homologar em nuvem. Produção preservada.
