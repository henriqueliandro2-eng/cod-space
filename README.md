# hen-IDE

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.13 ou superior"/>
  <img src="https://img.shields.io/badge/PySide6-Qt-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="PySide6 Qt 6.12.0"/>
  <img src="https://img.shields.io/badge/Interface-Portugu%C3%AAs-Brazil-green?style=for-the-badge" alt="Interface em português"/>
  <img src="https://img.shields.io/badge/Status-Em%20desenvolvimento-orange?style=for-the-badge" alt="Em desenvolvimento"/>
</p>

<p align="center">
  <strong>Uma IDE desktop brasileira feita para escrever, executar, depurar e publicar projetos Python.</strong>
</p>

<p align="center">
  Editor moderno · Terminais integrados · Git e GitHub · IA por projeto · Temas brasileiros · Build de executáveis
</p>

---

## O que é a hen-IDE

A hen-IDE é uma IDE desktop criada com Python e PySide6. Ela combina as ferramentas essenciais do desenvolvimento em uma interface totalmente pensada para falantes de português brasileiro.

Projetos são separados em processos próprios, permitindo trabalhar em várias aplicações sem misturar editores, estados de execução e recursos de terminal.

> Este projeto está em desenvolvimento ativo. Algumas integrações podem exigir configuração adicional ou validar melhor em determinados ambientes.

---

## Principais recursos

### Editor de código

- Realce de sintaxe e temas visuais personalizáveis
- Números de linha, destaque da linha atual e dobramento de blocos
- Múltiplos cursores e seleção de ocorrências
- Busca e substituição em arquivos ou em todo o projeto
- Autocomplete inteligente baseado no código e nos pacotes da venv
- Dicas de assinatura de funções
- Ir para definição, voltar e encontrar referências
- Duplicação, movimentação e exclusão rápida de linhas
- Comentários em bloco com atalhos
- Calha com marcadores de Git, breakpoints, bookmarks e diagnósticos
- Salvamento automático
- Detecção externa de alterações em arquivos
- Suporte a diferentes encodings

### Múltiplas linguagens

O editor possui providers de linguagem para:

- Python
- JavaScript e TypeScript
- HTML e XML
- JSON e YAML
- Markdown
- Shell
- SQL
- C e C++
- Lua
- Makefile
- Dockerfile
- Arquivos de texto

Cada linguagem pode oferecer realce, outline, dobramento, lint ou execução conforme o suporte disponível.

### Projetos e ambiente

- Tela inicial com projetos recentes
- Abrir uma pasta ou um arquivo
- Criar novos projetos com templates
- Escolher o interpretador Python
- Criar uma venv própria para cada projeto
- Clonar repositórios locais ou do GitHub
- Separar o Python da IDE do Python usado pelo projeto
- Abrir diferentes projetos em instâncias independentes

### Terminal integrado

- PowerShell integrado
- Múltiplas abas de terminal
- Saída do código em tempo real
- Exibição separada de `stdout` e `stderr`
- Cores ANSI
- Integração com a venv do projeto
- Painel de JSON para explorar a saída dos executáveis
- Depurador integrado com breakpoint, continuar, entrar, sair e parar
- Executores configuráveis para linguagens não-Python

### Estrutura e navegação

- Explorer com árvore de arquivos
- Outline por arquivo e por projeto
- Navegação direta entre classes, funções e linhas
- Busca em todo o projeto
- Histórico de navegação
- Contagem de referências
- Indicadores visuais de alterações no Git

### Git e GitHub

- Status de arquivos staged e não staged
- Commit, push e pull
- Histórico de commits
- Visualização de diferenças
- Branches locais e remotas
- Checkout e merge
- Stash
- Publicação e clonagem de repositórios
- Login opcional pelo GitHub Device Flow
- Suporte a várias contas salvas
- Operações autenticadas sem persistir o token na URL do remoto
- Alertas de conflitos, branch atrasada ou alterações pendentes

### Inteligência artificial

O painel de IA pode trabalhar com contexto do projeto e oferecer:

- Conversas com histórico
- Memória por projeto
- Planejamento e revisão de respostas
- Contexto AST e leitura do projeto
- Tools para leitura e alteração de arquivos
- Anexação explícita de conteúdo web
- Configuração de provedores e papéis
- Suporte a provedores externos e Ollama
- Agentes auxiliares e memória persistida no diretório `.hen`
- Respostas com Markdown e blocos de código
- Integração opcional de voz e transcrição

> Os provedores e modelos disponíveis dependem das configurações e dependências instaladas no ambiente.

### Tradução PT-BR

O projeto possui um tradutor técnico offline voltado para a interface da hen-IDE.

- Interface em português brasileiro
- Tradução de mensagens do Git
- Tradução de avisos, logs e erros
- Tradução da saída de builds
- Mensagens técnicas originais preservadas quando necessário
- Alternância rápida entre PT-BR e inglês na barra de status

### Temas brasileiros

Os temas da hen-IDE são organizados por identidade visual brasileira:

- Goiás, dia e noite
- Rio de Janeiro, dia e noite
- São Paulo, dia e noite
- Cerrado
- Amazônia
- Sertão
- Litoral
- Café com leite
- Açaí
- Iara
- Boitatá
- Carnaval
- Caipirinha
- Festa Junina
- Feijoada
- Coxinha
- Ipê amarelo
- Bossa Nova

As cores cobrem editor, terminal, arquivos, outline, Git, IA, menus e demais painéis. O tema pode ser alterado a quente pelo painel visual de configuração.

### Configuração visual

- Painel para temas
- Painel para atalhos
- Painel para fontes e layout
- Painel para snippets
- Painel para configurações gerais
- Alteração de JSON e opção de edição visual
- Atualização automática das configurações em execução

### Executáveis

A IDE pode preparar e gerar executáveis de aplicações Python:

- Build local com PyInstaller
- Configuração de nome, versão, ícone e arquivo inicial
- Detecção automática de dependências
- Inclusão de arquivos e pastas extras
- Respeito às regras do `.gitignore`
- Uso da venv do projeto
- Geração em modo único ou pasta
- Preparação de releases no GitHub Actions
- Publicação de arquivos `.exe` no Windows
- Opção de release público externo separado do repositório privado do código

---

## Como começar

### Requisitos

- Python 3.10 ou superior
- Git instalado e disponível no terminal
- PySide6
- Sistema compatível com aplicações Qt

Dependências usadas por recursos específicos podem exigir pacotes adicionais.

### Instalação

Clone o projeto:

```bash
git clone https://github.com/hen-riqls/hen-IDE.git
cd hen-IDE
```

Crie e ative um ambiente virtual:

```bash
python -m venv .venv
```

No Windows:

```powershell
.venv\Scripts\activate
```

No Linux ou macOS:

```bash
source .venv/bin/activate
```

Instale as dependências base:

```bash
pip install PySide6 jedi PyNaCl
```

Inicie a IDE:

```bash
python main.py
```

---

## Primeira execução

Na tela inicial, você pode:

1. Criar um novo projeto.
2. Abrir uma pasta existente.
3. Abrir um arquivo.
4. Clonar um repositório.
5. Selecionar um interpretador Python.
6. Criar uma venv para o projeto.
7. Conectar o GitHub, se desejar.

Ao abrir um projeto, cada execução recebe uma janela própria e utiliza o ambiente Python configurado para aquele projeto.

---

## Uso rápido

| Ação | Atalho |
|---|---|
| Executar o projeto | `F5` |
| Abrir a depuração | Comandos e controles da aba de depuração |
| Buscar no arquivo | `Ctrl+F` |
| Substituir | `Ctrl+H` |
| Buscar no projeto | `Ctrl+Shift+F` |
| Salvar | `Ctrl+S` |
| Ir para definição | `F12` ou `Ctrl+Clique` |
| Encontrar referências | `Shift+F12` |
| Comentar ou descomentar | `Ctrl+/` |
| Selecionar próxima ocorrência | `Ctrl+D` |
| Duplicar linha | `Ctrl+Shift+D` |
| Mover linha | `Alt+↑` / `Alt+↓` |
| Tela cheia | `F11` |
| Criar projeto | `Ctrl+Shift+N` |
| Abrir projeto | `Ctrl+Shift+O` |

Os atalhos são configuráveis.

---

## Identidade brasileira

Os elementos visuais e textuais da hen-IDE foram desenvolvidos para apresentar uma experiência brasileira:

- Interface em português brasileiro
- Tradução de mensagens técnicas
- Corretor ortográfico em português para textos e comentários
- Temas inspirados em lugares, paisagens e cultura do Brasil
- Fontes próprias incluídas no projeto
- Terminologia padronizada em português

---

## Modularidade

A hen-IDE organiza seus recursos em motores. Isso permite perfis de inicialização diferentes, reduzindo o carregamento de recursos que não são necessários em determinada sessão.

Perfis disponíveis incluem:

- Perfil normal
- Perfil completo
- Apenas árvore de arquivos
- Ambiente Python
- Executáveis
- Editor com ambiente
- Inteligência artificial
- Editor com inteligência artificial

---

## Público e finalidade

A hen IDE foi criada para:

- Estudantes brasileiros de programação
- Desenvolvedores iniciantes
- Autores de scripts e ferramentas Python
- Pessoas que preferem uma interface em português
- Projetos que precisam de Git, terminal e publicação integrados
- Experimentos com IA aplicada ao desenvolvimento
- Criação de executáveis desktop para aplicações Python

---

## Estado do projeto

Os recursos principais estão implementados e recebem desenvolvimento contínuo. A interface nativa, os builds congelados e integrações específicas ainda precisam de validação em diferentes sistemas, especialmente no Windows.

Recursos em evolução podem incluir:

- Finalização da validação gráfica em Windows
- Build e execução de novos módulos congelados
- Expansão da cobertura de linguagens
- Ampliação do corretor ortográfico completo
- Novos temas e provedores de IA
- Mais opções de depuração e automação

---

## Licença

Os arquivos de licença oficial ainda não estavam definidos na documentação disponível no projeto. Consulte o repositório antes de redistribuir o código ou criar trabalhos derivados.

---

<p align="center">
  Desenvolvida por <strong>HenriqLs</strong> com Python e PySide6.
</p>
