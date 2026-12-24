# WhoVision Roku (nativo 0.2 • paridade)

Aplicação independente para Roku OS, SceneGraph clássico + BrightScript.
Sem navegador/WebView/MSX. Coordenadas FHD com áreas de segurança de TV.
Usa somente os endpoints existentes de `https://tv.whovision.online/api/device/`;
nenhum backend, painel ou MSX é alterado por este diretório. Sem dados,
capas, sinopses ou EPG fictícios: metadados e programação vêm da lista
autorizada (TMDB só como complemento já feito pelo servidor).

## Matriz de paridade (antes → agora)

| Frente | Antes (PR #211) | Agora |
|---|---|---|
| Login | Só cadastro + código de vínculo | Código do provedor + usuário + senha em aparelho novo (vínculo/ativação automáticos, poll de importação, etapa/causa, senha preservada em erro do provedor e limpa só em recusa de credencial/sucesso); código de vínculo continua disponível |
| Home | Alternava Top 10 filmes **ou** séries, com hero | Só Top 10 Filmes **e** Top 10 Séries simultâneos (20 títulos visíveis), número só vazado (contorno), sem canais ao vivo |
| Capas | Poster pequeno | Capa inteira `scaleToFit` sem corte, carga 2x, aquecimento limitado (fila de posters) + cache de imagem do Roku, fallback limpo |
| Detalhes | Título + Assistir/Favoritar | Capa, backdrop, sinopse, elenco, direção, ano/gênero/duração/nota/classificação, temporadas |
| Configurações | Não havia | Qualidade, buffer, ajuste, relógio, maratona (nuvem profile-cloud), parental, listas, sair/trocar conta, aparelho/versão |
| Perfis | Só selecionar | Criar, editar nome, trocar avatar, excluir (Principal protegido), presença, favoritos/progresso por perfil |
| Listas | Não havia | Listar prontas, selecionar, atualizar com etapa/causa, sair/trocar de lista via login |
| Ao Vivo/EPG | Guia do canal selecionado | Preview EPG ao focar canal, grade de vários canais, Hoje/Amanhã, tudo da lista |
| Fullscreen | Vídeo puro | OSD título/categoria/relógio/qualidade, programa atual + progresso + a seguir, guia lateral com ● ASSISTINDO, zapping ↑↓, seek, play/pause |
| Parental | Filtro familiar fixo, sem desbloqueio | PIN configurar/trocar/ativar/desativar/desbloquear/bloquear; grant do servidor guardado só na Task (nunca na cena), vinculado à revisão |
| Favoritos/continuar/busca | Sem capa no cloud, sem progresso visual | Capas do cloud, barra de progresso, badge de tipo, busca com recentes |
| Temporadas | Lista simples | Temporadas + episódios com duração/% assistido/sinopse ao focar, maratona opcional |
| Navegação | Básica | Voltar por tela, foco restaurado, setas entre grades/painéis, OSD/guia |

## Segurança

- Token de instalação e grant parental ficam no registro privado e só são
  usados dentro da `ApiTask`; nunca retornam à cena nem são impressos.
- Senha do provedor só transita no login, mascarada na tela, nunca salva.
- HTTPS com verificação de par/host; artwork só de origem confiável
  (grant same-origin ou TMDB estático); reprodução só HLS/MP4 HTTPS
  autorizados pelo servidor. Sem URL de provedor construída no cliente.

## Compilar e testar

```sh
cd roku
npm ci
npm test
npm run build
```

`npm test` roda o contrato BrightScript puro (fixtures sintéticas) em
interpretador + verificações estáticas de segurança/geometria. O build
(BrighterScript) gera `dist/WhoVision-Roku-beta.zip` não assinado, para
sideload no modo desenvolvedor de um Roku de teste. A CI
(`build-roku-native-preview.yml`) roda teste + build em PR para
`creditos-revendas-v1`/`android-tv-apk-v1` quando `roku/**` muda.

## Limitações honestas (validação física pendente)

- Nada foi validado em Roku físico nesta rodada: foco/controle, escala
  720p/1080p, `PinDialog`/`secureMode`, `maxBandwidth`, codecs/buffers,
  áudio/legendas e o aquecimento de capas precisam de prova no aparelho.
- Formatos fora de HLS/MP4 HTTPS (TS bruto, MKV, DRM, HTTP) continuam
  recusados; sem relay inventado.
- Grade mostra os canais da página atual (até 12 por consulta), não a
  matriz completa de 7 dias de todos os canais.
- Atualização de lista: o endpoint do aparelho expõe estado/contagem;
  a causa enumerada completa aparece no login/importação e nas mensagens
  do servidor, mas o `refresh-status` não devolve `error_code`.
- Não é canal pronto para a Roku Channel Store: falta homologação,
  assinatura de publicação, certificação e testes em firmware real.
