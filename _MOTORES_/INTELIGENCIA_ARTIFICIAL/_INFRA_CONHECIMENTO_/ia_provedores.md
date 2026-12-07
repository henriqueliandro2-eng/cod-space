# Sistema de IA — como funciona internamente

## Provedores suportados
OpenAI, Anthropic (Claude), Google Gemini, Ollama (local), e qualquer API OpenAI-compatible.
Configurados via ⚙ na barra do painel de IA.

## Papéis dos agentes
- **principal** → IA que responde ao usuário (obrigatório)
- **planejador** → IA auxiliar que gera plano de raciocínio antes da principal (opcional)
- **critico** → IA auxiliar que revisa a resposta da principal (opcional)

## Pipeline de resposta
1. Usuário envia mensagem
2. Se planejador configurado e pergunta não é simples → PlanejadorWorker gera plano oculto
3. IAWorker (principal) recebe histórico + plano + contexto → streaming para o chat
4. `_on_fim` detecta tokens especiais na resposta:
   - `[VER: arquivo.py]` → injeta arquivo e re-chama a IA (máx. 5 iterações)
   - `HEN-PATCH` → aplica edição cirúrgica no editor
   - `HEN-PIP: pacote` → instala pacote na venv do usuário
   - `HEN-RUN: cmd` → propõe execução de comando (se autonomia ativa)
   - blocos `# 📁 caminho/arquivo.py` → salva arquivo no disco
5. Se crítico configurado → revisão automática (não para perguntas simples)

## Contexto injetado no system prompt (em ordem)
1. `_SYSTEM_BASE` → instruções base de comportamento
2. `_INFRA_CONHECIMENTO_/` → esta base de conhecimento da IDE
3. Bloco PROJETO ATIVO → nome, raiz, estrutura de pastas, modo bootstrap/normal
4. Instruções adicionais do usuário (se configuradas em ⚙)
5. Memória persistente do projeto (henManager)
6. Contexto do _NUCLEO_ (se conectado via set_nucleo)
7. Índice AST do projeto (resumo_para_ia)

## hen_contexto.md
Se existir na raiz do projeto, é injetado no índice AST.
É o lugar ideal para o usuário descrever o projeto em linguagem natural.
A IDE pode criar este arquivo automaticamente para projetos novos.
