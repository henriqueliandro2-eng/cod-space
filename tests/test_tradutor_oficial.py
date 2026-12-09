import importlib
import unittest

from _MOTORES_.TRADUTOR import (
    CONTEXTOS_SUPORTADOS,
    definir_traducao_ativa,
    traduzir,
    traducao_ativa,
)
from _MOTORES_.TRADUTOR._motor import _traduzir_str
from _MOTORES_.TRADUTOR.tradutor_erros import (
    CONTEXTOS_SUPORTADOS as CONTEXTOS_FACHADA,
)


class TestContextosOficiais(unittest.TestCase):
    def setUp(self):
        self.traducao_anterior = traducao_ativa()
        definir_traducao_ativa(True)
        _traduzir_str.cache_clear()

    def tearDown(self):
        definir_traducao_ativa(self.traducao_anterior)
        _traduzir_str.cache_clear()

    def test_contextos_editor_traduzem_diagnostico_e_preservam_codigo(self):
        contextos = (
            "EDITORES/Regua",
            "EDITORES/Tooltip",
            "EDITORES/Lint",
            "EDITORES/Outline",
        )
        for contexto in contextos:
            with self.subTest(contexto=contexto):
                resultado = traduzir(
                    "SyntaxError: invalid syntax (E501)", contexto=contexto
                )
                self.assertIn("Erro de sintaxe", resultado)
                self.assertIn("E501", resultado)

    def test_editor_preserva_variaveis_tipos_backticks_e_assinaturas(self):
        erro = traduzir(
            "NameError: name `cliente_id` is not defined",
            contexto="editores/tooltip/hover",
        )
        self.assertIn("Erro de nome", erro)
        self.assertIn("`cliente_id`", erro)

        diagnostico = traduzir(
            "invalid type in def calcular(valor: Optional[int]) -> Union[str, None]",
            contexto="EDITORES/Lint",
        )
        self.assertIn("tipo inválido", diagnostico.casefold())
        self.assertIn(
            "def calcular(valor: Optional[int]) -> Union[str, None]",
            diagnostico,
        )

        tipos = traduzir(
            "expected Callable, not Any (F401 W291)",
            contexto="EDITORES/Outline",
        )
        for token in ("Callable", "Any", "F401", "W291"):
            self.assertIn(token, tipos)

    def test_terminal_run_traduz_excecoes_e_preserva_stdout_comum(self):
        resultado = traduzir(
            "NameError: name 'cliente_id' is not defined",
            contexto="TERMINAIS/Run/saída",
        )
        self.assertIn("Erro de nome", resultado)
        self.assertIn("'cliente_id'", resultado)

        ambiente = traduzir(
            "ZeroDivisionError: division by zero",
            contexto="AMBIENTE_python",
        )
        self.assertIn("Erro de divisão por zero", ambiente)

        saida_usuario = "The value is 7; print('keep this text')"
        self.assertEqual(
            traduzir(saida_usuario, contexto="TERMINAIS/Run"),
            saida_usuario,
        )
        texto_literal = "print('Return None')"
        self.assertEqual(
            traduzir(texto_literal, contexto="TERMINAIS/Run"),
            texto_literal,
        )
        self.assertEqual(
            traduzir("Return None", contexto="TERMINAIS/Run"),
            "Retorna None",
        )

    def test_terminal_run_incorpora_fragmentos_pydoc(self):
        texto = (
            "Help on built-in function print in module builtins:\n"
            "Return None"
        )
        resultado = traduzir(texto, contexto="TERMINAIS/Run")
        self.assertIn("Ajuda sobre função embutida", resultado)
        self.assertIn("print", resultado)
        self.assertIn("Retorna None", resultado)

    def test_terminal_shell_preserva_prompts_comandos_flags_e_valores(self):
        prompt = (
            "PS C:\\Users\\ana> Get-ChildItem -Path C:\\Users\\ana\\arquivo.txt\n"
            "$env:PATH\n"
            ">>> def calcular(valor: int) -> str:\n"
        )
        self.assertEqual(
            traduzir(prompt, contexto="terminais/powershell"),
            prompt,
        )

        mensagem = traduzir(
            "Access is denied for $env:PATH at C:\\Users\\ana\\arquivo.txt "
            "with -Param",
            contexto="TERMINAIS",
        )
        self.assertIn("acesso negado", mensagem.casefold())
        for token in ("$env:PATH", "C:\\Users\\ana\\arquivo.txt", "-Param"):
            self.assertIn(token, mensagem)

    def test_git_traduz_operacao_e_preserva_identificadores(self):
        mensagem = traduzir(
            "fatal: not a git repository\n"
            "On branch feature/minha-branch\n"
            "refs/heads/feature/minha-branch --force "
            "0123456789abcdef0123456789abcdef01234567\n"
            "+++ b/src/arquivo.py\n"
            "@@ -1,2 +1,2 @@",
            contexto="GITHUB/actions",
        )
        self.assertIn("não é um repositório git", mensagem.casefold())
        for token in (
            "feature/minha-branch",
            "refs/heads/feature/minha-branch",
            "--force",
            "0123456789abcdef0123456789abcdef01234567",
            "+++ b/src/arquivo.py",
            "@@ -1,2 +1,2 @@",
        ):
            self.assertIn(token, mensagem)

    def test_executavel_traduz_build_e_preserva_artefatos(self):
        mensagem = traduzir(
            "Building EXE from dist\\hen.exe completed successfully. "
            "--onefile version 2.4.1",
            contexto="EXECUTAVEL/build",
        )
        self.assertIn("concluída com sucesso", mensagem.casefold())
        for token in ("dist\\hen.exe", "--onefile", "2.4.1"):
            self.assertIn(token, mensagem)

    def test_contextos_publicos_cache_e_import_legado(self):
        esperados = {
            "EDITOR",
            "EDITORES/Regua",
            "EDITORES/Tooltip",
            "EDITORES/Lint",
            "EDITORES/Outline",
            "TERMINAL_RUN",
            "TERMINAIS/Run",
            "AMBIENTE_python",
            "TERMINAL_SHELL",
            "TERMINAIS/PowerShell",
            "TERMINAIS",
            "GIT",
            "GITS",
            "GITHUB",
            "EXECUTAVEL",
        }
        self.assertTrue(esperados.issubset(set(CONTEXTOS_SUPORTADOS)))
        self.assertIs(CONTEXTOS_FACHADA, CONTEXTOS_SUPORTADOS)

        contexto = "EDITORES/Tooltip"
        mensagem = "SyntaxError: invalid syntax"
        traduzir(mensagem, contexto=contexto)
        hits_antes = _traduzir_str.cache_info().hits
        traduzir(mensagem, contexto="editor/tooltip/extra")
        self.assertGreater(_traduzir_str.cache_info().hits, hits_antes)

        legado = importlib.import_module(
            "COMPARTILHADO_.TRADUZIR.tradutor_erros"
        )
        self.assertIs(legado.traduzir, traduzir)
        self.assertEqual(legado.traduzir(
            "SyntaxError: invalid syntax", contexto="EDITORES/Regua"
        ), traduzir("SyntaxError: invalid syntax", contexto="EDITORES/Regua"))


if __name__ == "__main__":
    unittest.main()
