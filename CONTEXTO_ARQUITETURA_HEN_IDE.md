# Contexto e arquitetura da hen IDE

**Documento de referência para quem for trabalhar neste projeto.**  
**Estado do código observado:** 24/11/2026. Verifique a árvore e o código atual
antes de tratar qualquer detalhe de implementação como ainda verdadeiro.

## 1. Para que serve este documento

Este arquivo reúne o contexto necessário para entender:

- o que é a hen IDE e qual problema de arquitetura a reorganização pretende
  resolver;
- a diferença entre o núcleo e os motores;
- quais motores já aparecem no código e quais ainda são planos;
- como o projeto pretende testar motores isoladamente;
- o que já existe e o que falta nos contratos entre núcleo e motores;
- as regras de trabalho que devem ser preservadas.

Ele descreve a intenção arquitetural e o estado conhecido do código. **Não
certifica que a interface gráfica foi validada no Windows nem que todos os
recursos funcionam em execução.**

## 2. Resumo da ideia

A hen IDE é uma IDE **desktop**, feita em Python e PySide6. Não é um projeto web
ou mobile.

A arquitetura tem duas partes principais:

- **Núcleo (`_NUCLEO_`)**: inicia e coordena a IDE, mantém a janela principal,
  oferece pontos de integração e administra o ciclo de vida dos componentes.
- **Motores (`_MOTORES_`)**: módulos funcionais que implementam as capacidades
  da IDE, como editar código, navegar arquivos, buscar, usar Git, executar
  programas e criar executáveis.

O objetivo é que o núcleo consiga trabalhar com diferentes conjuntos de motores.
Durante o desenvolvimento, deve ser possível testar o núcleo com um motor por
vez, com vários motores ou sem um motor específico. Assim, falhas de um recurso
não devem derrubar toda a IDE nem esconder a origem do problema.

**Parte da arquitetura já está implementada.** Há catálogo, perfis de boot,
validação de dependências e estados explícitos para os motores catalogados. A
seleção ocorre antes da criação da janela; descarregar motores em execução e
validar a GUI no Windows continuam fora do que foi confirmado.

## 3. O problema que motivou a reorganização

Antes da reorganização, partes grandes da IDE estavam concentradas em arquivos
monolíticos e os componentes dependiam bastante uns dos outros. Um problema em
uma área podia afetar outras, dificultando descobrir qual componente falhou.

Os registros históricos disponíveis citam dois exemplos:

- a janela principal, antes em um arquivo com cerca de 4.607 linhas, foi
  dividida em `_NUCLEO_/APP/Main_window/`;
- a antiga `FileTree.py`, com cerca de 1.673 linhas, foi dividida no pacote
  `_MOTORES_/FILE_TREE/` e depois promovida a `_NUCLEO_/FILE_TREE/`, onde fica
  como componente permanente da IDE.

**[INFORMAÇÃO NÃO CONFIRMADA]** Os registros disponíveis não preservam uma cópia
completa da árvore antiga. Não se deve inventar nomes ou caminhos antigos além
desses exemplos.

A reorganização separou responsabilidades, mas **separar arquivos em pastas não
é suficiente para desacoplar os componentes**. Para isso, o núcleo e os motores
precisam de contratos e regras de ciclo de vida consistentes.

## 4. Como a arquitetura deve funcionar

### 4.1 Núcleo

O núcleo deve:

1. iniciar a aplicação desktop e montar sua janela;
2. manter áreas de interface nas quais os motores podem aparecer;
3. descobrir quais motores estão disponíveis e quais foram habilitados;
4. conferir dependências entre motores;
5. fornecer serviços da aplicação por interfaces explícitas — por exemplo,
   projeto ativo, abrir arquivo, status e solicitação de execução;
6. informar quando uma capacidade não existe, está desativada ou falhou ao
   iniciar;
7. encerrar corretamente os recursos de um motor quando ele for desativado.

O núcleo não deve conter a implementação interna de todos os recursos. Deve
coordenar os motores, não substituí-los.

### 4.2 Motores

Cada motor deve concentrar uma área funcional e declarar, de forma explícita:

- sua identidade e suas capacidades;
- de quais serviços do núcleo precisa;
- se depende de outros motores;
- como inicia, informa falha e encerra;
- quais threads, timers, sinais e processos pertencem a ele.

Um motor não deve acessar atributos privados de outro motor ou da `MainWindow`
como atalho para obter serviços. Quando precisar de outra capacidade, deve
solicitá-la por um contrato definido.

### 4.3 Selecionar e remover motores

A seleção é feita no boot por `HEN_PERFIL_MOTORES`, `--perfil-motores <nome>`
ou `--perfil-motores=<nome>`. A ordem é: argumento explícito do carregador,
linha de comando, variável de ambiente e perfil padrão no JSON.

`_NUCLEO_/perfis_motores.json` define:

- `normal`: habilita todos os motores catalogados;
- `full`: habilita explicitamente os dez motores opcionais;
- `file_tree_only`: perfil legado válido, sem motores opcionais ativos; a árvore
  de arquivos continua disponível por ser parte permanente do núcleo;
- `ia_only`: habilita somente o motor opcional `INTELIGENCIA_ARTIFICIAL`,
  incluindo HenTree; a File Tree do núcleo continua disponível;
- `editor_ia`: habilita `EDITORES` e `INTELIGENCIA_ARTIFICIAL`;
- `editor_ambiente`, `editor_executavel` e `editor_venv`: perfis focados em
  combinações específicas e suas dependências de interface.

O núcleo não ativa dependências automaticamente. Se um perfil habilitar um
motor sem uma dependência obrigatória, o motor fica bloqueado e o conflito é
registrado no log e apresentado na barra de status.

Os estados registrados incluem disponível, iniciando, ativo, desativado,
ausente, falhou, bloqueado e encerrado. A interface usa painéis explicativos
para motores indisponíveis. A troca de perfil é feita reiniciando a IDE;
descarregamento em tempo de execução não está implementado.

## 5. A árvore de arquivos no núcleo

O componente de árvore de arquivos fica em `_NUCLEO_/FILE_TREE/` e está
disponível em todos os perfis. Ele recebe o contrato `FileTreeHost` para avisos
de abertura, renomeação e remoção. A árvore não procura `window().tabs` nem
consulta o carregador de motores.

Quando `GITS` está desativado, a árvore não executa `git status` nem `git add`,
não inicia o timer de status e oculta os controles de staging. A importação
pública antiga `_MOTORES_.FILE_TREE.PainelArquivos` é mantida como shim.

## 6. Componentes atuais

Os diretórios abaixo foram encontrados na árvore examinada. A descrição é do
papel pretendido de cada área; não é garantia de validação funcional completa.

### 6.1 Motores opcionais existentes

A árvore de arquivos não é um motor: é um componente permanente do núcleo em
`_NUCLEO_/FILE_TREE/`.

| Motor | Local | Responsabilidade |
|---|---|---|
| Editores | `_MOTORES_/EDITORES/` | Editor de código e recursos associados: autocomplete, estado/ações do editor, realce, navegação, indexação, outline e elementos visuais. |
| Terminais | `_MOTORES_/TERMINAIS/` | Execução do projeto, terminal, depuração, tarefas e visualizadores de saídas como JSON e HTML. |
| Git/GitHub | `_MOTORES_/GITS/` | Operações Git do projeto, autenticação e contas GitHub, repositórios, diferenças, branches e histórico. |
| Buscas | `_MOTORES_/BUSCAS/` | Despacho de buscas por arquivos, texto, linhas, símbolos, anotações e comandos. |
| Ambiente Python | `_MOTORES_/AMBIENTE_python/` | Seleção de interpretador, gerenciamento de pacotes e migração da venv do projeto. |
| Executável | `_MOTORES_/EXECUTAVEL/` | Configuração e processo de build local e de release do projeto aberto. |
| Venv compartilhada | `_MOTORES_/_VENV_HEN_/` | Interface de gerenciamento do ambiente Python compartilhado usado por recursos da própria IDE em runtime. |
| Inteligência Artificial | `_MOTORES_/INTELIGENCIA_ARTIFICIAL/` | Assistentes, agentes, ferramentas e HenTree. |
| SAC | `_MOTORES_/SAC/` | Análise do projeto, contexto e documentação. |
| Navegador | `_MOTORES_/NAVEGADOR/` | Navegação web em abas integradas à IDE. |

Alguns detalhes internos importantes:

- O motor `EDITORES` contém subáreas como `Editor/`, `Core/`,
  `Funcionalidades/`, `Autocomplete/`, `Editor_hen/`, `Indexador/`, `Outline/`
  e `Ui/`.
- O motor `TERMINAIS` inclui `Debug/`, `Mult_Terminais/` e `Tarefas/`.
- O motor `EXECUTAVEL` separa partes de build local em `exec_local/` e release
  em `release/`.
- A integração entre File Tree e Git usa o contrato `FileTreeHost`/`GitHost`;
  `GITS` não depende da presença de um motor `FILE_TREE`.

### 6.2 Motores planejados

Os itens a seguir fazem parte da visão de produto informada, mas **não devem ser
apresentados como motores implementados ou integrados** até que o código confirme:

- organizador de documentos e arquivos relacionados à programação;
- outros motores que ainda serão definidos.

Novos motores devem ser adicionados por uma integração explícita com o núcleo,
não por referências ocultas à janela principal ou a outro motor.

## 7. O que existe hoje no núcleo

O ponto de entrada é `main.py`. A camada da interface está em
`_NUCLEO_/APP/`.

- `Main_window/`: construção da janela principal e mixins que separam
  responsabilidades de projeto, abas, busca, terminal/depuração, atalhos e
  layout.
- `FILE_TREE/`: árvore de arquivos permanente, integrada por `FileTreeHost`.
- `Boas_Vindas/`: picker, abertura e criação de projetos e fluxos iniciais.
- `Atualizar/`: verificação de atualizações e apresentação de uma atualização
  disponível.
- `tab_widget.py`: hospedagem e gerenciamento das abas do editor.
- `terminal_tab_widget.py`: hospedagem das abas e painéis associados ao
  terminal.
- `barra_aba_topo.py`, `barra_buscas.py` e `barra_lateral_direita.py`: áreas de
  interface e comandos em torno dos motores.
- `navegador_abas.py`, `zona_drop_split.py` e `janela_flutuante.py`: navegação,
  divisão e destacamento de abas.
- `painel_menu_hen.py`: painel de comandos da IDE.
- `GerenciadorAbas_AutoSalve.py`: coordenação de salvamento automático e sessão
  das abas.
- `motor_loader.py` e `perfis_motores.json`: catálogo dos motores, perfis de boot,
  validação de dependências, importação sob demanda e estados explícitos.
- `*_host_adapter.py`: adaptadores da composição entre contratos e serviços da
  janela principal, incluindo editor, ambiente Python, executável, venv
  compartilhada, Git, busca e terminais.
- `contratos.py`: protocolos de capacidades e resultados explícitos de
  indisponibilidade.

O carregador cobre os motores listados no catálogo. Há ainda integrações internas
e recursos opcionais que precisam de validação no boot normal; o catálogo não
promete que qualquer combinação arbitrária seja compatível.

## 8. Contratos: o que existe e o que falta

Existe uma base de contratos em `_NUCLEO_/contratos.py`:

- `EditorHost` descreve alguns serviços que o editor pode pedir ao núcleo:
  caminho do projeto, abrir arquivo, executar, depurar, consultar usos e mostrar
  status;
- `EnvironmentHost` fornece projeto, tema, seleção de Python, abertura de
  arquivos e logs opcionais. A detecção de interpretadores e a instalação de
  pacotes do projeto não dependem de TERMINAIS ou VENV_HEN;
- `ExecutableHost` fornece projeto, tema, status, execução de processos de build,
  consulta opcional da venv compartilhada e operações Git autenticadas sem
  entregar o token ao motor EXECUTAVEL;
- `SharedVenvHost` fornece caminhos e estado da venv compartilhada, tema e status;
- `CapabilityUnavailable` representa uma capacidade que não está disponível;
- `MotorDesativado`, `MotorAusente`, `MotorFalhou` e
  `MotorDependenciaIndisponivel` diferenciam causas de indisponibilidade;
- `FileTreeHost` separa a árvore dos widgets da MainWindow;
- `IntelligenceHost` separa o motor de IA dos motores opcionais e da MainWindow;
- `LegacyMainWindowEditorHost` adapta a API atual da `MainWindow` ao protocolo
  inicial do editor;
- os adaptadores Environment, Executable e SharedVenv conectam esses motores
  sem que eles consultem a MainWindow ou widgets irmãos diretamente;
- `MotorLoader` controla dez motores opcionais, os perfis `normal`, `full` e os perfis de
  validação por combinação, dependências obrigatórias e capacidades opcionais.

Isso não comprova que todos os motores sejam totalmente independentes. Permanecem
por fazer:

1. validar no desktop os fluxos de IA isolada e IA com editor e seus ciclos de vida de
   threads, timers, sinais e processos;
2. executar os testes de janela em ambiente com PySide6, incluindo Windows;
3. auditar as integrações internas dos motores que ainda não usam contratos;
4. ampliar as combinações de motores somente depois de validar suas dependências.

Até isso estar concluído, não declarar que os motores são totalmente
independentes nem que o núcleo funciona com qualquer combinação.

## 9. Os três ambientes Python

Estes ambientes têm funções diferentes e não podem ser confundidos:

1. **Venv de desenvolvimento da IDE**: executa a própria hen IDE e suas
   dependências.
2. **Venv do projeto do usuário**: executa o código que o usuário escreve e
   contém as dependências daquele projeto. O botão Run deve usar este
   interpretador.
3. **Venv compartilhada da hen**: fornece pacotes auxiliares de runtime usados
   pela própria IDE e é administrada pelo motor `_VENV_HEN_`.

Não usar a venv de desenvolvimento da IDE para executar código do usuário. Não
instalar dependências da IDE na venv do projeto do usuário por conveniência.

## 10. Regras para futuras mudanças

- A hen IDE é desktop: não propor migração para web ou mobile.
- Antes de editar, conferir o código e os documentos atuais; não tratar
  informações históricas como estado presente sem verificação.
- Não afirmar que um motor, arquivo, recurso ou teste existe sem confirmar.
  Marcar como **[INFORMAÇÃO NÃO CONFIRMADA]** aquilo que não estiver comprovado.
- Não implementar nada além do pedido explícito; perguntar se uma decisão
  arquitetural ambígua puder causar retrabalho.
- Preservar funcionalidades existentes. Evitar renomeações e refatorações fora
  do escopo.
- Não introduzir um barramento universal ou camadas genéricas sem necessidade
  demonstrada.
- Não esconder falhas de import, inicialização, execução ou encerramento.
- Conferir os ciclos de vida de threads e processos antes de descarregar um
  motor.
- Ao entregar mudanças em código, mostrar apenas os trechos relevantes de antes
  e depois, não despejar arquivos inteiros.
- Não dizer que a IDE está funcionando só porque a análise estática passou.
  Relatar exatamente o que foi e o que não foi validado; a inicialização gráfica
  no Windows precisa de validação própria.

## 11. Fatos, recomendações e lacunas

Para evitar confusão entre decisão e implementação:

- **Fato observado:** os motores listados na seção 6.1 têm diretórios na árvore
  atual.
- **Fato observado:** perfis de boot e catálogo de dez motores opcionais estão
  implementados, incluindo IA independente, HenTree, ambiente Python,
  executável e venv compartilhada, além de estados explícitos. A árvore é
  componente permanente separado do catálogo.
- **Objetivo informado:** escolher combinações de motores e testá-los isolada e
  progressivamente.
- **Recomendação:** começar com seleção de motores na inicialização e só depois
  considerar descarregamento em tempo de execução.
- **Fato observado:** a File Tree é componente permanente do núcleo; seleções e
  perfis legados que ainda contenham `FILE_TREE` ignoram essa chave.
- **Lacuna:** PySide6 não está instalado neste ambiente; testes de janela foram
  ignorados e os três novos fluxos visuais precisam de validação desktop.
- **Lacuna:** a independência completa e a validação Windows dos ciclos de vida
  ainda não foram confirmadas.
- **Lacuna:** a IA está integrada ao carregador e aos painéis, mas a interface
  ainda precisa de validação no desktop Windows.
- **Lacuna:** este documento não comprova validação completa da interface no
  Windows.
