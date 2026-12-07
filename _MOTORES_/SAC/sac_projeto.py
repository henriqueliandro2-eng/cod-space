# _MOTORES_/SAC/sac_projeto.py

from pathlib import Path
from .sac_conhecimento import GerenciadorConhecimento
from .sac_diagnostico import GerenciadorDiagnostico
from .sac_indice import GerenciadorIndice
from PySide6.QtCore import QObject, Signal
from LOG_.log import log
_ARQ = "sac_projeto.py"

class SACProjeto(QObject):
    """
    Orquestrador do SAC — Sistema de Análise e Conhecimento.
    Instanciado dentro do PainelAbasInferior.
    """

    alerta_usuario = Signal(str, int)

    def __init__(self, parent=None, *, host=None):
        super().__init__(parent)
        self.host = host

        self._conhecimento = GerenciadorConhecimento()
        self._indice = GerenciadorIndice(self)
        self._diagnostico = GerenciadorDiagnostico(self)

        self._indice.indice_atualizado.connect(self._ao_indice_atualizado)
        self._diagnostico.alertas_atualizados.connect(self._ao_alertas_atualizados)

        self._projeto_path: Path | None = None
        log.ok(_ARQ, "__init__", "SACProjeto iniciado")

    def definir_projeto(self, projeto_path: str | Path | None):
        if not projeto_path:
            self._projeto_path = None
            self._conhecimento.definir_projeto(None)
            self._indice.definir_projeto(None)
            self._diagnostico.definir_projeto(None)
            return

        self._projeto_path = Path(projeto_path)
        log.info(_ARQ, "definir_projeto", f"projeto: {self._projeto_path.name}")

        self._conhecimento.definir_projeto(self._projeto_path)
        self._indice.definir_projeto(self._projeto_path)
        self._diagnostico.definir_projeto(self._projeto_path)

        log.ok(_ARQ, "definir_projeto", "conhecimento + índice + diagnóstico iniciados")

    def ao_arquivo_salvo(self, caminho: str | Path):
        log.info(_ARQ, "ao_arquivo_salvo", str(caminho))
        self._indice.ao_arquivo_salvo(caminho)

    def gerar_para_commit(self):
        """
        Chamado automaticamente pelo Git após cada commit.
        Registra o evento no histórico do SAC.
        """
        log.info(_ARQ, "gerar_para_commit", "registrando commit no histórico")
        self._conhecimento.registrar_historico("Commit realizado pelo usuário.")

    def encerrar(self):
        """Encerra workers/timers do índice antes do descarte do painel."""
        encerrar = getattr(self._indice, "encerrar", None)
        if callable(encerrar):
            encerrar()

    def para_system_prompt(self) -> str:

        return self._conhecimento.para_system_prompt()

    def _ao_indice_atualizado(self, indice: dict, grafo: dict, modulos: dict):
        log.ok(_ARQ, "_ao_indice_atualizado", f"{len(indice)} arquivos indexados")
        self._conhecimento.salvar_indice(indice)
        self._conhecimento.salvar_grafo(grafo)
        self._conhecimento.salvar_modulos(modulos)

        conteudo_alertas = self._diagnostico.analisar(indice, modulos)
        self._conhecimento.salvar_alertas(conteudo_alertas)

        # Gera documentos visíveis na pasta SAC do projeto.
        self._gerar_docs_sac(indice, modulos)

    def _gerar_docs_sac(self, indice: dict, modulos: dict):
        """Gera (ou atualiza) os documentos do SAC do projeto."""
        nome = self._projeto_path.name if self._projeto_path else "?"

        ok_readme = self._conhecimento.gerar_readme()
        if ok_readme:
            log.ok(_ARQ, "_gerar_docs_sac", f"sac/README.md gerado — {nome}")

        ok_arq = self._conhecimento.gerar_arquitetura(indice, modulos)
        if ok_arq:
            log.ok(_ARQ, "_gerar_docs_sac", f"sac/arquitetura.md gerado — {nome}")

        ok_arvore = self._conhecimento.gerar_arvore(indice)
        if ok_arvore:
            log.ok(_ARQ, "_gerar_docs_sac", f"sac/arvore.md gerado — {nome}")

    def _ao_alertas_atualizados(self, total: int):
        log.info(_ARQ, "_ao_alertas_atualizados", f"{total} alerta(s) detectado(s)")
        if total > 0:
            self.alerta_usuario.emit(
                f"SAC detectou {total} alerta(s) no projeto.",
                total,
            )

    @property
    def estado(self) -> dict:

        return self._conhecimento.ler_estado()


# Compatibilidade com a API pública anterior da IDE.
NucleoProjeto = SACProjeto
