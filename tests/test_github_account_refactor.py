import os
import json
import sys
import tempfile
import unittest
from pathlib import Path
import types
from types import SimpleNamespace
from unittest import mock
from urllib.parse import quote

_GITS_DIR = Path(__file__).resolve().parents[1] / "_MOTORES_" / "GITS"
if "_MOTORES_.GITS" not in sys.modules:
    _gits_package = types.ModuleType("_MOTORES_.GITS")
    _gits_package.__path__ = [str(_GITS_DIR)]
    sys.modules["_MOTORES_.GITS"] = _gits_package

from _MOTORES_.GITS import git_config
from _MOTORES_.GITS import git_api
from _MOTORES_.GITS.git_api import GitHubAPI
from _MOTORES_.GITS.git_gerente import GerenciadorGit, ResultadoGit
from _NUCLEO_.APP.executable_host_adapter import LegacyMainWindowExecutableHost


class TestContaGitHubCentral(unittest.TestCase):
    def test_troca_conta_propaga_token_para_api_e_release(self):
        with tempfile.TemporaryDirectory() as diretorio:
            pasta = Path(diretorio)
            with (
                mock.patch.object(git_config, "_PASTA", pasta),
                mock.patch.object(git_config, "_ARQUIVO", pasta / "github.json"),
                mock.patch.object(git_config, "_ARQUIVOS_LEGADOS", ()),
            ):
                cfg = git_config.ConfiguracaoGitHub()
                cfg.registrar_sessao("token-um", "conta-um", "Conta Um")
                cfg.registrar_sessao("token-dois", "conta-dois", "Conta Dois")

                with (
                    mock.patch.object(git_api, "config_github", return_value=cfg),
                    mock.patch.object(
                        git_config, "config_github", return_value=cfg
                    ),
                ):
                    api = GitHubAPI()
                    cfg.ativar_conta("conta-um")
                    self.assertEqual(
                        api._headers()["Authorization"], "token token-um"
                    )

                    git = mock.Mock()
                    git.executar_autenticado.return_value = SimpleNamespace(
                        ok=True, saida="", erro=""
                    )
                    janela = SimpleNamespace(
                        _motor_loader=SimpleNamespace(
                            motor_ativo=lambda _nome: True
                        )
                    )
                    host = LegacyMainWindowExecutableHost(janela)
                    with mock.patch.object(host, "_git_manager", return_value=git):
                        host.run_git(["push", "origin", "main"], ".", authenticated=True)
                    self.assertEqual(
                        git.executar_autenticado.call_args.args[2], "token-um"
                    )

                    cfg.ativar_conta("conta-dois")
                    self.assertEqual(
                        api._headers()["Authorization"], "token token-dois"
                    )
                    with mock.patch.object(host, "_git_manager", return_value=git):
                        host.run_git(["push", "origin", "main"], ".", authenticated=True)
                    self.assertEqual(
                        git.executar_autenticado.call_args.args[2], "token-dois"
                    )

    def test_perfis_sao_independentes_e_exclusao_nao_afeta_outra_conta(self):
        with tempfile.TemporaryDirectory() as diretorio:
            pasta = Path(diretorio)
            arquivo = pasta / "github.json"
            with (
                mock.patch.object(git_config, "_PASTA", pasta),
                mock.patch.object(git_config, "_ARQUIVO", arquivo),
                mock.patch.object(git_config, "_ARQUIVOS_LEGADOS", ()),
            ):
                cfg = git_config.ConfiguracaoGitHub()
                cfg.registrar_sessao(
                    "token-um",
                    "conta-um",
                    "Nome Um",
                    {"id": 101, "avatar_url": "https://github.com/um.png"},
                )
                cfg.registrar_sessao(
                    "token-dois",
                    "conta-dois",
                    "Nome Dois",
                    {"id": 202, "avatar_url": "https://github.com/dois.png"},
                )
                cfg.ativar_conta("conta-um")
                gravado = json.loads(arquivo.read_text("utf-8"))
                self.assertNotIn("token", gravado)
                self.assertNotIn("login", gravado)
                self.assertEqual(
                    {
                        conta["login"]: (
                            conta["token"],
                            conta["nome"],
                            conta["metadados"]["id"],
                        )
                        for conta in gravado["contas"]
                    },
                    {
                        "conta-um": ("token-um", "Nome Um", 101),
                        "conta-dois": ("token-dois", "Nome Dois", 202),
                    },
                )

                self.assertTrue(cfg.remover_conta("conta-um"))
                self.assertEqual(cfg.login, "")
                self.assertEqual(cfg.token, "")
                self.assertEqual(
                    cfg.contas(),
                    [{"login": "conta-dois", "nome": "Nome Dois"}],
                )
                self.assertTrue(cfg.ativar_conta("conta-dois"))
                self.assertEqual(cfg.token, "token-dois")

    def test_migracao_legada_nao_persiste_uma_conta_mestre(self):
        cfg = git_config.ConfiguracaoGitHub.__new__(
            git_config.ConfiguracaoGitHub
        )
        cfg._dados = {
            "token": "token-legado",
            "login": "legado",
            "nome": "Conta legada",
            "conta_ativa": "legado",
            "contas": [],
            "projetos_recentes": [],
        }
        cfg._migrar_conta_legada()
        self.assertEqual(cfg.login, "legado")
        self.assertEqual(cfg.token, "token-legado")
        self.assertNotIn("token", cfg._dados)
        self.assertNotIn("login", cfg._dados)
        self.assertEqual(
            cfg._dados["contas"],
            [{"login": "legado", "nome": "Conta legada", "token": "token-legado"}],
        )


class TestCredencialGitTemporaria(unittest.TestCase):
    def test_credencial_git_nao_vaza_para_argumentos_config_ou_resultado(self):
        token = "ghp_token_de_teste+/"
        chamadas = []
        caminho_credencial = ""
        gerente = GerenciadorGit()

        with tempfile.TemporaryDirectory() as diretorio:
            repo = Path(diretorio) / "projeto"
            repo.mkdir()
            inicializado = gerente._executar(["init"], str(repo))
            if not inicializado.ok:
                self.skipTest("Git não está disponível")
            remoto = "https://github.com/owner/repo.git"
            gerente._executar(["remote", "add", "origin", remoto], str(repo))
            executar_git = gerente._executar

            def executar(args, pasta, env=None, **kwargs):
                nonlocal caminho_credencial
                chamadas.append((list(args), dict(env or {})))
                if args[:3] == ["remote", "get-url", "origin"]:
                    return executar_git(args, pasta, env, **kwargs)
                self.assertEqual(args[:2], ["-c", "credential.helper="])
                helper = next(
                    item for item in args
                    if item.startswith("credential.helper=store ")
                )
                caminho_credencial = helper.split('--file="', 1)[1].rstrip('"')
                self.assertTrue(os.path.isfile(caminho_credencial))
                conteudo = Path(caminho_credencial).read_text(encoding="utf-8")
                self.assertIn(quote(token, safe=""), conteudo)
                self.assertNotIn(token, args)
                self.assertNotIn(token, str(env))
                return ResultadoGit(
                    ok=False,
                    saida="",
                    erro=f"falha com {token} ({quote(token, safe='')})",
                )

            sessao = SimpleNamespace(esta_logado=lambda: True, token=token)
            with (
                mock.patch.object(gerente, "_executar", side_effect=executar),
                mock.patch.object(
                    git_config, "config_github", return_value=sessao
                ),
            ):
                resultado = gerente._executar_autenticado(
                    ["push", "origin", "main"], str(repo), token
                )

            config_git = (repo / ".git" / "config").read_text(encoding="utf-8")
            self.assertIn(remoto, config_git)
            self.assertNotIn(token, config_git)

        self.assertNotIn(token, resultado.erro)
        self.assertNotIn(quote(token, safe=""), resultado.erro)
        self.assertFalse(os.path.exists(caminho_credencial))
        self.assertNotIn(token, repr(chamadas))

    def test_operacao_github_sem_token_nao_usa_credenciais_globais(self):
        gerente = GerenciadorGit()
        chamadas = []

        def executar(args, pasta, env=None, **kwargs):
            chamadas.append((list(args), dict(env or {})))
            return ResultadoGit(ok=True, saida="", erro="")

        sessao = SimpleNamespace(esta_logado=lambda: False, token="")
        with (
            mock.patch.object(gerente, "_executar", side_effect=executar),
            mock.patch.object(git_config, "config_github", return_value=sessao),
        ):
            gerente._executar_autenticado(
                ["clone", "https://github.com/owner/repo.git", "/tmp/repo"],
                None,
                "",
            )

        args = chamadas[0][0]
        self.assertEqual(args[:2], ["-c", "credential.helper="])
        self.assertFalse(any("credential.helper=store" in item for item in args))

    def test_operacao_github_sem_token_explicito_usa_conta_ativa(self):
        token = "token-conta-ativa"
        gerente = GerenciadorGit()
        sessao = SimpleNamespace(esta_logado=lambda: True, token=token)

        def executar(args, pasta, env=None, **kwargs):
            helper = next(
                item for item in args
                if item.startswith("credential.helper=store ")
            )
            caminho = helper.split('--file="', 1)[1].rstrip('"')
            self.assertIn(
                quote(token, safe=""),
                Path(caminho).read_text(encoding="utf-8"),
            )
            self.assertNotIn(token, args)
            return ResultadoGit(ok=True, saida="", erro="")

        with (
            mock.patch.object(gerente, "_operacao_usa_github", return_value=True),
            mock.patch.object(gerente, "_executar", side_effect=executar),
            mock.patch.object(git_config, "config_github", return_value=sessao),
        ):
            resultado = gerente._executar_autenticado(
                ["push", "origin", "main"], ".", ""
            )

        self.assertTrue(resultado.ok)


try:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import shiboken6
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget
    from _MOTORES_.GITS.c__git_ui_projeto._projeto import GitUIProjeto
except ImportError:
    shiboken6 = None
    QApplication = QLabel = QPushButton = QWidget = GitUIProjeto = None


@unittest.skipIf(GitUIProjeto is None, "PySide6 não está instalado")
class TestEstadoRemotoQtSeguro(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_estado_remoto_ignora_botao_qt_ja_destruido(self):
        tela = GitUIProjeto.__new__(GitUIProjeto)
        QWidget.__init__(tela)
        tela._caminho = ""
        tela._git = SimpleNamespace(eh_repositorio_git=lambda _caminho: False)
        tela._url_origin = lambda: ""
        tela._atualizar_rotulo_conta_lateral = lambda url_origin=None: None
        tela._btn_apagar_git_local = QPushButton()
        tela._lbl_projeto = QPushButton()
        tela._gh_lbl_usuario = QLabel()
        tela._gh_lbl_estado = QLabel()
        tela._gh_lbl_repo_url = QLabel()
        tela._btn_enviar = QPushButton()
        tela._btn_atualizar = QPushButton()

        from _MOTORES_.GITS.c__git_ui_projeto import _projeto

        try:
            shiboken6.delete(tela._btn_apagar_git_local)
            with mock.patch.object(
                _projeto,
                "config_github",
                return_value=SimpleNamespace(login="", token="", esta_logado=lambda: False),
            ):
                self.assertFalse(tela._atualizar_estado_remoto())
        finally:
            shiboken6.delete(tela)


if __name__ == "__main__":
    unittest.main()
