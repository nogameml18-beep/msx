# Diagnóstico e limites de importação

As mensagens **“A lista excedeu o limite do catálogo”** (painel) e **“A lista excedeu os limites de sincronização do catálogo”** (TV) representam `catalog_capacity`. Antes deste ajuste, vários limites convergiam nessa descrição, sem registrar qual foi ultrapassado. Pela mensagem isolada **não é possível determinar qual limite uma lista específica atingiu**. Um erro distinto, `storage`/`catalog_budget`, refere-se ao espaço reservado ao catálogo, e jamais deve ser mascarado como limite de itens.

## Caminho seguro para listas grandes

O catálogo Xtream direto normal continua preservando suas categorias e dados de API. A antiga preparação em memória era limitada a 250.000 itens únicos, 16 MiB por resposta, 64 MiB de payloads staged e 1.024 requisições; a serialização abrangia tanto os grupos quanto o catálogo agregado. Respostas volumosas sem filtro ainda tentam as categorias quando possível. Ao atingir um teto local mensurado que impede o snapshot, o importador usa **somente a URL M3U/get.php já autorizada daquela mesma conta/origem**, por meio do transporte existente com cooldown, sem trocar DNS/credenciais nem converter HTTP 429, autenticação ou dados inválidos em fallback de capacidade. Os itens são lidos linha a linha e indexados no SQLite em lotes de 5.000 (ou menos com metadados volumosos), com a mesma revisão atômica e proteção de volume. Não há corte silencioso; o fallback deve terminar integralmente e conter pelo menos as contagens já comprovadas pelo Xtream. Se a origem não fornecer M3U válida/completa, a revisão anterior continua ativa; não se inventa conteúdo.

Essa estratégia protege a RAM: não transforma o limite de **snapshot direto em memória** em um teto global de 250.000 itens. Uma lista de mais de um milhão pode usar seu índice M3U persistente. A apresentação subsequente segue o contrato M3U (e pode não ter todos os metadados específicos da API Xtream, como dados extras de EPG/descrições não presentes na M3U). Não é garantida a disponibilidade de conteúdo que um provedor exclui de sua própria representação M3U.

## Configuração

| Variável | Padrão | Limite de segurança |
|---|---:|---:|
| `WV_CATALOG_M3U_MAX_ITEMS` | 2.000.000 | 10.000.000 |
| `WV_CATALOG_M3U_MAX_BYTES` (decodificados) | 1.000.000.000 | 4.000.000.000 |
| `WV_CATALOG_M3U_MAX_WIRE_BYTES` | igual aos bytes decodificados | 4.000.000.000 |
| `WV_CATALOG_M3U_MAX_LINE_BYTES` | 65.536 | 262.144 |
| `WV_CATALOG_M3U_MAX_SECONDS` | 600 | 3.600 |
| `WV_CATALOG_XTREAM_MAX_ITEMS` (snapshot direto; acima, fallback streaming) | 250.000 | 250.000 |
| `WV_CATALOG_XTREAM_MAX_RESPONSE_BYTES` (ingestão) | 16.777.216 | 33.554.432 |
| `WV_CATALOG_XTREAM_MAX_STAGED_BYTES` | 67.108.864 | 134.217.728 |
| `WV_CATALOG_XTREAM_MAX_REQUESTS` | 1.024 | 5.000 |
| `WV_CATALOG_XTREAM_MAX_CATEGORIES` | 5.000 | 10.000 |
| `WV_CATALOG_XTREAM_MAX_SECONDS` | 180 | 1.800 |
| `WV_CATALOG_LEGACY_MAX_BYTES` | 80.000.000 | 80.000.000 |
| `WV_CATALOG_LEGACY_MAX_ITEMS` | 200.000 | 200.000 |

Valores inválidos usam o padrão; valores numéricos são limitados ao intervalo positivo documentado. Os limites do importador legado síncrono (80 MB/200 mil) não são aumentados para proteger RAM e compatibilidade: listas grandes devem usar a importação V3 em segundo plano do painel. Limites de visualização direta/IPC, upload, rate limit e segurança não são alterados; o índice M3U aceita endereçar itens até o teto absoluto de 10 milhões. As opções Xtream delimitam seu fast-path; não são teto de conteúdo M3U. A mudança para `WV_CATALOG_M3U_MAX_ITEMS` não impede acesso a entradas já publicadas ao reduzir o limite. A contagem de itens M3U considera entradas recebidas, incluindo marcadores rejeitados, para evitar abuso.

`WV_CATALOG_DISK_MB` continua sendo o limite real de armazenamento, somado à reserva física mínima. Se estiver ausente, a Railway usa a política adaptativa já existente (até 2 GB quando o volume montado é reconhecido; 400 MB quando não for). Não desative nem amplie indiscriminadamente essa proteção: uma atualização preserva a versão anterior até a publicação, e precisa de espaço simultâneo para staging/WAL. Dimensione o volume com margem antes de alterar as variáveis. Não se confunde bytes de resposta, bytes SQLite e egress faturado.

## Logs

Exemplo sintético, sem URL, token, ID de dispositivo ou senha:

```
catalog_limit {"event":"catalog_limit","level":"warning","limit":"xtream_items","current":250001,"ceiling":250000,"comparison":"above"}
```

O identificador fornece a trava: `m3u_items`, `m3u_line_bytes`, `m3u_decoded_bytes`, `catalog_wire_bytes`, `catalog_decoded_bytes`, `xtream_response_bytes`, `xtream_response_items`, `xtream_categories`, `xtream_requests`, `xtream_staged_bytes`, `xtream_scoped_page_bytes`, `xtream_items`, `legacy_m3u_bytes`, `legacy_m3u_items`. Limites de cache/visualização, tempo de importação e guardas físicos mantêm diagnóstico separado. `comparison=below` indica reserva de espaço livre mínima, não um teto máximo. A marca `catalog_sync capacity_fallback ... strategy=m3u_stream` confirma que o servidor trocou sua representação de catálogo por capacidade, e não que houve erro HTTP. Os logs de armazenamento existentes permanecem para falhas de escrita/SQLite FULL.
