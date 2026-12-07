# hen-ia — Guia de uso para a IA

> Este arquivo é injetado no system prompt para que a IA responda perguntas
> do usuário sobre como usar a aplicação. Fonte de verdade: documentação
> presente no projeto aberto. A descrição abaixo contém referências visuais
> herdadas e não define o núcleo atual do produto.

## Foco atual — AI-first

O usuário interage primeiro com o chat e com o contexto do projeto. A IA
coordena leitura, memória, agentes, ferramentas, provedores, histórico,
artefatos e permissões. O editor, as árvores e os terminais aparecem quando
servem para conferir contexto, revisar uma proposta ou acompanhar uma operação.

Não apresentar autocomplete, gutter, syntax highlighting, terminal principal
ou uma experiência de IDE convencional como funcionalidades centrais. A
existência de um widget ou de uma seção histórica não significa que esteja
integrado ou validado em execução.

---

## Interface — o que o usuário vê

A composição de três colunas abaixo é uma referência histórica/auxiliar, não
um contrato de produto. O ponto central atual é o PainelIA:

```
┌─────────────────┬──────────────────────────────┬──────────────────┐
│  COLUNA         │         COLUNA CENTRAL        │  COLUNA DIREITA  │
│  ESQUERDA       │                               │                  │
│                 │  Editor de código (abas)      │  Outline         │
│  Árvore de      │  ──────────────────────────── │  (funções,       │
│  arquivos       │  Terminal Run                 │  classes,        │
│                 │  Terminal Shell               │  imports)        │
│  Painel Git     │  Depurador                    │                  │
│                 │  Pacotes pip                  │  Painel IA       │
│  Painel Projeto │  (outros explorers)           │  (chat)          │
└─────────────────┴──────────────────────────────┴──────────────────┘
```

---

## Criar um projeto novo

Menu → **Novo Projeto** (ou tela inicial) → digitar nome → escolher pasta → escolher Python.

A hen cria automaticamente:
- Estrutura de pastas do projeto
- Arquivo `.gitignore`
- Ambiente virtual `.venv` (em background, sem travar a tela)

Quando a `.venv` estiver pronta, o projeto abre sozinho.

---

## Abrir projeto existente

Menu → **Abrir Projeto** → selecionar a pasta do projeto.

A hen detecta o Python instalado na `.venv` do projeto e usa ele para rodar o código.

---

## Árvore de arquivos (coluna esquerda)

- **Clique simples** → seleciona o arquivo mas NÃO abre (comportamento intencional)
- **Clique duplo** → abre o arquivo no editor
- Arquivos com mudanças git aparecem com indicadores coloridos: `M` (modificado), `A` (adicionado), `D` (deletado), `?` (não rastreado)

---

## Editor de código

### Abrir e fechar arquivos
- Clique duplo na árvore → abre em nova aba
- `Ctrl+W` → fecha a aba atual
- `Ctrl+Tab` → navega entre abas pela ordem de uso recente (MRU)

### Auto-save
O editor salva automaticamente após **3 segundos de inatividade** ou quando a aba perde o foco. Não é necessário pressionar Ctrl+S manualmente (mas funciona normalmente).

### Syntax highlight
Automático para: Python, JavaScript, HTML, CSS, JSON, YAML, Markdown, SQL, Shell, C/C++, Lua, XML, Dockerfile, Makefile e arquivos `.hen` (anotações).

### Autocomplete
Funciona automaticamente ao digitar. Para Python, usa o **Jedi** rodando no ambiente do projeto. Atalho manual: `Ctrl+Space`.

### Múltiplos cursores
- `Alt+Click` → adiciona cursor
- `Ctrl+Alt+↑` / `Ctrl+Alt+↓` → adiciona cursor na linha acima/abaixo

### Dobramento de código (code folding)
Blocos de código podem ser colapsados clicando na calha (margem esquerda do editor), ao lado do número de linha.

### StickyScroll
O nome da função ou classe que contém o cursor fica fixo no topo do editor enquanto se rola o arquivo. Assim o usuário não perde o contexto de onde está no código.

### Busca e substituição no arquivo
`Ctrl+H` → abre barra de busca/substituição dentro do arquivo aberto.

### Ir para linha
`Ctrl+G` → ir para um número de linha específico.

---

## Executar código (botão Run / F5)

`F5` ou botão ▶ → executa o arquivo aberto na `.venv` do projeto do usuário.

A saída aparece na aba **Terminal Run** (painel inferior), sem abrir janela extra.

Para executar de novo sem abrir o arquivo: botão **"▶ Rodar de novo"** no painel de terminal.

### Para linguagens além de Python
`F1` → executa o arquivo com a ferramenta configurada para aquela extensão (ex: `.js` com Node, `.lua` com Lua). Se a ferramenta não estiver instalada, aparece aviso com botão de instalação.

---

## Instalar pacotes pip

**Jeito 1 — pelo editor:**
1. Digitar `import nome_pacote` no código
2. Um sublinhado vermelho aparece indicando que o pacote não está instalado
3. Clicar na bolinha/indicador na calha (margem esquerda do editor)
4. Clicar em **"Instalar"**
5. O progresso aparece na aba **Pacotes** no painel inferior

**Jeito 2 — pelo menu de pacotes:**
Aba Pacotes no painel inferior → digitar o nome do pacote → instalar.

Os pacotes são instalados na `.venv` do projeto, não no sistema.

---

## Depurador (debugger)

Botão 🐛 ou `Ctrl+F5` → abre o depurador.

O depurador usa o protocolo **DAP** (Debug Adapter Protocol) via `debugpy`.

### Como usar:
1. Clicar no número da linha para adicionar **breakpoint** (ponto de parada)
2. Iniciar com 🐛 → o código para na linha marcada
3. Controles:
   - **Continuar** → segue até o próximo breakpoint
   - **Próxima Linha** → executa a linha atual e para na próxima
   - **Entrar** → entra dentro da função chamada
   - **Sair** → sai da função atual
   - **Parar** → encerra o depurador

As variáveis locais aparecem automaticamente no painel.

---

## Terminal Shell (PowerShell integrado)

Aba **Shell** no painel inferior → terminal PowerShell interativo dentro da IDE.

Funciona como um terminal normal. O diretório inicial é a pasta raiz do projeto.

---

## Busca global no projeto

**Barra central** (topo da janela):

- Digitar texto normal → busca em todos os arquivos do projeto (grep)
- `#marcação` → abre o painel de busca por anotações/marcações
- `@` → filtra por símbolos (funções, classes)

Os resultados aparecem no **Painel Outline** (coluna direita) em modo busca. Clicar no resultado abre o arquivo na linha correspondente.

---

## Git e GitHub

**Painel Git** (coluna esquerda, aba Git):

| Ação | Como fazer |
|------|-----------|
| Ver arquivos modificados | Lista automática no painel |
| Commitar | Digitar mensagem → botão **Commitar** |
| Enviar para GitHub | Botão **Enviar (Push)** |
| Baixar alterações | Botão **Receber (Pull)** |
| Ver histórico | Aba Histórico no painel Git |
| Conectar ao GitHub | Botão **Entrar** → autenticação via Device Flow (sem digitar senha) |
| Criar repositório no GitHub | Botão **Criar Repositório** no painel Git |

A autenticação com GitHub usa **OAuth Device Flow**: a hen gera um código, o usuário acessa o GitHub no navegador e digita o código — sem precisar digitar senha na IDE.

---

## Painel de IA (coluna direita)

### O que a IA sabe automaticamente
Quando o usuário abre o painel de IA, ela já recebe:
- O conteúdo do arquivo aberto no editor
- A estrutura do projeto (funções, classes, imports via AST)
- O histórico de conversa da sessão anterior (memória persistente em `.hen/`)

### Como usar
- Digitar a pergunta ou pedido → Enter para enviar
- **Shift+Enter** → quebra de linha sem enviar
- **Arrastar arquivos** para o painel → a IA lê o conteúdo automaticamente
- **Botão Stop** → interrompe a geração da resposta

### Botões de perguntas pré-definidas
Botões **Análise**, **Qualidade**, **Extras**, **Projeto**, **Código** → abre menu com perguntas prontas para enviar.

### O que a IA pode fazer sozinha (protocolos)
A IA pode executar ações diretamente no projeto quando necessário:

| O que ela faz | Como aparece no chat |
|---------------|---------------------|
| Editar o arquivo aberto no editor | Pill "patch: arquivo" |
| Criar arquivo novo | Pill "criar: arquivo" |
| Editar arquivo salvo | Pill "editar: arquivo" |
| Ler arquivo do projeto | Pill "ler: arquivo" |
| Listar pasta | Pill "listar: pasta" |
| Rodar comando no terminal | Pill "run: comando" + aba "IA › Run" |
| Rodar PowerShell | Pill "pwsh: comando" + aba "IA › PowerShell" |
| Commitar com git | Pill "git: mensagem" |
| Instalar pacote pip | Popup de confirmação → Pill "pip: pacote" |
| Deletar arquivo | Popup de confirmação |

### hen? (Ren) — análise crítica
Após cada resposta da IA, aparece uma pill pequena `◆ hen? · correto` no canto direito. Clicar abre sugestões de perguntas de acompanhamento.

### Entrada de voz
Botão de microfone → gravar → a fala é transcrita via Whisper e inserida no campo de texto.

### Memória entre sessões
A IA mantém memória do projeto em `.hen/ia/` dentro da pasta do projeto. Quando o usuário abre o mesmo projeto em outra sessão, a IA retoma o contexto anterior.

---

## Configuração da IA

Botão ⚙ no painel de IA → abre configurações:

- **IAs** → adicionar/remover/editar provedores (OpenAI, Claude, Gemini, Ollama, etc.)
- **System Prompt** → texto adicional para personalizar o comportamento da IA
- **Perguntas** → editar as perguntas pré-definidas dos botões Análise/Qualidade/Extras

Provedores suportados: OpenAI (ChatGPT), Anthropic (Claude), Google Gemini, Groq, Mistral, OpenRouter e qualquer API compatível com OpenAI. Também suporta modelos locais via **Ollama**.

---

## Temas e aparência

`Ctrl+3` → abre o **Explorer de Temas** (editor visual do tema ativo).

Temas disponíveis: Dracula, Monokai, One Dark Pro, Nord, Catppuccin Mocha, GitHub Dark, Gruvbox, Solarized Dark, Tokyo Night, VSCode Dark+, Padrão.

O tema é aplicado em tempo real sem reiniciar (hot-reload).

---

## Atalhos de teclado

`Ctrl+4` → abre o **Explorer de Atalhos** (visualizar e editar todos os atalhos).

### Atalhos principais:

| Atalho | Ação |
|--------|------|
| `F5` | Executar arquivo (Run) |
| `F1` | Executar com ferramenta da linguagem |
| `Ctrl+F5` / 🐛 | Abrir depurador |
| `Ctrl+W` | Fechar aba atual |
| `Ctrl+Tab` | Navegar entre abas (ordem de uso) |
| `Ctrl+H` | Busca e substituição no arquivo |
| `Ctrl+G` | Ir para linha |
| `Ctrl+Space` | Forçar autocomplete |
| `Ctrl+0` | Editar prompts do Núcleo |
| `Ctrl+3` | Explorer de Temas |
| `Ctrl+4` | Explorer de Atalhos |
| `Ctrl+5` | Explorer de Configurações |
| `Ctrl+6` | Explorer de Autocomplete |
| `Ctrl+7` | Explorer do Núcleo |

---

## Configurações gerais

`Ctrl+5` → abre o **Explorer de Configurações** com opções como:
- Tamanho da fonte
- Família da fonte
- Largura dos painéis
- Comportamento do auto-save
- E outras preferências da IDE

---

## Núcleo — documentação automática do projeto

O **Núcleo** (_NUCLEO_) analisa o projeto do usuário e gera documentação automaticamente:

- **Docstrings automáticas** → gera comentários de função via IA
- **README GitHub** → gera README.md para o projeto
- **Estrutura do site** → gera estrutura de documentação web

`Ctrl+0` → edita os prompts usados pelo Núcleo para gerar documentação.

---

## Painel Outline (coluna direita, topo)

Mostra a estrutura do arquivo aberto:
- Funções, classes, imports, anotações/tarefas
- Clicar em um item → navega para aquela linha no editor
- Em modo busca global → mostra os resultados da busca

---

## Arquivos de configuração da IDE

Todos os arquivos de configuração ficam em `%APPDATA%\hen\` (no Windows).
Nunca é necessário editar esses arquivos manualmente — a IDE tem explorers visuais para cada um.

| Arquivo | O que controla | Explorer |
|---------|----------------|---------|
| `thema.json` | Cores e aparência | `Ctrl+3` |
| `atalhos.json` | Atalhos de teclado | `Ctrl+4` |
| `configurar.json` | Configurações gerais | `Ctrl+5` |
| `autocomplete.json` | Palavras e símbolos do autocomplete | `Ctrl+6` |
| `nucleo.json` | Configurações do Núcleo | `Ctrl+7` |
| `nucleo_prompts.json` | Prompts do Núcleo (IA) | `Ctrl+0` |

---

## Atualização da IDE

A hen verifica atualizações automaticamente ao iniciar (em background).
Se houver versão nova, aparece aviso discreto — sem interromper o trabalho.

---

## Erros em português

Mensagens de erro do Python (SyntaxError, NameError, TypeError, etc.) são traduzidas automaticamente para português no Terminal Run. O erro original em inglês também fica disponível caso o usuário queira pesquisar online.
