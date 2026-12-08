# WhoVision Cinema — revisão visual nativa (ciclo 26)

## Objetivo e evidência
Capturas fornecidas pelo proprietário em TV/MSX: tela inicial com título e sinopse sobrepostos, botão Perfil cortado, símbolo de reprodução no fundo, capas recortadas, histórico/continuação com texto sobre imagem, categorias genéricas, ranking com um item. Não considerar aprovação de JSON, testes Web do /tv ou saúde do Railway como aprovação visual nativa.

## Teste novo
- test_msx_plugin.cjs (2a42d6b): exporta JSON realmente retornado pelo handler de interação, somente em execução de fixtures isoladas quando WV_MSX_VISUAL_JSON está configurado.
- test_msx_visual.py (a5523c6): usa Chromium/Playwright com o app oficial em https://msx.benzac.de/ e start=content:<URL>. Intercepta apenas a URL do fixture JSON e as artes sintéticas do fixture. Não emula o renderizador. Captura home vazia/parcial, home com ranking, recentes, título longo, ranking, categorias e páginas pessoais em 1280x720 e 1920x1080. Exige que o renderizador solicite JSON e exiba o texto esperado. Salva PNGs, limites do texto e previews JPEG de 720p.
- .github/workflows/msx-visual.yml (47f5ab1): job separado, sem credenciais de deploy. Run 48112390202, job 147640673287, em execução na consulta inicial. Artefato whovision-msx-native-visual. A captura não é aprovação estética; exige inspeção humana ou comparação visual posterior.
- Referências: https://msx.benzac.de/wiki/index.php?title=Content_Item_Object (título inferior, headline/texto superior; separación; progress relativo 0..1); https://benzac-de.github.io/msx-knowledge-base/reference/json-building-guide.html (teste pelo web MSX).

## Critérios para próxima liberação
1. Conferir home renderizada nos dois tamanhos, título longo sem sobreposição, menu completo, fundo neutro/cinematográfico sem marca padrão do MSX, foco visível, área segura para TV.
2. Revisar capas preservando proporção e texto/progresso legível. Não inventar itens para completar ranking; mostrar contagem real e estado vazio intencional.
3. Conferir páginas pessoais, catálogo/categorias, retorno e foco. Em seguida revisar visualmente comparando capturas do usuário e referências aprovadas.
4. Exigir aprovação visual explícita do candidato com evidências de renderização além do CI funcional antes de publicar outra revisão de homologação. Teste em TV física permanece último gate, não substituto da QA interna.

## Limites
Não houve alteração do aplicativo publicado, produção, credenciais, bancos ou infraestrutura. Ambiente local sem acesso DNS ao MSX oficial; execução real delegada ao CI GitHub, ainda não concluída nesta consulta. Não declarar renderização aprovada até obter e inspecionar as capturas. Fixture é somente teste, não dados ou funcionalidades de produção.
