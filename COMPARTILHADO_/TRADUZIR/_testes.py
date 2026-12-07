"""Compatibilidade: encaminha a execução dos testes ao motor oficial."""

from _MOTORES_.TRADUTOR._testes import main


if __name__ == "__main__":
    raise SystemExit(main())
