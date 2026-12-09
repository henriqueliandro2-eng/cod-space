import subprocess
import sys
import unittest
from pathlib import Path


_IMPORT_SMOKE = r'''
import importlib
import sys
import types

try:
    from PySide6.QtCore import QObject
    import qtawesome
except (ImportError, OSError):
    for name in tuple(sys.modules):
        if name == "PySide6" or name.startswith("PySide6.") \
                or name == "qtawesome" or name.startswith("qtawesome."):
            del sys.modules[name]

    class EnumValue:
        def __getattr__(self, _name):
            return EnumValue()
        def __or__(self, _other):
            return EnumValue()
        def __and__(self, _other):
            return EnumValue()

    class BoundSignal:
        def connect(self, *_args, **_kwargs):
            pass
        def emit(self, *_args, **_kwargs):
            pass
        def disconnect(self, *_args, **_kwargs):
            pass

    class SignalDescriptor:
        def __get__(self, _obj, _owner):
            return BoundSignal()

    def Signal(*_args, **_kwargs):
        return SignalDescriptor()

    def Slot(*_args, **_kwargs):
        return lambda function: function

    class QtMeta(type):
        def __getattr__(cls, _name):
            return EnumValue()

    class QtObject(metaclass=QtMeta):
        def __init__(self, *_args, **_kwargs):
            pass
        def __getattr__(self, _name):
            return lambda *_args, **_kwargs: None

    class QtStubModule(types.ModuleType):
        def __getattr__(self, name):
            if name == "Qt":
                return EnumValue()
            if name == "Signal":
                return Signal
            if name == "Slot":
                return Slot
            if name == "Property":
                return property
            if name.startswith("Q"):
                return QtMeta(name, (QtObject,), {})
            raise AttributeError(name)

    pyside = types.ModuleType("PySide6")
    pyside.__path__ = []
    sys.modules["PySide6"] = pyside
    for suffix in (
        "QtCore", "QtWidgets", "QtGui", "QtNetwork", "QtSvg",
        "QtPrintSupport", "QtWebEngineWidgets", "QtWebChannel",
    ):
        module = QtStubModule(f"PySide6.{suffix}")
        setattr(pyside, suffix, module)
        sys.modules[module.__name__] = module

    shiboken = types.ModuleType("shiboken6")
    shiboken.isValid = lambda _obj: True
    shiboken.delete = lambda _obj: None
    sys.modules["shiboken6"] = shiboken

    qtawesome = types.ModuleType("qtawesome")
    qtawesome.icon = lambda *_args, **_kwargs: QtObject()
    qtawesome.load_font = lambda *_args, **_kwargs: None
    sys.modules["qtawesome"] = qtawesome

from _MOTORES_.GITS.git_config import ConfiguracaoGitHub
from _MOTORES_.GITS.git_autentica import GerenciadorAuth
from _MOTORES_.GITS.git_api import GitHubAPI
from _MOTORES_.GITS.git_gerente import GerenciadorGit
import _NUCLEO_.APP.Boas_Vindas.janela_picker
import _MOTORES_.GITS.c__git_ui_projeto._projeto
from _MOTORES_.EXECUTAVEL.release import processo_release
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock
import COMPARTILHADO_.versionamento as versionamento

instances = (
    ConfiguracaoGitHub(),
    GerenciadorAuth(),
    GitHubAPI(),
    GerenciadorGit(),
)
assert [type(instance).__name__ for instance in instances] == [
    "ConfiguracaoGitHub", "GerenciadorAuth", "GitHubAPI", "GerenciadorGit"
]
print("GitHub and Launcher imports/instances OK")

class ReleaseHost:
    def __init__(self):
        self.calls = []
    def github_session_available(self):
        return True
    def git_has_repository(self, _path):
        return True
    def github_repository_url(self, _path):
        return "https://github.com/example/project.git"
    def github_missing_scopes(self, _scopes):
        return []
    def git_branch(self, _path):
        return "main"
    def run_git(self, arguments, _path, authenticated=False):
        self.calls.append((list(arguments), authenticated))
        return SimpleNamespace(ok=True, saida="", erro="")

with TemporaryDirectory() as temporary:
    root = Path(temporary)
    (root / "VERSION").write_text("v0.1.11\n", encoding="utf-8")
    release_dir = root / ".hen" / "release"
    release_dir.mkdir(parents=True)
    (release_dir / "release.json").write_text(
        '{"nome":"Aplicativo","versao":"0.1.11"}', encoding="utf-8"
    )
    host = ReleaseHost()
    thread = processo_release.ProcessoReleaseThread(
        str(root), "v0.1.11", ["release.json"], host
    )
    with (
        mock.patch.object(processo_release, "atualizar_readme_release"),
        mock.patch.object(
            versionamento, "obter_versao_atual", return_value="v0.1.11"
        ),
        mock.patch.object(versionamento, "comparar_versoes", return_value=0),
    ):
        thread.run()

remote_calls = [
    (arguments, authenticated)
    for arguments, authenticated in host.calls
    if arguments and arguments[0] in {"ls-remote", "fetch", "pull", "push"}
]
assert remote_calls and all(authenticated for _, authenticated in remote_calls)
assert any(arguments[0] == "ls-remote" for arguments, _ in remote_calls)
assert any(arguments[0] == "push" for arguments, _ in remote_calls)
print("Release tag lookup and push use authenticated Git")
'''


class TestApplicationImportSmoke(unittest.TestCase):
    def test_imports_and_instantiates_real_github_modules_and_launcher(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-c", _IMPORT_SMOKE],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=90,
        )
        self.assertEqual(
            result.returncode,
            0,
            msg=f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
        )
        self.assertIn("GitHub and Launcher imports/instances OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
