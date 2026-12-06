# WhoVision V3 — catálogo em escala (experimental)

Meta: pelo menos 1,1 milhão de itens por catálogo; teto experimental de 2 milhões de registros e 1 GB de texto M3U. Não é uma capacidade certificada de produção.

O módulo catalog_store.py lê metadados em streaming, grava em lotes de 2.000 e mantém versões ativas separadas por proprietário. A troca de catálogo é transacional; falhas não substituem a versão anterior. A página retorna até 100 metadados, sem URLs de reprodução; o endereço é resolvido individualmente. Busca por prefixo de título normalizado. Não baixa vídeos.

## Testes
python -m unittest -v test_catalog_store
WV_SCALE_TEST=1 python -m unittest -v test_catalog_store

Teste sintético com 1,1 milhão de entradas; não usa servidor de mídia nem credenciais reais.

## Antes de implantar
- Integrar download HTTP seguro existente ao leitor binário, respeitando limites de tempo, validação de DNS e IP, cancelamento e proteção de credenciais.
- Executar importações fora do ciclo HTTP com fila persistente e recuperação após reinício.
- Migrar dados antigos sem perda; atualizar clientes web/MSX para paginação, autenticação por dispositivo e autorização de cada operação.
- Implementar coleta de versões obsoletas e limites de disco, concorrência e quotas por cliente.
- Medir memória, disco, latência, concorrência e desempenho real no Railway e em TVs. Avaliar PostgreSQL para múltiplos workers e catálogos compartilhados.
- Implementar agrupamento de episódios, busca mais abrangente, EPG e integração Xtream autorizada.
- Manter cadastro de listas exclusivamente no painel.

O ramo principal permanece intacto; este módulo não está em uso pelo servidor atual.
