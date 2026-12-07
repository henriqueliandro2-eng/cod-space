# Arquitetura do hen-ia

> **Contrato atual — AI-first:** o painel de IA é o núcleo da aplicação.
> Editor, árvores e terminais são camadas de suporte e não definem uma IDE
> tradicional. Esta árvore combina a arquitetura pretendida com o estado
> parcial encontrado no disco; presença de uma pasta não prova integração.

## Camadas principais

```
hen/
├── main.py                    ← ponto de entrada desktop
├── _APP_/main_window.py       ← casca atual e composição parcial
├── _CONFIGURA_/               ← constantes, temas, configurações globais
├── _LOG_/log.py               ← sistema de log (nunca use print())
├── _UTILITARIOS_/             ← ícones, helpers, widgets reutilizáveis
├── _PAINEL_DIREITO_/Ias/      ← núcleo de IA, agentes e ferramentas
├── _PAINEL_ESQUERDO_/         ← contexto visual do projeto e da IA
├── _EDITOR_/                  ← superfície auxiliar para conferir alterações
├── _TERMINAIS_/               ← processos e saídas auxiliares da IA
├── _NUCLEO_/                  ← legado; não encontrado nesta cópia
├── _APPDATA_/                 ← gerencia %APPDATA%\hen\ (paths, backup, sessão)
└── _INFRA_CONHECIMENTO_/      ← base de conhecimento injetada no system prompt
```

## Núcleo atual

O fluxo principal deve partir de:

1. projeto aberto e contexto rastreável;
2. PainelIA e histórico;
3. memória persistente em `.hen/`;
4. agentes, ferramentas, provedores e orquestração;
5. artefatos e permissões para operações no projeto.

O editor, o FileTree/HenTree e os terminais entram somente quando o fluxo da
IA precisa apresentar contexto, revisar uma alteração ou acompanhar um processo.
O `FileTree` antigo e os terminais herdados não estão integrados à composição
atual de `_APP_/main_window.py`.

## Regra de threading
Toda operação pesada roda em QThread — nunca na UI thread.
Workers emitem sinais → slots no GUI thread processam o resultado.
Padrão: criar QThread + Worker, moveToThread, conectar sinais, thread.start().

## Persistência local
- `%APPDATA%\hen\` → configs globais (gerenciado por _APPDATA_)
- `<projeto>\.hen\` → memória da IA, histórico de chat, índice FAISS
- `<projeto>\.venv\` → venv do usuário (criada automaticamente pela IDE)
