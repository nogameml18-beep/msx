# Paridade Android Web → Android nativo (prévia isolada)

Referência: produção `creditos-revendas-v1` em `cd8b992c206fcb0819d9e124218bd2884322b5f8`:
`server.py`, `cinema_premium_categories.py`, `cinema_premium_details.py`,
`cinema_mobile_live_sheet.py`, `cinema_top10_home.py` e `tv_parity_*`.
Base nativa: prévia #219 (`f663ea789ad088eb4b5a4d3bbf2c1f834d858556`).
Não usar WebView. Não mesclar este PR junto com a versão estável.

## Implementado nesta rodada
- Entrada: identidade Web, QR público funcional, MAC fixo, provedor/usuário/senha, senha do MAC e verificação; credenciais sem persistência.
- Cabeçalho: ícones vetoriais de pesquisa, configurações e perfil; barra inferior com cinco destinos, cores e dimensões da referência; D-pad mantido.
- Home: arte real cobrindo o hero, degrade, ações e indicadores, scroll com header fixo e Top 10 com numeral vazado no lado; capas 2:3, títulos e badges reais. Sem canais na Home.
- Catálogo: contagens reais, seletor de categoria em bottom sheet com lista completa/filtrável, seleção e contador separados, ordenação, pesquisa por categoria, 3/4/5 colunas no toque como Web; TV com sidebar e foco.
- Ao vivo: PlayerView + Media3 autorizados em prévia, logo de reserva, expansão tela cheia, liberação do decoder antes da tela cheia/segundo plano, EPG real, categoria, pesquisa, favoritos e recentes separados, número do provedor quando presente. Não abre automaticamente avisos.
- Detalhes: tela cheia no toque, header fixo, só mostra arte depois de carregada, ações independentes Assistir, Favoritar e Minha lista; temporadas e sinopse.
- Perfil: ícones/cores do Web, seleção, entrar, edição visual de avatar, lista de perfis; Minha lista local por perfil/revisão e favoritos cloud independentes.
- Configurações: assinatura, validade, catálogo, listas, saída da lista via API, edição de perfil, histórico da lista atual, controle parental do servidor, buffer Media3 real, enquadramento, timing, maratona, modo de tela, desempenho, recuperação.
- Telemetria de plataforma autenticada pelo mesmo endpoint Web; nenhuma plataforma presumida no admin.
- APK de debug isolado `online.whovision.tv.nativepreview3`, código 19. Não substituir o APK estável; release/AAB seguem sem assinatura.

## Validação e limites
Os testes automatizados exercitam o APK nativo com dados fictícios, sem conectar a lista real do proprietário. Capturas devem ser inspecionadas em telefone/tablet/TV, e o APK deve ser homologado fisicamente com lista autorizada antes de afirmar equivalência total. Web e Media3 são motores distintos; ajustar os mesmos controles não significa os mesmos codecs, disponibilidade ou latência de rede. A limpeza de histórico nativa afeta o perfil e revisão selecionados, não as outras listas sem consulta autorizada. Ainda não se deve afirmar paridade pixel a pixel, todos os estados de erro real, todos os formatos/qualidades ou homologação Google Play. Não publicar nem alterar o servidor, MSX, APK estável, Roku ou chaves de produção neste candidato.
