# Cache de abertura instantânea (v20)

Pedido: acelerar importação/catálogo/capas; primeira sincronização
completa; próximas aberturas sem sincronizar toda a lista; atualização
em segundo plano de conteúdos novos. Paridade Android nativo + web/MSX.
Backend não foi alterado: o contrato usado é o existente
(`revision`/`playlist_rev` da sessão, `catalog/home`, `catalog/page`,
`catalog/vod-browse`, `xtream/*`, perfil na nuvem).

## Android nativo (prévia 2)

- **Persistente por revisão da lista**: Home (Top 10 Filmes + Top 10
  Séries), categorias + primeira página de Filmes/Séries/Ao vivo e
  registros de perfil (Continuar assistindo/favoritos, sem itens
  adultos) sobrevivem ao fechar o app. Revisão nova = cache miss =
  primeira sincronização; snapshots de revisões antigas são podados.
- **Abertura instantânea**: com cache, a Home pinta do disco logo após
  escolher o perfil (trocar de perfil não apaga mais a Home nem as
  capas). Dentro da janela de frescor de 15 min, **zero pedidos de
  catálogo**; passada ela, pinta do cache e revalida só Home +
  primeiras páginas em segundo plano, sem bloquear a UI. Conteúdo novo
  entra na pintura seguinte.
- **Primeira sincronização com etapa real**: 1/4 licença e lista,
  2/4 destaques Top 10, 3/4 categorias e primeiras páginas,
  4/4 capas. Barra determinada pelas etapas concluídas (sem % falso).
- **Capas**: escopo estável por revisão (token/perfil não apagam mais
  o disco), teto de 192 MB (96 MB em aparelho fraco), fila com
  prioridade (capa visível na frente do aquecimento), sem descarte
  silencioso, capa já em disco não gera job. Aquecedor em segundo
  plano percorre Filmes/Séries/Ao vivo página a página (pausa ao
  reproduzir, backoff em falha, retoma por revisão nas próximas
  aberturas até o fim real do catálogo).
- **Organização salva**: ordem escolhida por aba persiste entre
  aberturas. Sem scrollbar em nenhuma grade/rolagem.

## Web/MSX (mesmo bundle /tv)

- Categorias/primeira página: janela de frescor de 15 min sem nenhum
  pedido; depois, pintura do cache + revalidação em segundo plano.
- Primeira página M3U ao vivo instantânea também no MSX, com o filtro
  parental na chave (escopo separado do web, nunca mistura).
- Home web já tinha snapshot SWR e aquecedor de capas próprios
  (`home_snapshot`, `cinema_capas_todas`); mantidos.

## Limites honestos

- A revalidação em fundo atualiza o cache; a tela já pintada não é
  repintada no meio da navegação (evita pulo/sobreposição) — o novo
  aparece ao trocar de aba/reabrir.
- O aquecedor de capas é limitado pelo fim do catálogo, por falhas
  repetidas (3) e por 600 páginas por família por sessão; continua
  nas aberturas seguintes. Capas além do teto de disco saem por LRU.
- Cache de capas vive no diretório de cache do app: o sistema pode
  purgar sob pressão de armazenamento.
- Nada disso foi validado no aparelho físico ainda: PR pronto ≠
  merge/deploy ≠ validação do Kauan.
