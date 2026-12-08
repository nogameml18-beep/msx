# WhoVision — ciclo 05: recuperação contextual de reprodução nativa
Base 71a0a7c9f052912ddc0d41b00902cd1d021ff221: seis grupos aprovados nas execuções 47979613683 e 47979613670.

## Implementação
- server.py (38cab74, 57a1d1e): erros nas etapas de resolução de conteúdo, consulta de episódios e preparação da URL de reprodução geram tela horizontal com nome do conteúdo, mensagem neutra, retorno à origem e Início. Para falhas recuperáveis há tentativa manual com foco explícito, usando referência vinculada à revisão, modo, dispositivo, lista e perfil. A nova tentativa passa pelo status de licença e pela resolução autorizada novamente. Erros 401/403/409 não oferecem retry direto; não são exibidas mensagens brutas de provedores. Após preparação bem-sucedida, botão Assistir recebe foco explícito; não há início automático de reprodução.
- test_msx_plugin.cjs (2fb506b, 3b737b0): testes de erro de resolução e recuperação de filme, resposta 403 sem vazamento, episódio com nova resolução e retorno à página original, M3U com falha e recuperação, foco Assistir, tentativa antiga após mudança de perfil e bloqueio de licença.
- Não alteradas as regras de licença, histórico, favoritos, layout da Home, produção ou custos.

## Validação
- 2fb506bca506ff1353b347908d4d9ec88ebc0e66: protocolo MSX e ambas migrações aprovados; servidor, navegador e escala ainda em execução na última consulta (47980523545, 47980523557).
- 3b737b0d1bcb41a7e2ec58313e3d8ee903269266: validação iniciada (47980656055, 47980656111); não declarar aprovação até conclusão.
- Os testes simulam API e protocolo de interação MSX. Não executam reprodução física em Smart TV. A mudança atua na preparação da reprodução, não na reconexão automática de vídeo interrompido depois de o player nativo assumir o controle. A fidelidade visual ao vídeo de referência não foi comparada diretamente neste ciclo.

## Próximo passo exato
Confirmar CI de 3b737b0 e do registro, corrigir falhas. Revisar mecanismos documentados pelo MSX para erros durante a reprodução e retomada, evitando prometer suporte inexistente; testar no simulador e, quando houver candidato publicado em homologação com backup e configuração revisados, solicitar teste físico. Em seguida retomar refinamento da Home, categorias e administração sem perder requisitos.
