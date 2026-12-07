# _MOTORES_/SAC/sac_diagnostico.py

import ast
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QObject, Signal
LIMITE_LINHAS = 500
LIMITE_ARQUIVOS_POR_PASTA = 20

class GerenciadorDiagnostico(QObject):
    """Detecta problemas no projeto via AST puro — sem IA."""

    alertas_atualizados = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._projeto_path: Path | None = None

    def definir_projeto(self, projeto_path: str | Path | None):
        self._projeto_path = Path(projeto_path) if projeto_path else None

    # ⚠️  função grande (71 linhas)
    def analisar(self, indice: dict, modulos: dict) -> str:
        """Roda diagnóstico completo e retorna o conteúdo do alertas.md."""
        if not indice:

            return "# Alertas do Projeto\n\n*Nenhum alerta ainda — índice vazio.*\n"

        agora = datetime.now().strftime("%d/%m/%Y %H:%M")
        linhas = [f"# Alertas do Projeto\n*Atualizado automaticamente — {agora}*\n"]

        arquivos_grandes = self._detectar_arquivos_grandes(indice)
        funcoes_orfas = self._detectar_funcoes_orfas(indice)
        deps_circulares = self._detectar_dependencias_circulares(indice)
        pastas_grandes = self._detectar_pastas_grandes(modulos)
        modulos_sem_init = self._detectar_sem_init(modulos)

        total_alertas = (
            len(arquivos_grandes) + len(funcoes_orfas) +
            len(deps_circulares) + len(pastas_grandes) + len(modulos_sem_init)
        )

        if arquivos_grandes:
            linhas.append("## ⚠️ Arquivos grandes")
            for arq, qtd in arquivos_grandes:
                linhas.append(f"- `{arq}` — {qtd} linhas (recomendado: até {LIMITE_LINHAS})")
            linhas.append("")

        if funcoes_orfas:
            linhas.append("## ⚠️ Funções sem uso detectado")
            for func, arq in funcoes_orfas:
                linhas.append(f"- `{func}()` em `{arq}`")
            linhas.append("")

        if deps_circulares:
            linhas.append("## ⚠️ Dependências circulares")
            for a, b in deps_circulares:
                linhas.append(f"- `{a}` ↔ `{b}`")
            linhas.append("")

        if pastas_grandes:
            linhas.append("## ⚠️ Pastas com muitos arquivos")
            for pasta, qtd in pastas_grandes:
                linhas.append(f"- `{pasta}/` — {qtd} arquivos (recomendado: até {LIMITE_ARQUIVOS_POR_PASTA})")
            linhas.append("")

        if modulos_sem_init:
            linhas.append("## ⚠️ Pastas sem __init__.py")
            for pasta in modulos_sem_init:
                linhas.append(f"- `{pasta}/`")
            linhas.append("")

        total_funcoes = sum(len(v.get("funcoes", [])) for v in indice.values())
        total_classes = sum(len(v.get("classes", [])) for v in indice.values())
        total_linhas = sum(v.get("linhas", 0) for v in indice.values())
        modulo_mais_deps = max(indice.items(), key=lambda x: len(x[1].get("imports", [])), default=(None, {}))

        linhas.append("## ℹ️ Informações gerais")
        linhas.append(f"- Total de arquivos: {len(indice)}")
        linhas.append(f"- Total de funções: {total_funcoes}")
        linhas.append(f"- Total de classes: {total_classes}")
        linhas.append(f"- Total de linhas de código: {total_linhas}")
        if modulo_mais_deps[0]:
            deps = len(modulo_mais_deps[1].get("imports", []))
            linhas.append(f"- Módulo com mais dependências: `{modulo_mais_deps[0]}` ({deps} imports)")
        linhas.append("")

        if total_alertas == 0:
            linhas.append("✅ Nenhum problema detectado.")

        self.alertas_atualizados.emit(total_alertas)

        return "\n".join(linhas)

    def _detectar_arquivos_grandes(self, indice: dict) -> list[tuple[str, int]]:
        resultado = []
        for chave, info in indice.items():
            linhas = info.get("linhas", 0)
            if linhas > LIMITE_LINHAS:
                resultado.append((chave, linhas))

        return sorted(resultado, key=lambda x: x[1], reverse=True)

    def _detectar_funcoes_orfas(self, indice: dict) -> list[tuple[str, str]]:
        todas_chamadas: set[str] = set()
        for info in indice.values():
            todas_chamadas.update(info.get("chamadas", []))

        orfas = []
        for chave, info in indice.items():
            for func in info.get("funcoes", []):
                nome = func["nome"]
                if (
                    nome not in todas_chamadas
                    and not nome.startswith("_")
                    and nome not in ("__init__", "__str__", "__repr__", "main", "executar")
                ):
                    orfas.append((nome, chave))

        return orfas[:10]

    def _detectar_dependencias_circulares(self, indice: dict) -> list[tuple[str, str]]:
        mapa_modulo: dict[str, str] = {}
        for chave in indice:
            modulo = Path(chave).stem
            mapa_modulo[modulo] = chave

        circulares = []
        vistos = set()

        for chave, info in indice.items():
            modulo_a = Path(chave).stem
            for imp in info.get("imports", []):
                chave_b = mapa_modulo.get(imp)
                if not chave_b:
                    continue
                info_b = indice.get(chave_b, {})
                modulo_b = imp
                if modulo_a in info_b.get("imports", []):
                    par = tuple(sorted([modulo_a, modulo_b]))
                    if par not in vistos:
                        vistos.add(par)
                        circulares.append((chave, chave_b))

        return circulares

    def _detectar_pastas_grandes(self, modulos: dict) -> list[tuple[str, int]]:
        resultado = []
        for pasta, info in modulos.items():
            if not isinstance(info, dict):
                continue
            qtd = info.get("arquivos", 0)
            if qtd > LIMITE_ARQUIVOS_POR_PASTA:
                resultado.append((pasta, qtd))

        return sorted(resultado, key=lambda x: x[1], reverse=True)

    def _detectar_sem_init(self, modulos: dict) -> list[str]:
        if not self._projeto_path:

            return []

        sem_init = []
        for pasta, info in modulos.items():
            if not isinstance(info, dict):
                continue
            path = self._projeto_path / pasta
            if path.is_dir() and not (path / "__init__.py").exists():
                sem_init.append(pasta)

        return sem_init
