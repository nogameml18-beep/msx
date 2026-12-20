# Detalhes cinematográficos do filme

Ao abrir a ficha de um filme, o WhoVision usa primeiro os dados disponíveis
na lista. Assistir, Continuar e Favoritar não aguardam a consulta de
metadados. Os atalhos explicitamente rotulados como Assistir ou Continuar
nas prateleiras mantêm a reprodução direta. A ficha é compartilhada
pelo MSX HTML e pela rota Android /tv; não exige um novo APK.

## Controles

- **Assistir / Continuar** usa o player e a posição do perfil atual, com o
  mesmo relay, regras de 4K e player nativo já existentes. A ficha nova não
  altera a disponibilidade da ponte nativa do host.
- **Favoritar** atualiza o aparelho na hora. A sincronização é isolada
  por dispositivo, perfil e revisão da lista; alterações off-line mantêm
  a intenção local até uma consulta posterior.
- **Elenco** abre uma busca por pessoa na lista ativa. Quando o TMDB não
  está configurado, os nomes da lista ainda aparecem, mas só há resultados
  por pessoa quando existe correspondência verificada. A busca cruza título
  e ano de um conjunto limitado de candidatos; não inventa títulos nem
  consulta todos os detalhes do provedor.
- **Mais em [Categoria]** e **Lançados em [Ano]** abrem outra ficha.
  Voltar retorna à ficha anterior e ao controle que a abriu; ao chegar à
  origem, retorna ao cartão do catálogo, da busca ou da Home.
- **Na sua lista** seleciona a categoria real no catálogo de Filmes.
  **Assistir mais tarde** continua disponível para os itens compatíveis.

A ficha exibe apenas dados encontrados. Backdrop, cartazes e retratos
inválidos usam fundos ou iniciais sem ícone quebrado. O enriquecimento
opcional combina os dados existentes com as APIs [de filme](https://developer.themoviedb.org/docs/search-and-query-for-details)
e [de créditos](https://developer.themoviedb.org/docs/append-to-response) do
TMDB. Ele não é um pré-requisito para abrir a ficha nem para reproduzir.

## Homologação

1. Abra um filme pela Home, Catálogo, Busca e Favoritos. Confira os botões
   antes de a resposta de metadados chegar.
2. Entre em um relacionado, volte e confira o foco. Faça o mesmo com a
   busca de elenco. Selecione **Na sua lista** e confirme a categoria.
3. Alterne o perfil e confira favoritos e posição de retomada. Depois
   teste uma ficha incompleta e uma resposta de metadados indisponível.
4. Em TV, confira D-pad e Voltar; no celular, confira toque, rolagem e
   barra inferior. Use as validações Chromium como complemento, não como
   substituto do teste físico em Fire TV, Tizen, webOS ou outra TV.
