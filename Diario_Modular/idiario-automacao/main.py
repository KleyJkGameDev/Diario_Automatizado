#!/usr/bin/env python3
"""Ponto de entrada da Automação Modular do i-Diário."""
import os
import sys

from src.cli import main
from src.core.erros import traduzir_excecao
from src.core.ui import print_alerta, print_status

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print_status("\nInterrompido pelo usuário.", "dim")
        sys.exit(0)
    except Exception as exc:
        if os.environ.get("IDIARIO_DEBUG") == "1":
            raise
        titulo, msg, dica = traduzir_excecao(exc)
        print_alerta(titulo, msg, dica, nivel="erro")
        sys.exit(1)
