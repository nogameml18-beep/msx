# Home de filmes e séries no MSX (HTML)

Entrada: `/tv?from=msx`. A Home consulta a curadoria somente para filmes e séries da lista selecionada. O HTML do navegador comum, o JSON nativo, o fluxo de ativação e as rotas de reprodução não foram modificados para usar a curadoria.

- A interface libera o destaque assim que há capas verificadas e carrega as listas em paralelo. Capas das vitrines precisam carregar com pelo menos 96×96 px; a ausência de um backdrop horizontal não impede a exibição do título e do fundo preto/roxo.
- A ordem do destaque e das vitrines combina notas, lançamentos e uma lista editorial local. Sem títulos distintos suficientes com capas válidas, os Top 10 exibem só as entradas disponíveis; não preenchem com versões duplicadas ou títulos fora da lista. O terceiro tema pode reutilizar a mesma entrada se a lista não tiver candidatos extras.
- Se houver uma credencial TMDB autorizada no ambiente, a opção `TMDB_READ_ACCESS_TOKEN` (também `TMDB_ACCESS_TOKEN`) ou `TMDB_API_KEY` habilita tendências semanais e populares de filmes/séries. O servidor cruza os nomes em português ou no idioma original, respeita anos quando disponíveis e conserva o cache em memória. A primeira resposta usa a curadoria local se o cache ainda estiver frio. Não são enviados nomes, listas, contas nem dados de reprodução do usuário à TMDB. Antes de habilitar em ambiente comercial, verifique os termos e a licença aplicáveis.
- A varredura de candidatos tem limites para não bloquear TVs ou provedores; em catálogos excepcionalmente grandes, o resultado pode não representar todos os títulos. As vitrines pessoais preservam o progresso e a seleção; os canais permanecem em Ao Vivo.

## Homologação na Smart TV

- Na Home, segure as setas direita e esquerda por uma faixa e depois desça até Em alta. Volte à primeira faixa: o topo deve reaparecer inteiro e o foco no Top 10 deve contornar apenas a capa.
- Abra a Home com um título sem backdrop horizontal na lista. O destaque inicial usa outra arte panorâmica verificada, ou uma abertura neutra se nenhuma estiver disponível. Alterne o foco rapidamente: título e ações acompanham o foco; arte e metadados ainda não carregados podem chegar depois.
- Em Info, navegue pelo modal, favorite, salve para depois e feche com Voltar. Reabra para verificar persistência e retorno de foco. Teste Assistir e a retomada de um filme, e selecione um episódio de outra temporada no Xtream.
- Confirme Sessão Surpresa e Assistir mais tarde (inclusive sem itens), verifique Busca, Atualizar, Configurações e Perfil, entre nas abas e volte à Home. Repita o teste curto em Tizen, webOS e Android TV: a regressão Chromium não substitui medição em equipamento real.
