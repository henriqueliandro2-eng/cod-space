import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest import mock


RAIZ = Path(__file__).resolve().parents[1]


def _carregar_modulo(nome, caminho):
    spec = importlib.util.spec_from_file_location(nome, caminho)
    modulo = importlib.util.module_from_spec(spec)
    sys.modules[nome] = modulo
    spec.loader.exec_module(modulo)
    return modulo


class TestFechamentoSeguroAba(unittest.TestCase):
    def test_indice_invalido_e_widget_nulo_nao_removem_aba(self):
        modulos = {
            "PySide6": types.ModuleType("PySide6"),
            "PySide6.QtWidgets": types.ModuleType("PySide6.QtWidgets"),
            "PySide6.QtCore": types.ModuleType("PySide6.QtCore"),
            "PySide6.QtGui": types.ModuleType("PySide6.QtGui"),
            "_NUCLEO_.APP.motor_loader": types.ModuleType(
                "_NUCLEO_.APP.motor_loader"
            ),
            "_NUCLEO_.APP.painel_motor_indisponivel": types.ModuleType(
                "_NUCLEO_.APP.painel_motor_indisponivel"
            ),
            "_NUCLEO_.contratos": types.ModuleType("_NUCLEO_.contratos"),
            "CONFIGURA_.gerenciador_tema": types.ModuleType(
                "CONFIGURA_.gerenciador_tema"
            ),
            "CONFIGURA_": types.ModuleType("CONFIGURA_"),
        }

        class QtObject:
            pass

        class Signal:
            def __init__(self, *_args):
                pass

        modulos["PySide6.QtWidgets"].QTabWidget = QtObject
        modulos["PySide6.QtWidgets"].QMessageBox = QtObject
        modulos["PySide6.QtCore"].Signal = Signal
        modulos["PySide6.QtCore"].Qt = types.SimpleNamespace(
            TopRightCorner=0
        )
        modulos["PySide6.QtCore"].QSize = QtObject
        modulos["PySide6.QtCore"].QSignalBlocker = QtObject
        modulos["PySide6.QtGui"].QIcon = QtObject
        modulos["_NUCLEO_.APP.motor_loader"].MotorLoader = QtObject
        modulos[
            "_NUCLEO_.APP.painel_motor_indisponivel"
        ].PainelMotorIndisponivel = QtObject
        modulos["_NUCLEO_.contratos"].EditorHost = QtObject
        modulos["_NUCLEO_.contratos"].MotorIndisponivel = QtObject
        modulos[
            "CONFIGURA_.gerenciador_tema"
        ].tema_global = lambda: QtObject()
        modulos["CONFIGURA_"].resolver_icone_arquivo = lambda _ext: ("", "")

        with mock.patch.dict(sys.modules, modulos, clear=False):
            tab_widget = _carregar_modulo(
                "_test_tab_widget",
                RAIZ / "_NUCLEO_" / "APP" / "tab_widget.py",
            )

        fake = mock.Mock()
        fake.count.return_value = 0
        tab_widget.TabWidget.fechar_aba(fake, -1)
        fake.widget.assert_not_called()
        fake.removeTab.assert_not_called()

        fake.reset_mock()
        fake.count.return_value = 1
        fake.widget.return_value = None
        tab_widget.TabWidget.fechar_aba(fake, 0)
        fake.widget.assert_called_once_with(0)
        fake.removeTab.assert_not_called()


class TestEncerramentoSeguroQProcess(unittest.TestCase):
    def test_terminate_wait_kill_wait_antes_da_destruicao(self):
        pty_backend = _carregar_modulo(
            "_test_pty_backend",
            RAIZ / "_MOTORES_" / "TERMINAIS" / "pty_backend.py",
        )

        class ProcessoFake:
            NotRunning = 0

            def __init__(self):
                self.running = True
                self.pid = 1234
                self.waits = []
                self.terminate_calls = 0
                self.kill_calls = 0

            def state(self):
                return 1 if self.running else self.NotRunning

            def terminate(self):
                self.terminate_calls += 1

            def kill(self):
                self.kill_calls += 1
                self.running = False

            def waitForFinished(self, timeout):
                self.waits.append(timeout)

        processo = ProcessoFake()
        backend = pty_backend.PtyBackend(system="Windows")
        backend._mode = "qprocess"
        backend.process = processo
        backend._taskkill = mock.Mock(return_value=True)
        backend._aguardar_windows = mock.Mock()

        backend.encerrar_arvore()

        self.assertEqual(processo.terminate_calls, 1)
        self.assertEqual(processo.kill_calls, 1)
        self.assertEqual(processo.waits, [1000, 3000])
        self.assertTrue(backend._closed)


if __name__ == "__main__":
    unittest.main()
