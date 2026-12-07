"""Persistência do contexto próprio do agente hen?.

O histórico bruto do chat continua pertencendo ao PainelIA. Este módulo mantém
apenas o que é específico do interrogador: análises que ele já fez, um resumo
compacto e observações úteis para as próximas análises.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from LOG_.log import log


_PASTA = "hen_interrogacao"
_MEMORIA = "memoria.json"
_CONVERSAS = "conversas.jsonl"
_RESUMO = "resumo.md"
_MAX_ANALISES = 100
_MAX_CHARS_CAMPO = 8000
_MAX_CHARS_CONTEXTO = 18000


class HenInterrogacaoManager:
    """Gerencia a memória persistente e o contexto do interrogador."""

    def __init__(self) -> None:
        self._pasta: Path | None = None
        self._memoria: dict = {}
        self._analises: list[dict] = []

    def carregar(self, raiz: Path) -> None:
        self._pasta = raiz / ".hen" / "ia" / _PASTA
        self._pasta.mkdir(parents=True, exist_ok=True)
        self._memoria = self._ler_json(
            _MEMORIA,
            {
                "total_analises": 0,
                "ultima_data": "",
                "ultima_pergunta": "",
                "ultima_observacao": "",
            },
        )
        self._analises = self._ler_analises()

    def contexto(
        self,
        pergunta: str,
        resposta: str,
        historico_chat: list[dict] | None = None,
    ) -> str:
        """Monta contexto limitado, priorizando memória e histórico recente."""
        partes = [
            "## Memória persistente do hen?",
            self._texto_memoria(),
        ]

        recentes = []
        for item in (historico_chat or [])[-12:]:
            if not isinstance(item, dict) or item.get("role") == "system":
                continue
            role = item.get("role", "desconhecido")
            texto = str(item.get("content", "")).strip()
            if texto:
                recentes.append(f"{role.upper()}:\n{texto[-1800:]}")
        if recentes:
            partes.append("## Conversas recentes do projeto\n" + "\n\n".join(recentes))

        historico_hen = []
        for item in self._analises[-5:]:
            historico_hen.append(
                "Pergunta: "
                + str(item.get("pergunta", ""))[-700:]
                + "\nAnálise: "
                + str(item.get("analise", ""))[-1400:]
            )
        if historico_hen:
            partes.append(
                "## Análises anteriores do hen?\n" + "\n\n".join(historico_hen)
            )

        partes.append(
            "## Regra de contexto\n"
            "Use o histórico apenas para entender continuidade. Não invente fatos "
            "que não estejam na conversa, na memória ou na resposta analisada."
        )
        texto = "\n\n".join(p for p in partes if p.strip())
        return texto[-_MAX_CHARS_CONTEXTO:]

    def registrar(
        self,
        pergunta: str,
        resposta: str,
        analise: str,
    ) -> None:
        """Registra uma análise concluída sem alterar o chat principal."""
        if self._pasta is None:
            return
        agora = datetime.now().isoformat(timespec="seconds")
        registro = {
            "data": agora,
            "pergunta": pergunta[:_MAX_CHARS_CAMPO],
            "resposta": resposta[:_MAX_CHARS_CAMPO],
            "analise": analise[:_MAX_CHARS_CAMPO],
        }
        self._analises.append(registro)
        self._analises = self._analises[-_MAX_ANALISES:]
        try:
            with (self._pasta / _CONVERSAS).open("w", encoding="utf-8") as arquivo:
                for item in self._analises:
                    arquivo.write(json.dumps(item, ensure_ascii=False) + "\n")
            self._memoria.update(
                {
                    "total_analises": len(self._analises),
                    "ultima_data": agora,
                    "ultima_pergunta": pergunta[:1000],
                    "ultima_observacao": analise[:2000],
                }
            )
            self._salvar_json(_MEMORIA, self._memoria)
            self._salvar_resumo()
        except Exception as exc:
            log.erro("hen_interrogacao/memoria.py", "registrar", str(exc))

    def _texto_memoria(self) -> str:
        if not self._memoria:
            return "Nenhuma análise anterior registrada."
        return (
            f"Análises registradas: {self._memoria.get('total_analises', 0)}\n"
            f"Última data: {self._memoria.get('ultima_data', '')}\n"
            f"Última pergunta: {self._memoria.get('ultima_pergunta', '')}\n"
            f"Última observação: {self._memoria.get('ultima_observacao', '')}"
        )

    def _ler_json(self, nome: str, padrao: dict) -> dict:
        if self._pasta is None:
            return padrao
        caminho = self._pasta / nome
        if not caminho.exists():
            return padrao
        try:
            valor = json.loads(caminho.read_text(encoding="utf-8"))
            return valor if isinstance(valor, dict) else padrao
        except Exception as exc:
            log.aviso("hen_interrogacao/memoria.py", "_ler_json", str(exc))
            return padrao

    def _ler_analises(self) -> list[dict]:
        if self._pasta is None:
            return []
        caminho = self._pasta / _CONVERSAS
        if not caminho.exists():
            return []
        itens = []
        try:
            for linha in caminho.read_text(encoding="utf-8").splitlines():
                try:
                    valor = json.loads(linha)
                except json.JSONDecodeError:
                    continue
                if isinstance(valor, dict):
                    itens.append(valor)
        except Exception as exc:
            log.aviso("hen_interrogacao/memoria.py", "_ler_analises", str(exc))
        return itens[-_MAX_ANALISES:]

    def _salvar_json(self, nome: str, valor: dict) -> None:
        if self._pasta is None:
            return
        (self._pasta / nome).write_text(
            json.dumps(valor, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _salvar_resumo(self) -> None:
        if self._pasta is None:
            return
        conteudo = (
            "# Memória do hen?\n\n"
            "Este arquivo é atualizado automaticamente a partir das análises "
            "feitas pelo agente.\n\n"
            f"- Análises registradas: {self._memoria.get('total_analises', 0)}\n"
            f"- Última análise: {self._memoria.get('ultima_data', '')}\n\n"
            "## Última pergunta acompanhada\n\n"
            f"{self._memoria.get('ultima_pergunta', '')}\n\n"
            "## Última observação\n\n"
            f"{self._memoria.get('ultima_observacao', '')}\n"
        )
        (self._pasta / _RESUMO).write_text(conteudo, encoding="utf-8")
