import os
import base64
import json
import sys
import tempfile
import unittest
import importlib
import importlib.util
from pathlib import Path
import types
from types import SimpleNamespace
from unittest import mock

_GITS_DIR = Path(__file__).resolve().parents[1] / "_MOTORES_" / "GITS"
if "_MOTORES_.GITS" not in sys.modules:
    _gits_package = types.ModuleType("_MOTORES_.GITS")
    _gits_package.__path__ = [str(_GITS_DIR)]
    sys.modules["_MOTORES_.GITS"] = _gits_package

from _MOTORES_.GITS import git_config
from _MOTORES_.GITS import git_api
from _MOTORES_.GITS import git_gerente
from _MOTORES_.GITS.git_api import GitHubAPI
from _MOTORES_.GITS.git_gerente import GerenciadorGit, ResultadoGit
from _MOTORES_.GITS.git_autentica import GerenciadorAuth
from _NUCLEO_.APP.executable_host_adapter import LegacyMainWindowExecutableHost
from _MOTORES_.EXECUTAVEL import config as executavel_config
from _NUCLEO_.contratos import CapabilityUnavailable
from CONFIGURA_ import LIMITE_ARQUIVO_GIT_GRANDE_BYTES


class TestImportGitHubProjetoCompatibility(unittest.TestCase):
    def test_import_pacote_caminho_legado_e_caminho_canonico(self):
        raiz = Path(__file__).resolve().parents[1]
        gits_path = raiz / "_MOTORES_" / "GITS"
        projeto = types.ModuleType(
            "_MOTORES_.GITS.c__git_ui_projeto._projeto"
        )
        subpacote_projeto = types.ModuleType(
            "_MOTORES_.GITS.c__git_ui_projeto"
        )
        subpacote_projeto.__path__ = [
            str(gits_path / "c__git_ui_projeto")
        ]
        subpacote_projeto.GitUIProjeto = type("GitUIProjeto", (), {})
        subpacote_projeto._projeto = projeto

        def modulo(nome, **atributos):
            resultado = types.ModuleType(nome)
            for chave, valor in atributos.items():
                setattr(resultado, chave, valor)
            return resultado

        modulos = {
            "_MOTORES_": modulo(
                "_MOTORES_", __path__=[str(raiz / "_MOTORES_")]
            ),
            "_MOTORES_.GITS": None,
            "_MOTORES_.GITS.git_config": modulo(
                "_MOTORES_.GITS.git_config",
                config_github=lambda: None,
            ),
            "_MOTORES_.GITS.git_autentica": modulo(
                "_MOTORES_.GITS.git_autentica",
                GerenciadorAuth=type("GerenciadorAuth", (), {}),
            ),
            "_MOTORES_.GITS.git_gerente": modulo(
                "_MOTORES_.GITS.git_gerente",
                GerenciadorGit=type("GerenciadorGit", (), {}),
            ),
            "_MOTORES_.GITS.git_api": modulo(
                "_MOTORES_.GITS.git_api",
                GitHubAPI=type("GitHubAPI", (), {}),
            ),
            "_MOTORES_.GITS.c__git_ui_projeto": subpacote_projeto,
            "_MOTORES_.GITS.c__git_ui_projeto._projeto": projeto,
            "_MOTORES_.GITS.git_ui": modulo(
                "_MOTORES_.GITS.git_ui",
                PainelGitHub=type("PainelGitHub", (), {}),
            ),
        }

        with mock.patch.dict(sys.modules, modulos, clear=False):
            spec = importlib.util.spec_from_file_location(
                "_MOTORES_.GITS",
                gits_path / "__init__.py",
                submodule_search_locations=[str(gits_path)],
            )
            pacote = importlib.util.module_from_spec(spec)
            sys.modules["_MOTORES_.GITS"] = pacote
            spec.loader.exec_module(pacote)

            self.assertIs(importlib.import_module("_MOTORES_.GITS"), pacote)
            from _MOTORES_.GITS import _projeto
            modulo_legado = importlib.import_module(
                "_MOTORES_.GITS._projeto"
            )
            modulo_canonico = importlib.import_module(
                "_MOTORES_.GITS.c__git_ui_projeto._projeto"
            )
            self.assertIs(_projeto, projeto)
            self.assertIs(modulo_legado, projeto)
            self.assertIs(modulo_canonico, projeto)


class TestContaGitHubCentral(unittest.TestCase):
    def test_persiste_escopos_reais_e_reseta_ao_substituir_token(self):
        with tempfile.TemporaryDirectory() as diretorio:
            pasta = Path(diretorio)
            with (
                mock.patch.object(git_config, "_PASTA", pasta),
                mock.patch.object(git_config, "_ARQUIVO", pasta / "github.json"),
                mock.patch.object(git_config, "_ARQUIVOS_LEGADOS", ()),
            ):
                cfg = git_config.ConfiguracaoGitHub()
                cfg.registrar_sessao("github_pat_test", "conta", "Conta")
                cfg.registrar_validacao_token(
                    True,
                    ["repo", "workflow"],
                    escopos_informados=True,
                    fine_grained=False,
                    status_http=200,
                )
                self.assertEqual(
                    cfg.acessos_token(),
                    {
                        "valido": True,
                        "escopos": ["repo", "workflow"],
                        "escopos_informados": True,
                        "fine_grained": False,
                        "status_http": 200,
                    },
                )

                cfg.registrar_sessao("novo-token", "conta", "Conta")
                self.assertIsNone(cfg.acessos_token()["valido"])
                self.assertEqual(cfg.acessos_token()["escopos"], [])

    def test_git_api_persiste_header_real_e_token_fine_grained_sem_header(self):
        configuracao = mock.Mock()
        configuracao.token = "github_pat_fine_grained"
        configuracao.login = "conta"
        configuracao.acessos_token.return_value = {
            "valido": True,
            "fine_grained": True,
        }
        resposta = mock.MagicMock()
        resposta.status = 200
        resposta.headers = {"X-OAuth-Scopes": "repo, workflow"}
        resposta.read.return_value = b'{"login":"conta"}'
        resposta.__enter__.return_value = resposta
        with (
            mock.patch.object(git_api, "config_github", return_value=configuracao),
            mock.patch.object(git_api.urllib.request, "urlopen", return_value=resposta),
        ):
            api = GitHubAPI()
            self.assertEqual(api.buscar_usuario(), {"login": "conta"})
        self.assertEqual(api.ultimo_scopes, {"repo", "workflow"})
        configuracao.registrar_validacao_token.assert_called_once_with(
            True,
            {"repo", "workflow"},
            escopos_informados=True,
            fine_grained=True,
            status_http=200,
            login="conta",
            token="github_pat_fine_grained",
        )

        configuracao.token = "github_pat_no_scope_header"
        resposta.headers = {}
        resposta.read.return_value = b'{"login":"conta"}'
        configuracao.registrar_validacao_token.reset_mock()
        with (
            mock.patch.object(git_api, "config_github", return_value=configuracao),
            mock.patch.object(git_api.urllib.request, "urlopen", return_value=resposta),
        ):
            api = GitHubAPI()
            self.assertEqual(api.buscar_usuario(), {"login": "conta"})
            self.assertTrue(api.validar_scopes({"repo", "workflow"}))
        self.assertIsNone(api.ultimo_scopes)
        self.assertEqual(configuracao.registrar_validacao_token.call_count, 2)
        configuracao.registrar_validacao_token.assert_called_with(
            True,
            None,
            escopos_informados=False,
            fine_grained=True,
            status_http=200,
            login="conta",
            token="github_pat_no_scope_header",
        )

    def test_validacao_manual_inclui_escopos_http_e_sinaliza_fine_grained(self):
        resposta = mock.MagicMock()
        resposta.headers = {}
        resposta.read.return_value = b'{"login":"conta","name":"Conta"}'
        resposta.status = 200
        resposta.__enter__.return_value = resposta
        with mock.patch(
            "urllib.request.urlopen",
            return_value=resposta,
        ):
            resultado = GerenciadorAuth.validar_token_manual(
                "github_pat_fine_grained"
            )
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["status_http"], 200)
        self.assertTrue(resultado["fine_grained"])
        self.assertFalse(resultado["escopos_informados"])
        self.assertEqual(resultado["escopos"], [])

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

    def test_release_git_remoto_usa_helper_autenticado_sem_expor_token(self):
        with tempfile.TemporaryDirectory() as diretorio:
            pasta = Path(diretorio)
            token = "token-privado-de-teste"
            with (
                mock.patch.object(git_config, "_PASTA", pasta),
                mock.patch.object(git_config, "_ARQUIVO", pasta / "github.json"),
                mock.patch.object(git_config, "_ARQUIVOS_LEGADOS", ()),
                mock.patch.object(git_config, "_inst", None),
                mock.patch.dict(os.environ, {"GIT_CONFIG_COUNT": "0"}),
            ):
                git_config.ConfiguracaoGitHub().registrar_sessao(
                    token, "conta-ativa", "Conta Ativa"
                )
                configuracao = git_config.config_github()
                git = GerenciadorGit()
                janela = SimpleNamespace(
                    _motor_loader=SimpleNamespace(
                        motor_ativo=lambda _nome: True
                    )
                )
                host = LegacyMainWindowExecutableHost(janela)
                resultado_git = ResultadoGit(True, "", "")
                with (
                    mock.patch.object(host, "_git_manager", return_value=git),
                    mock.patch.object(
                        git_config, "config_github", return_value=configuracao
                    ),
                    mock.patch.object(
                        git, "_executar", return_value=resultado_git
                    ) as executar,
                ):
                    resultado = host.run_git(
                        [
                            "ls-remote",
                            "--tags",
                            "git@github.com:henriqueliandro2-eng/cod-space.git",
                            "refs/tags/v0.1.11",
                        ],
                        str(pasta),
                        authenticated=True,
                    )

                self.assertTrue(resultado.ok)
                argumentos_git = executar.call_args.args[0]
                ambiente = executar.call_args.args[2]
                self.assertNotIn(token, argumentos_git)
                self.assertEqual(ambiente["GIT_TERMINAL_PROMPT"], "0")
                self.assertEqual(ambiente["GCM_INTERACTIVE"], "never")
                self.assertEqual(ambiente["GIT_CONFIG_COUNT"], "2")
                self.assertEqual(ambiente["GIT_CONFIG_KEY_0"], "credential.helper")
                self.assertEqual(ambiente["GIT_CONFIG_VALUE_0"], "")
                self.assertEqual(
                    ambiente["GIT_CONFIG_KEY_1"],
                    "http.https://github.com/.extraheader",
                )
                esperado = base64.b64encode(
                    f"x-access-token:{token}".encode("utf-8")
                ).decode("ascii")
                self.assertEqual(
                    ambiente["GIT_CONFIG_VALUE_1"],
                    f"AUTHORIZATION: basic {esperado}",
                )

    def test_sync_release_preserva_metadados_manualmente_configurados(self):
        with tempfile.TemporaryDirectory() as diretorio:
            raiz = Path(diretorio)
            arquivo_local = raiz / ".hen" / "executavel" / "executavel.json"
            arquivo_release = raiz / ".hen" / "release" / "release.json"
            arquivo_perfis = raiz / "_NUCLEO_" / "perfis_motores.json"
            arquivo_perfis.parent.mkdir(parents=True)
            arquivo_perfis.write_text("{}", encoding="utf-8")
            arquivo_local.parent.mkdir(parents=True)
            arquivo_release.parent.mkdir(parents=True)
            arquivo_local.write_text(
                json.dumps({
                    "nome": "nome-local",
                    "versao": "0.1.0",
                    "ponto_entrada": "src/app.py",
                    "icone": "assets/app.ico",
                    "console": True,
                    "hidden_imports": ["hidden_local"],
                    "collect_submodules": ["local_package"],
                    "collect_all": ["local_collect"],
                    "requirements_extra": ["local_extra"],
                    "add_data": [
                        {"origem": "assets/extra.json", "destino": "assets"}
                    ],
                }),
                encoding="utf-8",
            )
            arquivo_release.write_text(
                json.dumps({
                    "nome": "nome-manual",
                    "versao": "0.1.0",
                    "release_externo": True,
                    "repo_externo": "repo-manual",
                    "ponto_entrada": "old.py",
                    "icone": "old.ico",
                    "console": False,
                }),
                encoding="utf-8",
            )

            sincronizado = executavel_config.copiar_config_local_para_release(
                str(raiz)
            )

            self.assertEqual(sincronizado["nome"], "nome-manual")
            self.assertTrue(sincronizado["release_externo"])
            self.assertEqual(sincronizado["repo_externo"], "repo-manual")
            self.assertEqual(sincronizado["ponto_entrada"], "src/app.py")
            self.assertEqual(sincronizado["icone"], "assets/app.ico")
            self.assertTrue(sincronizado["console"])
            self.assertEqual(sincronizado["hidden_imports"], ["hidden_local"])
            self.assertEqual(
                sincronizado["collect_submodules"], ["local_package"]
            )
            self.assertEqual(
                sincronizado["collect_all"], ["local_collect", "local_extra"]
            )
            self.assertEqual(sincronizado["extra_deps"], ["local_extra"])
            self.assertIn(
                {"origem": "assets/extra.json", "destino": "assets"},
                sincronizado["add_data"],
            )
            self.assertIn(
                {
                    "origem": "_NUCLEO_/perfis_motores.json",
                    "destino": "_NUCLEO_",
                },
                sincronizado["add_data"],
            )

    def test_workflow_completa_dados_pyinstaller_e_perfis_motores(self):
        with tempfile.TemporaryDirectory() as diretorio:
            raiz = Path(diretorio)
            (raiz / "VERSION").write_text("0.1.0\n", encoding="utf-8")
            (raiz / "main.py").write_text("print('ok')\n", encoding="utf-8")
            (raiz / "_NUCLEO_" / "APP").mkdir(parents=True)
            (raiz / "_NUCLEO_" / "__init__.py").write_text(
                "", encoding="utf-8"
            )
            (raiz / "_NUCLEO_" / "APP" / "motor_loader.py").write_text(
                "", encoding="utf-8"
            )
            (raiz / "_NUCLEO_" / "perfis_motores.json").write_text(
                "{}", encoding="utf-8"
            )
            (raiz / "assets").mkdir()
            (raiz / "assets" / "app.json").write_text(
                "{}", encoding="utf-8"
            )
            pasta_local = raiz / ".hen" / "executavel"
            pasta_release = raiz / ".hen" / "release"
            pasta_local.mkdir(parents=True)
            pasta_release.mkdir(parents=True)
            (pasta_local / "executavel.json").write_text(
                json.dumps({
                    "collect_submodules": ["local_package"],
                    "hidden_imports": ["local_hidden"],
                    "collect_all": ["local_collect"],
                    "requirements_extra": ["local_extra"],
                    "add_data": [{
                        "origem": "assets/app.json",
                        "destino": "assets",
                    }],
                }),
                encoding="utf-8",
            )
            (pasta_release / "release.json").write_text(
                json.dumps({
                    "nome": "App",
                    "ponto_entrada": "main.py",
                    "requirements": [],
                    "collect_submodules": [],
                    "hidden_imports": [],
                    "collect_all": [],
                    "add_data": [],
                }),
                encoding="utf-8",
            )

            from _MOTORES_.EXECUTAVEL.release.gerador_workflow import (
                gerar_workflow_release,
            )

            gerar_workflow_release(str(raiz))
            release = json.loads(
                (pasta_release / "release.json").read_text(encoding="utf-8")
            )
            self.assertIn("local_package", release["collect_submodules"])
            self.assertIn("local_hidden", release["hidden_imports"])
            self.assertIn("local_collect", release["collect_all"])
            self.assertIn("local_extra", release["collect_all"])
            self.assertIn(
                {
                    "origem": "_NUCLEO_/perfis_motores.json",
                    "destino": "_NUCLEO_",
                },
                release["add_data"],
            )
            self.assertIn(
                {"origem": "assets/app.json", "destino": "assets"},
                release["add_data"],
            )
            build_ci = (pasta_release / "build_ci.py").read_text(
                encoding="utf-8"
            )
            self.assertIn('config.get("add_data", [])', build_ci)
            self.assertIn('config.get("extra_deps", [])', build_ci)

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


class TestAutenticacaoGitPorAmbiente(unittest.TestCase):
    def test_basic_auth_vai_ao_env_do_subprocess_sem_token_em_argv_ou_saida(self):
        token = "ghp_token_de_teste+/"
        b64 = base64.b64encode(
            f"x-access-token:{token}".encode("utf-8")
        ).decode("ascii")
        gerente = GerenciadorGit()

        with tempfile.TemporaryDirectory() as diretorio:
            sessao = SimpleNamespace(esta_logado=lambda: True, token=token)
            with (
                mock.patch.dict(os.environ, {"GIT_CONFIG_COUNT": "0"}),
                mock.patch.object(
                    gerente, "_operacao_usa_github", return_value=True
                ),
                mock.patch.object(
                    git_gerente.subprocess,
                    "run",
                    return_value=SimpleNamespace(
                        stdout="", stderr=f"error {token} {b64}", returncode=1
                    ),
                ) as subprocess_run,
                mock.patch.object(
                    git_config, "config_github", return_value=sessao
                ),
            ):
                resultado = gerente._executar_autenticado(
                    ["ls-remote", "https://github.com/owner/repo.git"],
                    diretorio,
                    token,
                )

        argumentos, = subprocess_run.call_args.args
        ambiente = subprocess_run.call_args.kwargs["env"]
        self.assertNotIn(token, argumentos)
        self.assertNotIn(b64, argumentos)
        self.assertEqual(ambiente["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(ambiente["GCM_INTERACTIVE"], "never")
        self.assertEqual(ambiente["GIT_CONFIG_COUNT"], "2")
        self.assertEqual(ambiente["GIT_CONFIG_KEY_0"], "credential.helper")
        self.assertEqual(ambiente["GIT_CONFIG_VALUE_0"], "")
        self.assertEqual(
            ambiente["GIT_CONFIG_KEY_1"],
            "http.https://github.com/.extraheader",
        )
        self.assertEqual(
            ambiente["GIT_CONFIG_VALUE_1"],
            f"AUTHORIZATION: basic {b64}",
        )
        self.assertEqual(subprocess_run.call_args.kwargs["cwd"], diretorio)

        self.assertNotIn(token, resultado.erro)
        self.assertNotIn(b64, resultado.erro)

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
            resultado = gerente._executar_autenticado(
                ["clone", "https://github.com/owner/repo.git", "/tmp/repo"],
                None,
                "",
            )

        self.assertFalse(chamadas)
        self.assertFalse(resultado.ok)
        self.assertEqual(
            resultado.erro, "Nenhuma conta GitHub autenticada ativa."
        )

    def test_host_lazy_real_manager_usa_token_ativo_e_cwd_do_repositorio(self):
        token = "token-conta-ativa-integration"
        with tempfile.TemporaryDirectory() as diretorio:
            pasta = Path(diretorio)
            privado = pasta / "hen-IDE"
            externo = pasta / "henIDE-release"
            privado.mkdir()
            externo.mkdir()
            with (
                mock.patch.object(git_config, "_PASTA", pasta / "dados"),
                mock.patch.object(
                    git_config, "_ARQUIVO", pasta / "dados" / "github.json"
                ),
                mock.patch.object(git_config, "_ARQUIVOS_LEGADOS", ()),
                mock.patch.object(git_config, "_inst", None),
                mock.patch.dict(os.environ, {"GIT_CONFIG_COUNT": "0"}),
            ):
                cfg = git_config.ConfiguracaoGitHub()
                cfg.registrar_sessao(token, "conta-ativa", "Conta Ativa")
                dummy_main_window = SimpleNamespace()
                host = LegacyMainWindowExecutableHost(dummy_main_window)
                self.assertFalse(hasattr(dummy_main_window, "_motor_loader"))

                verificacoes = []

                def executar_git(args, cwd, env=None, **_kwargs):
                    argumentos = list(args)
                    self.assertNotIn(token, argumentos)
                    b64 = base64.b64encode(
                        f"x-access-token:{token}".encode("utf-8")
                    ).decode("ascii")
                    self.assertEqual(env["GIT_CONFIG_KEY_0"], "credential.helper")
                    self.assertEqual(
                        env["GIT_CONFIG_KEY_1"],
                        "http.https://github.com/.extraheader",
                    )
                    self.assertEqual(
                        env["GIT_CONFIG_VALUE_1"],
                        f"AUTHORIZATION: basic {b64}",
                    )
                    verificacoes.append((Path(cwd), argumentos, dict(env)))
                    return ResultadoGit(ok=True, saida="", erro="")

                with (
                    mock.patch.object(
                        git_config, "config_github", return_value=cfg
                    ),
                    mock.patch.object(
                        GerenciadorGit, "_executar", side_effect=executar_git
                    ),
                ):
                    for cwd in (privado, externo):
                        resultado = host.run_git(
                            [
                                "ls-remote",
                                "--tags",
                                "https://github.com/owner/repo.git",
                                "refs/tags/v1.0.0",
                            ],
                            str(cwd),
                            authenticated=True,
                        )
                        self.assertTrue(resultado.ok)

                self.assertEqual(
                    [cwd for cwd, _args, _env in verificacoes],
                    [privado, externo],
                )

    def test_host_sem_conta_ativa_retorna_erro_sem_subprocess(self):
        janela_sem_loader = SimpleNamespace()
        host = LegacyMainWindowExecutableHost(janela_sem_loader)
        git = GerenciadorGit()
        sessao_vazia = SimpleNamespace(token="", esta_logado=lambda: False)
        with (
            mock.patch.object(host, "_git_manager", return_value=git),
            mock.patch.object(
                git_config, "config_github", return_value=sessao_vazia
            ),
            mock.patch.object(git, "_executar") as executar_git,
        ):
            resultado = host.run_git(
                ["ls-remote", "https://github.com/owner/repo.git"],
                ".",
                authenticated=True,
            )

        self.assertIsInstance(resultado, CapabilityUnavailable)
        self.assertEqual(
            resultado.message, "Nenhuma conta GitHub autenticada ativa."
        )
        executar_git.assert_not_called()

    def test_operacao_github_sem_token_explicito_usa_conta_ativa(self):
        token = "token-conta-ativa"
        gerente = GerenciadorGit()
        sessao = SimpleNamespace(esta_logado=lambda: True, token=token)

        def executar(args, pasta, env=None, **kwargs):
            b64 = base64.b64encode(
                f"x-access-token:{token}".encode("utf-8")
            ).decode("ascii")
            self.assertNotIn(token, args)
            self.assertEqual(
                env["GIT_CONFIG_VALUE_1"],
                f"AUTHORIZATION: basic {b64}",
            )
            return ResultadoGit(ok=True, saida="", erro="")

        with (
            mock.patch.dict(os.environ, {"GIT_CONFIG_COUNT": "0"}),
            mock.patch.object(gerente, "_operacao_usa_github", return_value=True),
            mock.patch.object(gerente, "_executar", side_effect=executar),
            mock.patch.object(git_config, "config_github", return_value=sessao),
        ):
            resultado = gerente._executar_autenticado(
                ["push", "origin", "main"], ".", "token-capturado-antigo"
            )

        self.assertTrue(resultado.ok)

    def test_autenticacao_git_acrescenta_config_env_existente(self):
        token = "token-com-config-existente"
        b64 = base64.b64encode(
            f"x-access-token:{token}".encode("utf-8")
        ).decode("ascii")
        gerente = GerenciadorGit()
        sessao = SimpleNamespace(esta_logado=lambda: True, token=token)
        chamadas = []

        with (
            mock.patch.dict(
                os.environ,
                {
                    "GIT_CONFIG_COUNT": "1",
                    "GIT_CONFIG_KEY_0": "safe.directory",
                    "GIT_CONFIG_VALUE_0": "*",
                },
            ),
            mock.patch.object(
                gerente, "_operacao_usa_github", return_value=True
            ),
            mock.patch.object(
                gerente,
                "_executar",
                side_effect=lambda args, pasta, env=None, **kwargs: (
                    chamadas.append((args, pasta, dict(env or {})))
                    or ResultadoGit(ok=True, saida="", erro="")
                ),
            ),
            mock.patch.object(git_config, "config_github", return_value=sessao),
        ):
            resultado = gerente._executar_autenticado(
                ["ls-remote", "https://github.com/owner/repo.git"],
                ".",
                token,
            )

        self.assertTrue(resultado.ok)
        ambiente = chamadas[0][2]
        self.assertEqual(ambiente["GIT_CONFIG_COUNT"], "3")
        self.assertEqual(ambiente["GIT_CONFIG_KEY_1"], "credential.helper")
        self.assertEqual(ambiente["GIT_CONFIG_VALUE_1"], "")
        self.assertEqual(
            ambiente["GIT_CONFIG_KEY_2"],
            "http.https://github.com/.extraheader",
        )
        self.assertEqual(
            ambiente["GIT_CONFIG_VALUE_2"],
            f"AUTHORIZATION: basic {b64}",
        )

    def test_preflight_permite_ignore_abaixo_do_limite_com_aviso(self):
        gerente = GerenciadorGit()
        analise = {
            "ok": True,
            "commits": [{
                "hash_completo": "abc123",
                "arquivos_ignorados": ["segredo-local.txt"],
                "arquivos_bloqueados": [{
                    "caminho": "segredo-local.txt",
                    "tamanho_bytes": LIMITE_ARQUIVO_GIT_GRANDE_BYTES - 1,
                    "motivos": ["Ignore Global"],
                }],
                "arquivos_pesados": [],
            }],
        }
        with mock.patch.object(
            gerente, "commits_pendentes", return_value=analise
        ):
            resultado = gerente._validar_ignorados_pendentes(
                ".", "ignore-global"
            )

        self.assertTrue(resultado.ok)
        self.assertTrue(
            resultado.saida.startswith(
                "Aviso: os commits pendentes contêm arquivos listados no "
                ".gitignore / Ignore Global"
            )
        )
        self.assertIn("segredo-local.txt", resultado.saida)
        self.assertNotIn("100 MB", resultado.saida)

    def test_preflight_bloqueia_arquivo_individual_no_limite_com_tamanho(self):
        gerente = GerenciadorGit()
        analise = {
            "ok": True,
            "commits": [{
                "hash_completo": "abc123",
                "arquivos_ignorados": [],
                "arquivos_bloqueados": [{
                    "caminho": "artefatos/pacote.bin",
                    "tamanho_bytes": LIMITE_ARQUIVO_GIT_GRANDE_BYTES,
                    "motivos": ["> 100 MB"],
                }],
                "arquivos_pesados": [{
                    "caminho": "artefatos/pacote.bin",
                    "tamanho_bytes": LIMITE_ARQUIVO_GIT_GRANDE_BYTES,
                }],
            }],
        }
        with mock.patch.object(
            gerente, "commits_pendentes", return_value=analise
        ):
            resultado = gerente._validar_ignorados_pendentes(
                ".", "ignore-global"
            )

        self.assertFalse(resultado.ok)
        self.assertIn("artefatos/pacote.bin", resultado.erro)
        self.assertIn(
            f"{LIMITE_ARQUIVO_GIT_GRANDE_BYTES:,} bytes",
            resultado.erro,
        )
        self.assertNotIn("ignorados ou acima", resultado.erro)

    def test_push_seletivo_encaminha_push_ao_executor_autenticado(self):
        gerente = GerenciadorGit()
        sucesso = ResultadoGit(ok=True, saida="enviado", erro="")
        with (
            mock.patch.object(
                gerente,
                "_arquivo_ignore_global",
                return_value=("ignore", ""),
            ),
            mock.patch.object(
                gerente,
                "limpar_cache_ignore_global",
                return_value=sucesso,
            ),
            mock.patch.object(
                gerente,
                "_validar_ignorados_pendentes",
                return_value=sucesso,
            ),
            mock.patch.object(
                gerente,
                "_executar",
                return_value=ResultadoGit(ok=True, saida="main", erro=""),
            ),
            mock.patch.object(
                gerente,
                "_executar_autenticado",
                return_value=sucesso,
            ) as autenticado,
        ):
            resultado = gerente.enviar_ate_versao(
                "/projeto", "token-capturado", "abc123"
            )
        self.assertTrue(resultado.ok)
        autenticado.assert_called_once()
        self.assertEqual(
            autenticado.call_args.args[0],
            ["push", "origin", "abc123:main"],
        )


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
