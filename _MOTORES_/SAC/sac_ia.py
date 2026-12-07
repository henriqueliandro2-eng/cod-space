# _MOTORES_/SAC/sac_ia.py
"""
Módulo centralizado de chamadas à IA para o SAC.

Todos os sub-módulos que precisam de IA importam daqui.
Nunca duplicar lógica de chamada em sac_documentador ou sac_gerador_docstrings.

Ordem de tentativa:
    1. Provedores configurados para o papel "sac" em ias_provedores.json
       (na ordem definida pelo usuário; tipo "interna" = Ollama, demais = rede)
    2. Ollama local em localhost:11434 como fallback de emergência
    3. None — sem IA disponível

Cada provedor tem: id, nome, tipo, base_url, modelo, chave
    tipo == "interna"  →  _chamar_ollama()  (protocolo Ollama ndjson)
    tipo == qualquer   →  _chamar_rede()    (API compatível com OpenAI)

Para configurar os provedores do papel "sac":
    Painel IA → ⚙ Configurações → aba "IAs" → atribuir ao papel "SAC"
"""

from LOG_.log import log
import json as _json
import os as _os
import time as _time
from pathlib import Path as _Path

# ── Sistema de prompts externalizáveis (IMP-A) ────────────────────────────────

_PROMPTS_CACHE: dict | None = None
_PROMPTS_TS:    float       = 0.0
_PROMPTS_TTL:   float       = 60.0   # segundos de cache em memória


def _caminho_prompts() -> _Path:
    """Usa sac/ como destino e mantém leitura dos caminhos legados."""
    from CONFIGURA_ import PASTA_APPDATA, PASTA_SAC
    from COMPARTILHADO_.APPDATA import appdata

    raiz = _Path(PASTA_APPDATA)
    destino = _Path(PASTA_SAC) / "sac_prompts.json"
    legados = (
        raiz / "sac_prompts.json",
        raiz / "nucleo_prompts.json",
        raiz.parent / "hen" / "sac_prompts.json",
        raiz.parent / "hen" / "nucleo_prompts.json",
    )
    caminho = appdata.caminho_leitura(
        str(destino), *(str(item) for item in legados), validar_json=True
    )
    return _Path(caminho)


def _prompts_padrao() -> dict:
    """Estrutura padrão completa de sac_prompts.json."""
    return {
        "docstring": {
            "_descricao": "Prompts usados para gerar docstrings em funções e classes",
            "funcao": (
                "Escreva UMA linha de docstring para a função Python abaixo. "
                "Diga o que ela FAZ, em português, sem markdown, sem aspas, sem ponto final.\n\n"
                "Função:\n{codigo}"
            ),
            "classe": (
                "Escreva UMA linha de docstring para a classe Python abaixo. "
                "Diga o que ela representa, em português, sem markdown, sem aspas, sem ponto final.\n\n"
                "Classe:\n{codigo}"
            ),
        },
        "documentador": {
            "_descricao": "Prompts usados pelo SAC para gerar documentação das pastas do projeto",
            "doc_pasta": (
                "Pasta do projeto Python: `{pasta}`\n\nArquivos:\n{arquivos}\n\n"
                "Responda EXATAMENTE neste formato, sem texto extra antes ou depois:\n\n"
                "OBJETIVO\n2 a 3 frases técnicas em português descrevendo o que esta pasta faz no projeto.\n\n"
                "RESPONSABILIDADES\n- responsabilidade principal 1\n- responsabilidade principal 2\n- responsabilidade principal 3\n\n"
                "FLUXO INTERNO\nDescreva em 3 a 5 linhas como os arquivos desta pasta se relacionam entre si.\n\n"
                "REGRAS\n- regra ou restrição importante desta pasta 1\n- regra ou restrição importante desta pasta 2\n\n"
                "OBSERVAÇÕES\n- detalhe técnico não óbvio 1\n\n"
                "Regras: sem markdown extra, sem cabeçalhos extras, sem blocos de código."
            ),
            "resumo_projeto": (
                "Projeto Python chamado `{nome}`.\n\nEstrutura de módulos:\n{estrutura}\n\n"
                "Escreva um resumo técnico em português: o que é o projeto, quais tecnologias usa, "
                "qual é sua estrutura principal e qual é o estado atual. Máximo 4 parágrafos. Sem markdown excessivo."
            ),
            "readme_github": (
                "Projeto chamado `{nome}`.\n\n"
                "Módulos e arquivos reais do projeto:\n{estrutura}\n\n"
                "Tecnologias detectadas: {tecnologias}\n\n"
                "REGRAS OBRIGATÓRIAS:\n"
                "• Use APENAS os arquivos e módulos listados acima. Não invente nomes.\n"
                "• Se tecnologias = 'não detectadas', escreva apenas a linguagem principal.\n"
                "• Exemplos de código devem usar somente arquivos que existem na lista acima.\n\n"
                "Gere um README.md completo para o GitHub, em português, com EXATAMENTE estas seções:\n"
                "1. Título e descrição em 2 frases claras\n"
                "2. ## Funcionalidades — bullets do que o projeto realmente faz\n"
                "3. ## Tecnologias — somente o que foi detectado\n"
                "4. ## Como instalar — passos numerados com comandos shell\n"
                "5. ## Como usar — exemplo usando arquivos que existem na lista\n"
                "6. ## Estrutura — tabela com os módulos listados acima\n"
                "PROIBIDO: não adicione seções além dessas 6. Não inclua ## Documentação, "
                "## Contribuindo, ## Licença, ## Referências nem qualquer link para arquivos "
                "internos (.hen, _dados_, sac). Apenas markdown real (##, **, `, ```bash)."
            ),
            "doc_site": (
                "Projeto chamado `{nome}`.\n\n"
                "Módulos documentados (use APENAS estes, não invente outros):\n{modulos_com_descricao}\n\n"
                "Gere a estrutura de um site de documentação, em português. "
                "Siga exatamente este formato:\n\n"
                "PÁGINA PRINCIPAL\n"
                "Título: [título do site]\n"
                "Subtítulo: [frase curta que resume o projeto]\n"
                "Descrição: [parágrafo de apresentação]\n\n"
                "ABAS SUGERIDAS\n"
                "[Nome da aba] — [o que aparece nesta aba]\n"
                "(uma linha por aba; agrupe módulos pequenos relacionados)\n\n"
                "CONTEÚDO POR ABA\n"
                "[Nome da aba]\n"
                "• [item de conteúdo]\n"
                "• [item de conteúdo]\n"
                "(repita para cada aba)\n\n"
                "Sem markdown. Sem cabeçalhos extras. "
                "Formato limpo e consistente para ser processado por outra IA."
            ),
        },
        "performance": {
            "_descricao": "Prompt para atualizar o _DOC_PERFORMANCE.txt do projeto",
            "atualizar": (
                "Projeto: `{nome}`\n\n"
                "Documento de performance atual (últimas entradas):\n"
                "{doc_atual}\n\n"
                "Notas do usuário desta sessão:\n"
                "{notas}\n\n"
                "TAREFA: Com base exclusivamente nas notas acima, atualize o _DOC_PERFORMANCE.txt.\n\n"
                "REGRAS OBRIGATÓRIAS:\n"
                "• Se não houver bug, freeze, crash, travamento ou otimização nas notas: "
                "responda apenas 'SEM_ALTERACAO'.\n"
                "• Nunca invente ANTES/DEPOIS — só registre código real mencionado nas notas.\n"
                "• Numeração de fixes contínua entre sessões (não reinicia do 1).\n"
                "• Atualize as seções VIVAS (ESTADO ATUAL DOS SUBSISTEMAS, PRÓXIMAS ÁREAS, "
                "REGRAS ESPECÍFICAS, ÍNDICE DE SESSÕES).\n"
                "• Adicione a nova SESSÃO ao final do documento existente.\n"
                "• Se o documento atual estiver vazio, crie do zero usando o esqueleto abaixo.\n\n"
                "ESQUELETO OBRIGATÓRIO:\n"
                "# 📁 _DOC_PERFORMANCE.txt\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                "  {nome} — LOG DE PERFORMANCE\n"
                "  Última atualização: AAAA-MM-DD (Sessão N — Título)\n"
                "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                "ESTADO ATUAL DOS SUBSISTEMAS\n"
                "─────────────────────────────\n"
                "SUBSISTEMA                  STATUS    DETALHE\n"
                "──────────────────────────  ────────  ──────────────────────────────────────\n"
                "[nome do subsistema]        ✅ OK     [detalhe]\n\n"
                "PRÓXIMAS ÁREAS A INVESTIGAR\n"
                "────────────────────────────\n"
                "ALTA PRIORIDADE:\n"
                "  • [item]\n"
                "INVESTIGAR:\n"
                "  • [item]\n\n"
                "REGRAS ESPECÍFICAS DE PERFORMANCE\n"
                "───────────────────────────────────\n"
                "P-01  [regra aprendida neste projeto]\n\n"
                "ÍNDICE DE SESSÕES\n"
                "─────────────────\n"
                "Sessão N (fixes 1-N): [tema geral]\n\n"
                "================================================================================\n"
                "SESSÃO N — [TÍTULO] (AAAA-MM-DD)\n"
                "================================================================================\n\n"
                "N. [arquivo modificado]  —  [TÍTULO DA MUDANÇA]\n"
                "─────────────────────────────────────────────────────────────────────────────\n"
                "PROBLEMA: [descrição]\n"
                "SOLUÇÃO:\n"
                "  ANTES:\n"
                "      [trecho de código real — nunca inventar]\n"
                "  DEPOIS:\n"
                "      [trecho de código real — nunca inventar]\n\n"
                "ARQUIVOS MODIFICADOS — SESSÃO N\n"
                "─────────────────────────────────\n"
                "[lista de caminhos]\n"
            ),
        },
    }


def _carregar_prompts() -> dict:
    """
    Lê sac_prompts.json de AppData com cache de 60 s.
    Cria o arquivo com o padrão se não existir.
    """
    global _PROMPTS_CACHE, _PROMPTS_TS
    agora = _time.time()
    if _PROMPTS_CACHE is not None and (agora - _PROMPTS_TS) < _PROMPTS_TTL:
        return _PROMPTS_CACHE

    caminho = _caminho_prompts()
    padrao  = _prompts_padrao()

    if not caminho.exists():
        try:
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_text(
                _json.dumps(padrao, ensure_ascii=False, indent=4),
                encoding="utf-8",
            )
            log.ok("sac_ia.py", "_carregar_prompts",
                   f"sac_prompts.json criado em {caminho}")
        except Exception as exc:
            log.erro("sac_ia.py", "_carregar_prompts",
                     f"Não foi possível criar {caminho}: {exc}")
        _PROMPTS_CACHE = padrao
        _PROMPTS_TS    = agora
        return padrao

    try:
        data = _json.loads(caminho.read_text(encoding="utf-8"))
        _PROMPTS_CACHE = data
        _PROMPTS_TS    = agora
        return data
    except Exception as exc:
        log.erro("sac_ia.py", "_carregar_prompts",
                 f"Erro ao ler {caminho}: {exc} — usando padrão")
        _PROMPTS_CACHE = padrao
        _PROMPTS_TS    = agora
        return padrao


def obter_prompt(secao: str, chave: str) -> str:
    """
    Retorna o prompt editável da seção/chave do sac_prompts.json.
    Chaves que começam com _ são ignoradas (são metadados de descrição).
    Fallback: template padrão hardcoded se a chave não existir no JSON.
    """
    if chave.startswith("_"):
        return ""
    try:
        return _carregar_prompts()[secao][chave]
    except (KeyError, TypeError):
        pass
    try:
        return _prompts_padrao()[secao][chave]
    except (KeyError, TypeError):
        log.aviso("sac_ia.py", "obter_prompt",
                  f"Prompt não encontrado: {secao}.{chave}")
        return ""


# ── Interface pública ─────────────────────────────────────────────────────────

def chamar_ia(
    prompt: str,
    max_tokens: int = 200,
    system_prompt: str | None = None,
    *,
    host=None,
) -> str | None:
    """
    Chama a IA disponível e retorna a resposta como string.

    Itera os provedores configurados para o papel "sac" na ordem definida
    pelo usuário (ias_provedores.json). Para cada provedor:
        tipo "interna" → Ollama local
        qualquer outro → API compatível com OpenAI (OpenRouter, ChatGPT, etc.)

    Se nenhum provedor estiver configurado para "sac", tenta Ollama em
    localhost:11434 como fallback de emergência.

    Args:
        prompt:        Mensagem enviada à IA.
        max_tokens:    Limite de tokens na resposta (padrão: 200).
        system_prompt: Instrução de sistema opcional.

    Returns:
        Texto da resposta ou None se nenhuma IA estiver disponível.
    """
    if host is None:
        return None
    from _NUCLEO_.contratos import CapabilityUnavailable
    provedores = host.obter_provedores_ia()
    if isinstance(provedores, CapabilityUnavailable):
        log.aviso("sac_ia.py", "chamar_ia", provedores.message)
        return None
    lista = list(provedores)

    # Itera provedores configurados para o papel "sac" em ordem
    for prov in lista:
        tipo = prov.get("tipo", "rede")
        nome = prov.get("nome", tipo)

        if tipo == "interna":
            resposta = _chamar_ollama(prov, prompt, max_tokens, system_prompt)
        else:
            resposta = _chamar_rede(prov, prompt, max_tokens, system_prompt)

        if resposta:

            return resposta

        log.aviso("sac_ia.py", "chamar_ia",
                  f"Provedor '{nome}' falhou — tentando próximo")

    # Fallback de emergência: Ollama local sem provedor configurado
    if not lista:
        log.aviso(
            "sac_ia.py", "chamar_ia",
            "Nenhum provedor configurado para 'sac' — "
            "tentando Ollama em localhost:11434"
        )

        return _chamar_ollama(

            {"base_url": "http://localhost:11434", "modelo": "llama3", "nome": "Ollama (emergência)"},
            prompt, max_tokens, system_prompt,
        )

    log.erro("sac_ia.py", "chamar_ia", "Todos os provedores falharam — retornando None")

    return None

# ── Implementações internas ───────────────────────────────────────────────────

def _chamar_ollama( prov: dict, prompt: str, max_tokens: int, system_prompt: str | None, ) -> str | None:
    """Chama IA local via Ollama (protocolo ndjson)."""
    base   = (prov.get("base_url") or "http://localhost:11434").rstrip("/")
    modelo = prov.get("modelo") or "llama3"
    nome   = prov.get("nome", "Ollama")

    try:
        import requests
        mensagens: list[dict] = []
        if system_prompt:
            mensagens.append({"role": "system", "content": system_prompt})
        mensagens.append({"role": "user", "content": prompt})

        r = requests.post(
            f"{base}/api/chat",
            json={
                "model":    modelo,
                "messages": mensagens,
                "stream":   False,
                "options":  {"num_predict": max_tokens},
            },
            timeout=30,
        )
        r.raise_for_status()
        import re as _re_ollama
        resposta = r.json().get("message", {}).get("content", "").strip()
        # strip de chain-of-thought de modelos de raciocínio (DeepSeek-R1, QwQ, etc.)
        resposta = _re_ollama.sub(r"<think>.*?</think>", "", resposta, flags=_re_ollama.DOTALL).strip()

        if resposta:
            log.ok("sac_ia.py", "_chamar_ollama",
                   f"'{nome}' respondeu ({len(resposta)} chars)")

        return resposta or None

    except Exception as e:
        log.erro("sac_ia.py", "_chamar_ollama", f"'{nome}' falhou: {e}")

        return None

def _chamar_rede( prov: dict, prompt: str, max_tokens: int, system_prompt: str | None, ) -> str | None:
    """Chama qualquer API compatível com OpenAI (OpenRouter, ChatGPT, Groq, etc.)."""
    import re as _re
    base_url = (prov.get("base_url") or "").strip().rstrip("/")
    # garante protocolo — sem https:// o httpx constrói URL errada
    if base_url and not base_url.startswith("http"):
        base_url = "https://" + base_url
    # remove /chat/completions do final se o usuário colou a URL completa
    base_url = _re.sub(r"/chat/completions$", "", base_url).rstrip("/")

    nome   = prov.get("nome", "rede")
    modelo = prov.get("modelo") or "openai/gpt-4o-mini"
    chave  = prov.get("chave") or prov.get("chave_rede") or ""

    if not base_url:
        log.aviso("sac_ia.py", "_chamar_rede",
                  f"'{nome}': URL não configurada")

        return None

    if not chave:
        log.aviso("sac_ia.py", "_chamar_rede",
                  f"'{nome}': chave de API não configurada")

        return None

    try:
        from openai import OpenAI
        mensagens: list[dict] = []
        if system_prompt:
            mensagens.append({"role": "system", "content": system_prompt})
        mensagens.append({"role": "user", "content": prompt})

        client = OpenAI(base_url=base_url, api_key=chave)
        resp   = client.chat.completions.create(
            model=modelo,
            messages=mensagens,
            max_tokens=max_tokens,
            temperature=0.4,
        )
        resposta = (resp.choices[0].message.content or "").strip()
        # strip de chain-of-thought de modelos de raciocínio (DeepSeek-R1, QwQ, etc.)
        resposta = _re.sub(r"<think>.*?</think>", "", resposta, flags=_re.DOTALL).strip()

        if resposta:
            log.ok("sac_ia.py", "_chamar_rede",
                   f"'{nome}' respondeu ({len(resposta)} chars)")

        return resposta or None

    except Exception as e:
        log.erro("sac_ia.py", "_chamar_rede", f"'{nome}' falhou: {e}")

        return None
