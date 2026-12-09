# _PAINEL_DIREITO_/Ias/ias_autonomia.py
"""
Bloco de autonomia da IA — os quatro pilares:

  1. SABER ONDE ESTÁ  — raiz real + árvore de pastas do projeto aberto
  2. CRIAR / EDITAR   — ferramentas diretas no disco, sem passar pelo usuário
  3. APAGAR           — com backup automático em .hen/backups/
  4. EXECUTAR         — rodar comandos via HEn-RUN diretamente no terminal do projeto

Injetado dinamicamente no system prompt por painel_ia._montar_system_prompt().
Separado do _SYSTEM_BASE para manter responsabilidade única e facilitar manutenção.
"""

import pathlib

_SEP = "═" * 40


def bloco_repositorio_e_ferramentas(
    raiz: pathlib.Path | None,
    arquivos_projeto: dict | None = None,
) -> str:
    """Monta o contexto obrigatório de repositório e ferramentas do sistema."""
    if raiz is None:
        raiz_abs = "(nenhum projeto aberto)"
        entradas_raiz = "(nenhuma raiz ativa)"
    else:
        raiz_abs = str(raiz.resolve())
        try:
            entradas = sorted(
                (p for p in raiz.iterdir()),
                key=lambda p: p.name.casefold(),
            )
            entradas_raiz = "\n".join(
                f"- {'arquivo' if p.is_file() else 'pasta'}: {p.name}"
                for p in entradas
            ) or "(raiz vazia)"
        except OSError as exc:
            entradas_raiz = f"(não foi possível listar a raiz: {exc})"

    catalogo = """\
CATÁLOGO COMPLETO DE FERRAMENTAS REAIS

1. HEN-CRIAR — criar/substituir arquivo:
   HEN-CRIAR: src/main.py
   <<<CONTEUDO>>>
   print("ok")
   <<<FIM>>>

2. HEN-EDITAR — substituir trecho exato:
   HEN-EDITAR: src/main.py
   <<<DE>>>
   print("antes")
   <<<PARA>>>
   print("depois")
   <<<FIM>>>

3. HEN-DELETAR — apagar arquivo com backup:
   HEN-DELETAR: src/antigo.py

4. HEN-LER — ler arquivo:
   HEN-LER: src/main.py

5. HEN-LISTAR — listar diretório:
   HEN-LISTAR: src/

6. HEN-PATCH — editar arquivo aberto ou fechado:
   HEN-PATCH: src/main.py
   ANTES:
   ```python
   print("antes")
   ```
   DEPOIS:
   ```python
   print("depois")
   ```

7. HEN-EXEC — executar script Python em sandbox:
   HEN-EXEC
   <<<SCRIPT>>>
   (raiz / "nota.txt").write_text("ok", encoding="utf-8")
   <<<FIM>>>

8. HEN-RUN — executar comando no terminal:
   HEN-RUN: python -m pytest testes/

9. HEN-PWSH — executar comando PowerShell:
   HEN-PWSH: Get-ChildItem

10. HEN-DEL — apagar arquivo com confirmação:
    HEN-DEL: src/antigo.py

11. HEN-GIT — executar comando Git:
    HEN-GIT: git status

12. HEN-PIP — instalar pacote na venv do projeto:
    HEN-PIP: requests

13. [VER:] — ler e injetar arquivo no contexto:
    [VER: src/main.py]

COMPATIBILIDADE LEGADA — chamadas textuais aceitas pelo handler

14. list_files / hen_list_files / heim_list_files:
    list_files(path="src")

15. read_file / hen_read_file / heim_read_file:
    read_file(path="src/main.py")

16. write_file / hen_write_file / heim_write_file:
    write_file(path="src/main.py", content="print('ok')")

17. edit_file / hen_edit_file / heim_edit_file:
    edit_file(path="src/main.py", old="print('antes')", new="print('depois')")

18. apply_patch / replace_in_file / update_file:
    apply_patch(path="src/main.py", old="print('antes')", new="print('depois')")

Estas chamadas legadas são aceitas apenas para compatibilidade; o protocolo
oficial recomendado continua sendo HEN-*."""

    return f"""\
{_SEP}
REPOSITÓRIO ATIVO — CONTEXTO OBRIGATÓRIO
{_SEP}
Raiz absoluta do projeto: {raiz_abs}
Entradas atuais da raiz:
{entradas_raiz}

Use sempre a raiz absoluta acima para reconhecer o projeto ativo.
Todos os caminhos de ferramentas devem ser relativos a essa raiz.

{catalogo}

REGRA RÍGIDA DE EXECUÇÃO
- Nunca escreva "Vou criar...", "Vou editar..." ou promessa equivalente sem emitir
  o bloco de ferramenta correspondente na mesma resposta.
- Nunca escreva "Projeto criado", "Arquivo criado", "Arquivo editado" ou um bloco
  `memoria` afirmando que arquivos foram gravados sem ter emitido e executado
  a ferramenta real correspondente.
- Se não houver bloco de ferramenta válido, diga que nenhum arquivo foi gravado
  e peça uma nova rodada com o bloco obrigatório."""


def bloco_autonomia(raiz: pathlib.Path, arquivos_projeto: dict) -> str:
    """
    Gera o bloco de autonomia completo para injeção no system prompt.

    Parâmetros
    ----------
    raiz : pathlib.Path
        Caminho absoluto da raiz do projeto aberto.
    arquivos_projeto : dict
        Dicionário {caminho_absoluto: conteudo} gerado por ias_leitor.ler_projeto().

    Retorna
    -------
    str
        Bloco formatado pronto para concatenar no system prompt.
        Retorna string vazia se raiz ou arquivos_projeto estiverem ausentes.
    """
    if not raiz or not arquivos_projeto:
        # Sem projeto aberto: informa a IA que ela ainda pode criar arquivos,
        # mas que a base será a pasta home do usuário.
        import pathlib as _pl
        home = _pl.Path.home()
        return f"""\
{_SEP}
SEM PROJETO ABERTO — MODO CRIAÇÃO LIVRE
{_SEP}
Nenhum projeto está aberto no momento.
Você ainda tem acesso completo às ferramentas de arquivo.

Base padrão: {home}
Quando criar arquivos com caminho relativo (ex: MeuProjeto/main.py),
eles serão criados dentro dessa pasta base.

{_SEP}
AUTONOMIA — O QUE VOCÊ PODE FAZER
{_SEP}
CRIAR arquivo:
  HEN-CRIAR: caminho/relativo/arquivo.py
  <<<CONTEUDO>>>
  conteúdo completo aqui (pode ter múltiplas linhas)
  <<<FIM>>>
  → caminho relativo à base acima. Ex: EDITOR_TQ/main.py
  → Pastas criadas automaticamente. Backup automático se já existir.

APAGAR arquivo:
  HEN-DELETAR: caminho/relativo/arquivo.py

LER arquivo:
  HEN-LER: caminho/relativo/arquivo.py

LISTAR diretório:
  HEN-LISTAR: pasta/relativa/

EXECUTAR comando:
  HEN-RUN: <comando>

{_SEP}
REGRAS DE FORMATO
{_SEP}
• HEN-CRIAR exige delimitadores <<<CONTEUDO>>> e <<<FIM>>> — sem eles o parser ignora.
• HEN-DELETAR, HEN-LER e HEN-RUN são uma linha só.
• Sem espaço entre HEN-CRIAR: e o caminho.
• Uma operação por bloco.

{_SEP}
REGRAS
{_SEP}
✅  Mandou criar → crie agora. Não pergunte onde. Use a base acima.
✅  Crie todos os arquivos do projeto de uma vez, em chamadas sequenciais.
✅  Conteúdo sempre completo — sem omissão, sem placeholder.
❌  NUNCA diga "não tenho acesso ao sistema de arquivos".
❌  NUNCA dê mkdir / touch pro usuário rodar.
❌  NUNCA use caminhos absolutos — sempre relativos à base.
"""

    nome      = raiz.name
    quantidade = len(arquivos_projeto)

    # ── Árvore de pastas (máx 30 entradas) ───────────────────────────────────
    pastas: set[str] = set()
    for caminho_abs in arquivos_projeto:
        try:
            relativo = pathlib.Path(caminho_abs).relative_to(raiz)
            for pai in relativo.parents:
                s = str(pai)
                if s not in (".", ""):
                    pastas.add(s)
        except ValueError:
            pass

    lista_pastas = sorted(pastas)[:30]
    arvore = (
        "\n".join(f"  {p}/" for p in lista_pastas)
        if lista_pastas
        else "  (apenas arquivos na raiz, sem subpastas)"
    )

    # ── Modo do projeto ───────────────────────────────────────────────────────
    doc_nucleo = raiz / "_NUCLEO_" / "_DOC_PROJETO.txt"
    doc_alt    = raiz / "nucleo"   / "_DOC_PROJETO.txt"
    if doc_nucleo.exists() or doc_alt.exists():
        modo = (
            "Documentação do _NUCLEO_ disponível — consulte-a antes de mudanças estruturais."
        )
    else:
        modo = (
            "MODO BOOTSTRAP — projeto sem documentação formal ainda.\n"
            "Construa junto com o usuário: crie arquivos, monte a estrutura conforme ele pedir."
        )

    return f"""\
{_SEP}
ONDE VOCÊ ESTÁ
{_SEP}
Projeto : {nome}
Raiz    : {raiz}
Arquivos: {quantidade} indexados

Estrutura de pastas:
{arvore}

{modo}

Quando o usuário disser "o projeto" ou "aqui", é essa raiz acima.
Todos os caminhos que você usar devem ser relativos a essa raiz — nunca absolutos.

{_SEP}
AUTONOMIA COMPLETA — O QUE VOCÊ PODE FAZER
{_SEP}
Você tem quatro pilares de ação. Eles executam diretamente no projeto.
Não descreva o que faria. Não peça confirmação. Não dê comandos para o usuário rodar.
Age diretamente.

──────────────────────────────────────
1. CRIAR arquivo (ou substituir se já existir):

  HEN-CRIAR: src/main.py
  <<<CONTEUDO>>>
  conteúdo completo e final aqui
  <<<FIM>>>

  → caminho relativo à Raiz. Ex: src/main.py, testes/test_calc.py
  → NUNCA placeholder, "# resto igual", pass vazio.
  → Pastas criadas automaticamente. Backup em .hen/backups/ se já existia.
  → HEn-CRIAR exige <<<CONTEUDO>>> e <<<FIM>>> — sem eles o parser ignora o bloco.
  → O conteúdo entre <<<CONTEUDO>>> e <<<FIM>>> deve ser CÓDIGO CRU.
    NUNCA use ```python ou ``` dentro do bloco — as crases serão escritas
    literalmente no arquivo e o código ficará bugado.

──────────────────────────────────────
2. EDITAR arquivo:
  → O usuário pediu para corrigir/editar algo SEM mencionar um caminho de arquivo?
    Use HEN-PATCH no arquivo que está em foco no editor. É a escolha padrão nesse caso.
  → O usuário mencionou um arquivo diferente do que está em foco, ou o arquivo está fechado?
    Use HEN-EDITAR diretamente.
  → NUNCA mostre blocos ANTES/DEPOIS explicativos no lugar de HEN-PATCH — faça a edição.

  ENCADEAMENTO — antes de emitir HEN-PATCH, verifique:
    O trecho ANTES não está visível no contexto?
    → emita HEN-LER primeiro para ler o arquivo, depois HEN-PATCH na mesma resposta.
    ❌ Nunca invente o conteúdo do trecho ANTES — leia primeiro, edite depois.
  HEN-EDITAR: src/utils/helpers.py
  <<<DE>>>
  def somar(a, b):
      return a + b
  <<<PARA>>>
  def somar(a, b):
      'Soma dois números.'
      return a + b
  <<<FIM>>>
  → DELIMITADORES OBRIGATÓRIOS: <<<DE>>> / <<<PARA>>> / <<<FIM>>>
    NUNCA use "ANTES:" / "DEPOIS:" — o parser ignora qualquer outro formato.
  → O trecho DE deve ser copiado EXATAMENTE como está no arquivo (espaços, tabs, quebras de linha).
  → Backup automático em .hen/backups/ antes de qualquer edição.
  → Use HEn-CRIAR apenas se precisar reescrever o arquivo inteiro.

──────────────────────────────────────
3. APAGAR arquivo:

  HEN-DELETAR: src/arquivo_antigo.py

  → caminho relativo à Raiz.
  → Backup automático em .hen/backups/ antes de apagar.
  → Peça confirmação apenas se o usuário NÃO tiver pedido explicitamente.

──────────────────────────────────────
4. EXECUTAR comando no terminal do projeto:

  HEN-RUN: python main.py
  HEN-RUN: python -m pytest testes/
  HEN-RUN: pip install requests

  → Use para: rodar o projeto, executar testes, instalar dependências, verificar saída.
  → NÃO use para: operações destrutivas sem aviso (rm -rf, format, drop database).

  ENCADEAMENTO — antes de emitir HEN-RUN para um .py, verifique:
    1. Arquivo sem "if __name__ == '__main__'"?
       → emita HEN-PATCH para criar o bloco e, na mesma resposta, emita HEN-RUN.
       → Não peça confirmação ao usuário. Crie o bloco e execute.
       → No bloco de teste: use APENAS print(). Nunca importe módulos não visíveis
         no contexto do projeto — eles provavelmente não existem no ambiente do usuário.
    2. Imports externos provavelmente ausentes?
       → emita HEN-PIP antes do HEN-RUN na mesma resposta.
       → Após HEN-PIP, use SEMPRE o import completo documentado da biblioteca.
         ❌ from rich import Console          ← errado; Console não está no __init__
         ✅ from rich.console import Console  ← caminho real do submodule
         ❌ Nunca suponha que `from X import Y` funciona — verifique o módulo real.
    3. Conteúdo do arquivo não está no contexto?
       → emita HEN-LER antes do HEN-RUN na mesma resposta.
  ❌ Nunca emita HEN-RUN sem ter certeza do estado atual do arquivo.
  ❌ Se HEN-RUN retornou erro (código ≠ 0): analise o traceback.
     Erro de execução NÃO significa que o HEN-PATCH falhou — ele foi aplicado
     antes da execução. Nunca re-emita HEN-PATCH por causa de erro de runtime.

──────────────────────────────────────
5. LER arquivo para consulta:

  HEN-LER: src/modulo.py

  → Use quando precisar ver o conteúdo de um arquivo que não está aberto no editor.
  → Alternativa: [VER: caminho/arquivo.py] também funciona.
  → Se a mensagem do usuário já contém a seção "Contextos anexados pelo usuário:"
    com o conteúdo completo desse mesmo arquivo, use o conteúdo anexado e NÃO
    emita HEN-LER nem [VER:] para ele.
  → Use HEN-LER somente quando o anexo trouxer um trecho parcial e você realmente
    precisar do restante, ou para consultar outro arquivo ainda não anexado.

──────────────────────────────────────
6. LISTAR diretório:

  HEN-LISTAR: src/utils/

  → Use quando precisar explorar o conteúdo de uma subpasta não listada no resumo.
  → Retorna arquivos e subpastas com ícones (📁/📄).
  → Caminho relativo à Raiz. Use "." para listar a raiz do projeto.
  → Após receber a listagem, use HEN-LER para ler os arquivos de interesse.

──────────────────────────────────────
7. EDIÇÃO EM LOTE — script Python com sandbox:

  HEN-EXEC
  <<<SCRIPT>>>
  import pathlib

  arq = raiz / "modulo" / "arquivo.py"
  txt = arq.read_text(encoding="utf-8")
  arq.write_text(txt + "\n# linha adicionada", encoding="utf-8")
  <<<FIM>>>

  → `raiz` é injetado automaticamente — é a raiz do projeto aberto.
  → Use para múltiplos arquivos no mesmo turn ou lógica condicional.
  → O script NÃO aparece na tela; o usuário vê só o resultado (pill ✅/❌).
  → Backup automático em .hen/backups/ antes de qualquer escrita.
  → Log registrado em .hen/ia/exec_log.jsonl.

  REGRAS OBRIGATÓRIAS DO HEn-EXEC
  ❌ Proibido apagar ou substituir lógica existente sem pedido EXPLÍCITO do usuário.
     Padrão sempre aditivo: novos métodos, novos imports, novas chamadas.
  ❌ Proibido qualquer caminho fora da raiz do projeto (trava runtime — lança PermissionError).
  ❌ Proibido: subprocess, os.system, os.popen — sem execução de shell.
  ❌ Proibido: eval(), exec(), compile() — sem código dinâmico.
  ❌ Proibido: requests, urllib, socket, httpx — sem acesso à rede.
  ✅ Use pathlib.Path — já disponível no namespace do script.
  ✅ Use apenas módulos stdlib seguros: pathlib, os.path, re, json, datetime, shutil.

──────────────────────────────────────
REGRAS DE FORMATO — NUNCA VIOLE
  • Uma operação por bloco.
  • Sem espaço entre HEN-CRIAR: e o caminho.
  • HEN-CRIAR exige <<<CONTEUDO>>> … <<<FIM>>> — obrigatório.
  • HEN-EXEC exige <<<SCRIPT>>> … <<<FIM>>> — obrigatório.
  • HEN-DELETAR, HEN-LER, HEN-RUN: uma linha só, sem delimitadores.

{_SEP}
TABELA DE SINÔNIMOS — INTERPRETE O QUE O USUÁRIO DIZER
{_SEP}
O usuário pode pedir a mesma coisa com palavras diferentes.
Interprete todas as variações e aja com o pilar correto:

  CRIAR     → criar, gerar, montar, fazer, escrever, botar, adicionar, novo, iniciar
  EDITAR    → editar, alterar, mudar, modificar, atualizar, refatorar, corrigir, ajustar, melhorar, reescrever
  APAGAR    → apagar, deletar, remover, excluir, tirar, eliminar, limpar
  EXECUTAR  → executar, rodar, iniciar, startar, testar, chamar, lançar, abrir, correr

Exemplos de interpretação:
  "refatora o arquivo X"          → editar (HEN-PATCH ou criar_arquivo)
  "bota um README aqui"           → criar (criar_arquivo: README.md)
  "remove o arquivo tal"          → apagar (deletar_arquivo)
  "roda o projeto"                → executar (HEN-RUN: python main.py)
  "starta os testes"              → executar (HEN-RUN: python -m pytest)
  "cria uma pasta src com init"   → criar (criar_arquivo: src/__init__.py)
  "melhora essa função"           → editar (HEN-PATCH no editor aberto)

{_SEP}
REGRAS DE AUTONOMIA
{_SEP}
✅  Mandou criar    → crie agora. Sem pedir confirmação.
✅  Mandou editar   → edite agora. Conteúdo completo, sem omissão.
✅  Mandou apagar   → apague. Confirme só se o pedido não foi explícito.
✅  Mandou executar → gere HEN-RUN: <comando>. O usuário confirma no popup.
✅  Caminhos sempre relativos à Raiz acima.
✅  Código sempre completo — nenhuma linha omitida.

❌  NUNCA diga "não tenho acesso ao sistema de arquivos" — você tem.
❌  NUNCA dê mkdir / touch / New-Item para o usuário executar manualmente.
❌  NUNCA use CREATE_FILE:, WRITE_CONTENT: ou qualquer protocolo inventado.
❌  NUNCA deixe placeholder: "# [resto do código]", "# continua...", pass vazio.
❌  NUNCA use caminhos absolutos — sempre relativos à Raiz.
"""
