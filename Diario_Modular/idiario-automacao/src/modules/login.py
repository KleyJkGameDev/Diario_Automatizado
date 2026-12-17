"""Módulo de autenticação e gravação de sessão local do i-Diário."""
import json
import os
import sys
from pathlib import Path

from src.core.browser import import_playwright
from src.core.erros import ErroValidacao
from src.core.ui import perguntar, print_secao, print_status


def cmd_login(config_dir_str: str, args):
    cdir = Path(config_dir_str)
    perfil_path = cdir / "perfil.json"
    existente = {}
    if perfil_path.exists():
        try:
            existente = json.loads(perfil_path.read_text(encoding="utf-8"))
        except Exception:
            existente = {}

    print_secao("Login no i-Diário")
    base_url = (getattr(args, "url", None) or os.environ.get("DIARIO_URL") or existente.get("base_url") or "").strip().rstrip("/")
    if not base_url or "SEU-MUNICIPIO" in base_url:
        base_url = perguntar("URL base do i-Diário (ex.: https://idiario.semed.bacabal.ma.gov.br)").rstrip("/")
    if not base_url:
        raise ErroValidacao("URL base do i-Diário não informada.", "Ex.: https://idiario.semed.bacabal.ma.gov.br")

    state_file = Path(existente.get("state_file", "estado_login.json"))
    print_status(f"Abrindo navegador em {base_url}...", "info")
    with import_playwright()() as p:
        b = p.chromium.launch(headless=False)
        c = b.new_context()
        pg = c.new_page()
        pg.goto(base_url)
        perguntar("Faça login no navegador (perfil Professor) e pressione Enter aqui", "")
        c.storage_state(path=str(state_file))
        b.close()
        print_status(f"Sessão salva em {state_file}", "ok")
