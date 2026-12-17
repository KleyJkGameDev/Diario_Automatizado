#!/usr/bin/env python3
"""Empacota a Automação i-Diário em executável único (.exe no Windows) via PyInstaller."""
import subprocess
import sys


def main():
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--console",
        "--name", "idiario-automacao",
        "--collect-all", "rich",
        "--hidden-import", "openpyxl",
        "main.py",
    ]
    print("Executando:", " ".join(cmd))
    res = subprocess.run(cmd)
    if res.returncode == 0:
        print("\nExecutável gerado em: dist/idiario-automacao(.exe)")
        print("Lembre-se: o Chromium do Playwright continua sendo instalado via 'playwright install chromium'.")
    sys.exit(res.returncode)


if __name__ == "__main__":
    main()
