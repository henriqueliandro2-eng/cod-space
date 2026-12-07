# Módulos principais — referência rápida

## painel_ia.py
Orquestrador do painel de IA. Gerencia histórico, system prompt, workers.
- `set_projeto(caminho)` → chamado ao abrir projeto; indexa arquivos e monta contexto
- `set_nucleo(nucleo)` → conecta documentação do _NUCLEO_ ao system prompt
- `set_editor(editor)` → referência ao editor aberto (para HEN-PATCH)
- `_montar_system_prompt()` → monta o system prompt completo com todo o contexto
- `_on_fim(resposta)` → processa resposta: salva arquivos, aplica HEN-PATCH, aciona Crítico

## ias_leitor.py
Crawlea o projeto e gera índice compacto para a IA.
- `ler_projeto(raiz, pastas_ignorar, arquivos_ignorar)` → dict {abs_path: conteúdo}
- `resumo_para_ia(arquivos, raiz, hen)` → string com AST resumida
- `hen_contexto.md` na raiz do projeto → injetado diretamente se existir

## ias_Config.py
Gerencia provedores de IA (OpenAI, Anthropic, Gemini, Ollama, etc.).
- `provedor_para_papel(papel)` → lista de provedores configurados para "principal"/"planejador"/"critico"
- Fonte de verdade para qual IA está ativa — nunca duplicar essa lógica fora daqui

## ias_works.py — IAWorker
Worker de streaming real em QThread.
- Emite `resposta_chunk(str)` durante streaming
- Emite `resposta_fim(str)` quando completo
- Emite `erro(str)` em falha

## ias_hen.py — henManager
Memória persistente por projeto em `.hen/ia/`.
- `carregar(raiz)` → lê estado salvo do projeto
- `para_system_prompt()` → string com memória/histórico relevante
- `pasta_ia()` → caminho para `.hen/ia/`

## main_window.py
Conecta tudo. Chama `painel_ia.set_projeto()`, `set_editor()`, `set_nucleo()`.

## _LOG_/log.py
Sistema de log da IDE. Usar sempre em vez de print().
- `log.ok(arquivo, funcao, msg)` → sucesso
- `log.erro(arquivo, funcao, msg)` → erro
- `log.info(arquivo, funcao, msg)` → informação
