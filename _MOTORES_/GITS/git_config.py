# 📁 _MOTORES_/Git/git_config.py

"""
Salva token, usuário e projetos recentes em JSON local.
"""
from __future__ import annotations

from collections.abc import Iterable
import json
import os
from LOG_.log import log
_ARQ = "git_config.py"
from pathlib import Path
from CONFIGURA_ import PASTA_APPDATA, PASTA_SEGURANCA
from COMPARTILHADO_.APPDATA import appdata

_PASTA = Path(PASTA_SEGURANCA)
_ARQUIVO = _PASTA / "github_config.json"
_ARQUIVOS_LEGADOS = (
    Path(PASTA_APPDATA) / "github_config.json",
    Path(PASTA_APPDATA).parent / "hen" / "github_config.json",
)

_PADRAO = {
    "contas": [],
    "conta_ativa": "",
    "projetos_recentes": [],
}
_METADADOS_PERMITIDOS = {
    "id",
    "avatar_url",
    "html_url",
    "type",
    "company",
    "location",
    "bio",
}

class ConfiguracaoGitHub:
    def __init__(self):
        self._dados: dict = {}
        self.carregar()

    def carregar(self):
        try:
            caminho = appdata.caminho_leitura(
                str(_ARQUIVO),
                *(str(p) for p in _ARQUIVOS_LEGADOS),
                validar_json=True,
            )
            if os.path.isfile(caminho):
                with open(caminho, "r", encoding="utf-8") as f:
                    self._dados = json.load(f)
            else:
                self._dados = dict(_PADRAO)
            self._migrar_conta_legada()
        except Exception:
            self._dados = dict(_PADRAO)

    def _migrar_conta_legada(self):
        """Migra dados antigos e mantém credenciais somente no perfil da conta."""
        contas = self._dados.get("contas", [])
        if not isinstance(contas, list):
            contas = []

        normalizadas: list[dict] = []
        por_login: dict[str, dict] = {}
        for conta in contas:
            if not isinstance(conta, dict):
                continue
            login = str(conta.get("login") or "").strip()
            token = str(conta.get("token") or "").strip()
            if not login or not token:
                continue
            chave = login.casefold()
            existente = por_login.get(chave)
            if existente is None:
                perfil = dict(conta)
                perfil.update({
                    "login": login,
                    "nome": str(conta.get("nome") or login).strip() or login,
                    "token": token,
                })
                por_login[chave] = perfil
                normalizadas.append(perfil)
            else:
                existente.update({
                    chave_meta: valor
                    for chave_meta, valor in conta.items()
                    if chave_meta not in {"login", "token"} and valor
                })

        # Migra a sessão de versões antigas, sem substituir um perfil já salvo.
        login_legado = str(self._dados.get("login") or "").strip()
        token_legado = str(self._dados.get("token") or "").strip()
        if login_legado and token_legado:
            chave = login_legado.casefold()
            if chave not in por_login:
                perfil = {
                    "login": login_legado,
                    "nome": str(self._dados.get("nome") or login_legado),
                    "token": token_legado,
                }
                por_login[chave] = perfil
                normalizadas.append(perfil)

        ativa_legada = str(
            self._dados.get("conta_ativa") or login_legado or ""
        ).strip()
        perfil_ativo = por_login.get(ativa_legada.casefold())
        self._dados = {
            "contas": normalizadas,
            "conta_ativa": (
                str(perfil_ativo["login"]) if perfil_ativo else ""
            ),
            "projetos_recentes": (
                self._dados.get("projetos_recentes", [])
                if isinstance(self._dados.get("projetos_recentes", []), list)
                else []
            ),
        }

    def _carregar_conta(self, login: str, salvar: bool = True) -> bool:
        for conta in self._dados.get("contas", []):
            if str(conta.get("login", "")).casefold() == str(login).casefold():
                self._dados["conta_ativa"] = conta.get("login", "")
                if salvar:
                    self.salvar()
                return True
        return False

    def salvar(self):
        try:
            _PASTA.mkdir(parents=True, exist_ok=True)
            with open(_ARQUIVO, "w", encoding="utf-8") as f:
                json.dump(self._dados, f, ensure_ascii=False, indent=2)
        except Exception as e:
            log.erro(_ARQ, "salvar", f"Erro ao salvar config: {e}")

    def get(self, chave: str, padrao=None):
        if chave in {"token", "login", "nome"}:
            return getattr(self, chave) or padrao
        return self._dados.get(chave, padrao)

    def set(self, chave: str, valor):
        if chave in {"token", "login", "nome"}:
            conta = self._conta_ativa()
            if conta is None:
                raise ValueError("Não há uma conta GitHub ativa para atualizar.")
            if chave == "login":
                raise ValueError("O login de uma conta GitHub não pode ser alterado.")
            conta[chave] = valor
        else:
            self._dados[chave] = valor
        self.salvar()

    def _conta_ativa(self) -> dict | None:
        login = str(self._dados.get("conta_ativa") or "").casefold()
        if not login:
            return None
        return next(
            (
                conta for conta in self._dados.get("contas", [])
                if str(conta.get("login") or "").casefold() == login
            ),
            None,
        )

    @property
    def token(self) -> str:
        conta = self._conta_ativa()
        return str(conta.get("token") or "") if conta else ""

    @token.setter
    def token(self, v: str):
        self.set("token", v)

    @property
    def login(self) -> str:
        conta = self._conta_ativa()
        return str(conta.get("login") or "") if conta else ""

    @login.setter
    def login(self, v: str):
        self.set("login", v)

    @property
    def nome(self) -> str:
        conta = self._conta_ativa()
        return str(conta.get("nome") or "") if conta else ""

    @nome.setter
    def nome(self, v: str):
        self.set("nome", v)

    def esta_logado(self) -> bool:
        return bool(self.token and self.login)

    def limpar_sessao(self):
        self._dados["conta_ativa"] = ""
        self.salvar()

    def registrar_sessao(
        self,
        token: str,
        login: str,
        nome: str,
        metadados: dict | None = None,
    ):
        """Cria ou atualiza somente o perfil correspondente à conta."""
        token = str(token or "").strip()
        login = str(login or "").strip()
        if not token or not login:
            raise ValueError("Token e login são obrigatórios para salvar a conta.")
        nome = str(nome or login).strip() or login
        contas = self._dados.setdefault("contas", [])
        perfil = next(
            (
                conta for conta in contas
                if str(conta.get("login") or "").casefold() == login.casefold()
            ),
            None,
        )
        if perfil is None:
            perfil = {}
            contas.insert(0, perfil)
        perfil.update({"token": token, "login": login, "nome": nome})
        perfil.pop("validacao_token", None)
        if metadados is not None:
            perfil["metadados"] = {
                chave: valor
                for chave, valor in metadados.items()
                if chave in _METADADOS_PERMITIDOS
                and isinstance(valor, (str, int, float, bool))
            }
        self._dados["conta_ativa"] = login
        self.salvar()

    def registrar_validacao_token(
        self,
        valido: bool,
        escopos: Iterable[str] | None,
        *,
        escopos_informados: bool,
        fine_grained: bool,
        status_http: int | None,
        login: str | None = None,
        token: str | None = None,
    ) -> None:
        """Persiste o resultado validado do token no perfil atualmente ativo."""
        perfil = self._conta_ativa()
        if perfil is None:
            return
        if login is not None and str(perfil.get("login") or "").casefold() != login.casefold():
            return
        if token is not None and perfil.get("token") != token:
            return
        perfil["validacao_token"] = {
            "valido": bool(valido),
            "escopos": sorted({
                str(escopo).strip()
                for escopo in (escopos or ())
                if str(escopo).strip()
            }),
            "escopos_informados": bool(escopos_informados),
            "fine_grained": bool(fine_grained),
            "status_http": status_http,
        }
        self.salvar()

    def acessos_token(self) -> dict:
        """Retorna o estado e os escopos reais conhecidos do token ativo."""
        perfil = self._conta_ativa()
        validacao = perfil.get("validacao_token", {}) if perfil else {}
        return {
            "valido": validacao.get("valido"),
            "escopos": list(validacao.get("escopos", [])),
            "escopos_informados": bool(
                validacao.get("escopos_informados", False)
            ),
            "fine_grained": bool(validacao.get("fine_grained", False)),
            "status_http": validacao.get("status_http"),
        }

    def contas(self) -> list[dict]:
        """Retorna contas salvas sem expor tokens para a interface."""
        return [
            {"login": c.get("login", ""), "nome": c.get("nome", "")}
            for c in self._dados.get("contas", [])
            if c.get("login")
        ]

    def ativar_conta(self, login: str) -> bool:
        return self._carregar_conta(login)

    def remover_conta(self, login: str) -> bool:
        """Remove apenas o perfil indicado; excluir a ativa desconecta a sessão."""
        chave = str(login or "").strip().casefold()
        if not chave:
            return False
        contas = self._dados.get("contas", [])
        restantes = [
            conta for conta in contas
            if str(conta.get("login") or "").casefold() != chave
        ]
        if len(restantes) == len(contas):
            return False
        era_ativa = str(self._dados.get("conta_ativa") or "").casefold() == chave
        self._dados["contas"] = restantes
        if era_ativa:
            self._dados["conta_ativa"] = ""
        self.salvar()
        return True

    def adicionar_projeto_recente(self, nome: str, caminho: str, url: str):
        lst = self._dados.get("projetos_recentes", [])
        lst = [p for p in lst if p.get("caminho") != caminho]
        lst.insert(0, {
            "nome": nome,
            "caminho": caminho,
            "url": url,
            "conta": self.login,
        })
        self._dados["projetos_recentes"] = lst[:10]
        self.salvar()

    def projetos_recentes(self) -> list[dict]:
        return self._dados.get("projetos_recentes", [])

_inst: ConfiguracaoGitHub | None = None

def config_github() -> ConfiguracaoGitHub:
    global _inst
    if _inst is None:
        _inst = ConfiguracaoGitHub()

    return _inst
