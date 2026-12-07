# 📁 _PAINEL_DIREITO_/Ias/ias_hen.py
"""
Gerenciador da pasta .hen/ — modelo mental persistente do projeto.

Estrutura (N-04):
    <raiz>/.hen/
        nucleo/PROJETO.md      ← gerado pelo Núcleo; lido no system prompt
        nucleo/_DIARIO.txt     ← diário do usuário; lido no system prompt
        ia/
            memoria.json       ← histórico de sessões (arquivos IA internos)
            historico.json     ← o que a IA modificou/criou
            dependencias.json  ← grafo AST atualizado automaticamente

A IA pode atualizar memória e histórico via blocos especiais na resposta:

    ```memoria
    Resumo: breve estado atual do projeto
    Feito: o que foi concluído
    Pendente: o que falta
    Decisao: decisão de arquitetura tomada
    ```

    ```historico
    Criou: ias_ast_scanner.py — scanner AST real
    Modificou: ias_leitor.py — troca regex por AST
    ```
"""

import json
import re
from LOG_.log import log
from datetime import datetime
from pathlib import Path
from typing import Optional
# ─────────────────────────────────────────────────────────────────────────────
# Constantes
# ─────────────────────────────────────────────────────────────────────────────

_PASTA_hen    = ".hen"
_SUBPASTA_IA    = "ia"          # N-04: subpasta para arquivos internos da IA
_PROJETO_MD     = "nucleo/PROJETO.md"
_DEPS_JSON      = "dependencias.json"
_MEMORIA_JSON   = "memoria.json"
_HISTORICO_JSON = "historico.json"

_MAX_ENTRADAS_MEMORIA   = 50
_MAX_ENTRADAS_HISTORICO = 100
_MAX_CHARS_RESUMO       = 2000

_RE_MEMORIA   = re.compile(r"```memoria\s*\n(.*?)```",   re.DOTALL | re.IGNORECASE)
_RE_HISTORICO = re.compile(r"```historico\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)

# ─────────────────────────────────────────────────────────────────────────────
# Classe principal
# ─────────────────────────────────────────────────────────────────────────────

class henManager:
    """
    Gerencia a pasta .hen/ do projeto.
    Um único objeto é criado na MainWindow e reutilizado.
    """

    def __init__(self):
        self._raiz:    Optional[Path] = None
        self._pasta:   Optional[Path] = None   # .hen/
        self._pasta_ia: Optional[Path] = None  # .hen/ia/ (arquivos internos IA)
        self._mem:     dict = _mem_vazia()
        self._hist:    list = []

    # ── Ciclo de vida ─────────────────────────────────────────────────────────

    # ⚠️  except genérico vazio
    def carregar(self, raiz: Path):
        """Inicializa ou carrega a pasta .hen/ para o projeto em raiz (N-04)."""
        self._raiz     = raiz
        self._pasta    = raiz / _PASTA_hen
        self._pasta_ia = self._pasta / _SUBPASTA_IA
        self._pasta.mkdir(exist_ok=True)
        self._pasta_ia.mkdir(exist_ok=True)

        # Migração 1 (legado pré-N-04): .hen_memoria.json → .hen/ia/memoria.json
        legado_raiz = raiz / ".hen_memoria.json"
        if legado_raiz.exists() and not (self._pasta_ia / _MEMORIA_JSON).exists():
            try:
                dados = json.loads(legado_raiz.read_text(encoding="utf-8"))
                self._mem = dados
                self._salvar_json(_MEMORIA_JSON, self._mem)
                legado_raiz.rename(raiz / ".hen_memoria.json.bak")
            except Exception as exc:
                log.erro("ias_hen.py", "carregar", str(exc))

        # Migração 2 (N-04): arquivos em .hen/ raiz → .hen/ia/
        for _nome in (_MEMORIA_JSON, _HISTORICO_JSON, _DEPS_JSON):
            _antigo = self._pasta / _nome
            _novo   = self._pasta_ia / _nome
            if _antigo.exists() and not _novo.exists():
                try:
                    _antigo.rename(_novo)
                except Exception as exc:
                    log.erro("ias_hen.py", "carregar", str(exc))

        # Migração 3 (N-04 fix): .hen/chat_historico.json → .hen/ia/chat_historico.json
        _antigo_chat = self._pasta / "chat_historico.json"
        _novo_chat   = self._pasta_ia / "chat_historico.json"
        if _antigo_chat.exists() and not _novo_chat.exists():
            try:
                _antigo_chat.rename(_novo_chat)
            except Exception as exc:
                log.erro("ias_hen.py", "carregar", str(exc))

        self._mem  = self._ler_json(_MEMORIA_JSON, _mem_vazia())
        self._hist = self._ler_json(_HISTORICO_JSON, [])

        # resumo.md removido: a IA lê PROJETO.md e _DIARIO.txt gerados pelo Núcleo.

    # ── Leitura para o system prompt ─────────────────────────────────────────

    def para_system_prompt(self) -> str:
        """
        Monta o bloco de contexto persistente que vai no system prompt.
        Inclui: resumo.md (manual) + memória de sessões + últimas 5 ações.
        """
        partes = []

        # 1a. PROJETO.md — gerado pelo Núcleo
        projeto_md = self._ler_projeto_md()
        if projeto_md:
            partes.append(projeto_md)

        # 1b. _DIARIO.txt — diário do usuário
        diario = self._ler_diario()
        if diario:
            partes.append(diario)

        # 2. Memória de sessões anteriores
        mem_txt = self._memoria_para_txt()
        if mem_txt:
            partes.append(mem_txt)

        # 3. Últimas ações (histórico compacto)
        hist_txt = self._historico_para_txt(n=5)
        if hist_txt:
            partes.append(hist_txt)

        return "\n\n".join(partes)

    # ── Atualização automática a partir da resposta da IA ────────────────────

    def processar_resposta(self, resposta: str) -> tuple[bool, bool]:
        """
        Detecta blocos ```memoria``` e ```historico``` na resposta da IA.
        Retorna (atualizou_memoria, atualizou_historico).
        """
        mem_ok  = self._processar_bloco_memoria(resposta)
        hist_ok = self._processar_bloco_historico(resposta)

        return mem_ok, hist_ok

    # ── Atualização do grafo de dependências ─────────────────────────────────

    def salvar_deps(self, deps_dict: dict):
        """Salva o grafo de dependências gerado pelo AST scanner."""
        self._salvar_json(_DEPS_JSON, deps_dict)

    def ler_deps(self) -> dict:
        return self._ler_json(_DEPS_JSON, {})

    # ── Métricas ─────────────────────────────────────────────────────────────

    def n_entradas_memoria(self) -> int:
        return len(self._mem.get("historico", []))

    def n_acoes_historico(self) -> int:
        return len(self._hist)

    def tem_dados(self) -> bool:
        return bool(

            self._mem.get("resumo") or
            self._mem.get("historico") or
            self._hist
        )

    def resumo_memoria(self) -> str:
        return self._mem.get("resumo", "")

    def limpar_memoria(self):
        self._mem = _mem_vazia()
        self._salvar_json(_MEMORIA_JSON, self._mem)

    def limpar_historico(self):
        self._hist = []
        self._salvar_json(_HISTORICO_JSON, self._hist)

    def pasta(self) -> Optional[Path]:
        return self._pasta

    def pasta_ia(self) -> Optional[Path]:
        """Retorna .hen/ia/ — usado por IMP-06 (FAISS) e outros arquivos internos."""
        return self._pasta_ia

    # ── Internos: leitura ────────────────────────────────────────────────────

    def _ler_projeto_md(self) -> str:
        """Lê .hen/nucleo/PROJETO.md gerado pelo Núcleo."""
        if not self._pasta:

            return ""

        path = self._pasta / _PROJETO_MD
        if not path.exists():

            return ""

        try:
            txt = path.read_text(encoding="utf-8").strip()

            return txt if len(txt) > 40 else ""

        except Exception:

            return ""

    def _ler_diario(self) -> str:
        """Lê .hen/nucleo/_DIARIO.txt — diário do usuário."""
        if not self._pasta:

            return ""

        path = self._pasta / "nucleo" / "_DIARIO.txt"
        if not path.exists():

            return ""

        try:
            txt = path.read_text(encoding="utf-8").strip()

            return txt if len(txt) > 10 else ""

        except Exception:

            return ""

    def _memoria_para_txt(self) -> str:
        if not self._mem.get("resumo") and not self._mem.get("historico"):

            return ""

        linhas = ["## Memória (sessões anteriores)"]
        if self._mem.get("resumo"):
            linhas.append(f"**Estado:** {self._mem['resumo'][:_MAX_CHARS_RESUMO]}")
        recentes = self._mem.get("historico", [])[-10:]
        if recentes:
            linhas.append("**Histórico:**")
            for e in recentes:
                linhas.append(f"  [{e.get('data','')}] [{e.get('tipo','')}] {e.get('texto','')}")
        linhas.append(
            "\n*Atualize com um bloco ```memoria\\nResumo: ...\\nFeito: ...\\n```*"
        )

        return "\n".join(linhas)

    def _historico_para_txt(self, n: int = 5) -> str:
        if not self._hist:

            return ""

        recentes = self._hist[-n:]
        linhas = [f"## Últimas {n} ações da IA"]
        for e in recentes:
            linhas.append(f"  [{e.get('data','')}] {e.get('acao','')} {e.get('arquivo','')}")
            if e.get("descricao"):
                linhas.append(f"    → {e['descricao']}")

        return "\n".join(linhas)

    def _ler_json(self, nome: str, default):
        # N-04: arquivos IA ficam em .hen/ia/
        pasta = self._pasta_ia if self._pasta_ia else self._pasta
        if not pasta:

            return default

        path = pasta / nome
        if not path.exists():

            return default

        try:

            return json.loads(path.read_text(encoding="utf-8"))

        except Exception:

            return default

    # ⚠️  except genérico vazio
    def _salvar_json(self, nome: str, dados):
        # N-04: arquivos IA ficam em .hen/ia/
        pasta = self._pasta_ia if self._pasta_ia else self._pasta
        if not pasta:

            return

        try:
            (pasta / nome).write_text(
                json.dumps(dados, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except Exception as exc:
            log.erro("ias_hen.py", "_salvar_json", str(exc))

    # ── Internos: processamento de blocos ────────────────────────────────────

    def _processar_bloco_memoria(self, resposta: str) -> bool:
        blocos = _RE_MEMORIA.findall(resposta)
        if not blocos:

            return False

        for bloco in blocos:
            for linha in bloco.strip().splitlines():
                linha = linha.strip()
                if not linha:
                    continue
                low = linha.lower()
                if low.startswith("resumo:"):
                    self._mem["resumo"] = linha[7:].strip()[:_MAX_CHARS_RESUMO]
                elif low.startswith("feito:"):
                    self._registrar_memoria("feito", linha[6:].strip())
                elif low.startswith("pendente:"):
                    self._registrar_memoria("pendente", linha[9:].strip())
                elif low.startswith("decisao:") or low.startswith("decisão:"):
                    idx = linha.index(":") + 1
                    self._registrar_memoria("decisao", linha[idx:].strip())
                elif low.startswith("erro:"):
                    self._registrar_memoria("erro", linha[5:].strip())
                else:
                    self._registrar_memoria("info", linha)
        self._salvar_json(_MEMORIA_JSON, self._mem)

        return True

    def _processar_bloco_historico(self, resposta: str) -> bool:
        blocos = _RE_HISTORICO.findall(resposta)
        if not blocos:

            return False

        agora = datetime.now().strftime("%d/%m %H:%M")
        for bloco in blocos:
            for linha in bloco.strip().splitlines():
                linha = linha.strip()
                if not linha or ":" not in linha:
                    continue
                acao, resto = linha.split(":", 1)
                acao = acao.strip().lower()
                resto = resto.strip()
                # tenta separar arquivo — descrição
                if " — " in resto:
                    arquivo, descricao = resto.split(" — ", 1)
                elif " - " in resto:
                    arquivo, descricao = resto.split(" - ", 1)
                else:
                    arquivo, descricao = resto, ""
                self._hist.append({
                    "data":      agora,
                    "acao":      acao,
                    "arquivo":   arquivo.strip(),
                    "descricao": descricao.strip(),
                })
        if len(self._hist) > _MAX_ENTRADAS_HISTORICO:
            self._hist = self._hist[-_MAX_ENTRADAS_HISTORICO:]
        self._salvar_json(_HISTORICO_JSON, self._hist)

        return True

    def _registrar_memoria(self, tipo: str, texto: str):
        texto_curto = texto[:300]
        historico = self._mem.setdefault("historico", [])
        # Evita duplicata — ignora se o mesmo texto ja foi registrado
        if any(e.get("texto") == texto_curto for e in historico):

            return

        historico.append({
            "data":  datetime.now().strftime("%d/%m %H:%M"),
            "tipo":  tipo,
            "texto": texto_curto,
        })
        if len(historico) > _MAX_ENTRADAS_MEMORIA:
            self._mem["historico"] = historico[-_MAX_ENTRADAS_MEMORIA:]

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _mem_vazia() -> dict:
    return {"resumo": "", "historico": []}

_TEMPLATE_RESUMO = """\
# {nome} — Contexto do Projeto

<!-- Este arquivo é lido pela IA antes de responder. Edite livremente. -->

## Sobre o projeto

<!-- Descreva aqui o objetivo, stack, arquitetura e convenções importantes. -->
<!-- Exemplo: "AI IDE desktop em PySide6. Painéis: esquerdo=projeto, -->
<!-- centro=chat, direito=código gerado. Tema Catppuccin Mocha." -->

## Padrões e convenções

<!-- Ex: "Todos os painéis herdam de QFrame. -->
<!-- Signals: mensagem_enviada, visualizar, projeto_mudou." -->

## Pendências

<!-- Ex: "- Implementar busca semântica nos arquivos" -->
"""
