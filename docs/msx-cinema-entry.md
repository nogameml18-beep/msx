# Cinema no Media Station X

O documento de entrada `/msx/start.json` abre o Cinema em `/msx/cinema`. Esse HTML reutiliza o catálogo, as licenças e os motores de mídia do WhoVision, mas os controles extras de MSX não são enviados ao Android em `/tv`.

- A ficha de séries usa temporadas, retomada e favoritos do perfil. A busca de elenco consulta o TMDB quando cadastrado, cruzando o resultado com a lista ativa.
- Na busca, expressões como **comédia anos 90** e **ação 4k** são refinadas usando metadados do catálogo, sem modelos externos. Se o catálogo não informa ano ou resolução, a busca não adivinha.
- O player Ao Vivo mantém a mesma sessão durante a navegação na gaveta. Áudio e legendas aparecem apenas quando o motor detecta faixas elegíveis.
- O modo JSON nativo permanece uma escolha explícita: `/msx/start.json?mode=json`. No campo de parâmetro inicial que aceita a ação completa, use `content:request:interaction:home@https://tv.whovision.online/msx/plugin.html?mode=json`. No JSON, o EPG usa dados do provedor Xtream. VOD não redireciona automaticamente ao menu JSON em caso de erro.

O APK e o site Android não precisam ser atualizados para usar o novo Cinema do MSX.
