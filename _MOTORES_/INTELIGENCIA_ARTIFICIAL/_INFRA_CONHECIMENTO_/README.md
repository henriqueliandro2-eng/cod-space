# hen-ia — visão geral para a IA

hen-ia é uma aplicação desktop Python desenvolvida com PySide6.
Ela roda no Windows e não é uma aplicação web, mobile ou de navegador.

## Decisão de produto atual: AI-first
O núcleo do produto é a IA trabalhando sobre um projeto aberto:
chat, contexto, memória persistente, agentes, ferramentas, orquestração,
provedores, histórico, artefatos, permissões e rastreabilidade.

Editor, árvore de arquivos e terminais são superfícies auxiliares para a IA e
para a conferência do usuário. A descrição abaixo não deve ser interpretada
como promessa de uma IDE tradicional. Autocomplete, gutter, syntax
highlighting e terminal como produto principal estão fora do foco confirmado.

## O que ela faz
- Abre um projeto local e oferece contexto para o painel de IA
- Mantém memória, histórico e artefatos por projeto em `.hen/`
- Permite que a IA leia, analise e proponha alterações com rastreabilidade
- Oferece editor, árvores e processos apenas como apoio operacional
- [INFORMAÇÃO NÃO CONFIRMADA] A existência de um `_NUCLEO_` funcional não foi
  confirmada nesta cópia; não tratá-lo como requisito atual

## Fluxo de trabalho típico
1. Usuário abre ou cria um projeto
2. A aplicação carrega o contexto disponível e a pasta `.hen/`
3. A IA recebe o contexto do projeto e começa a ajudar
4. O usuário acompanha propostas, ferramentas, artefatos e operações
5. Editor, arquivos e processos são usados quando necessários para conferir
   ou executar o trabalho da IA

## Onde os projetos ficam
- Raiz do projeto: onde o usuário escolheu criar
- Metadados da IDE: `<projeto>/.hen/` (histórico de chat, configurações)
- Ambiente do projeto: `<projeto>\.venv\` quando configurado pelo usuário
- Documentação adicional: somente quando existir e estiver integrada
