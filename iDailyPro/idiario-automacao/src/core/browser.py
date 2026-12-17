"""Camada de automação de navegador (Playwright Sync API) e rastreamento XHR seguro."""
import json
import re
import time
from urllib.parse import parse_qsl, urlencode, urlsplit


def import_playwright():
    try:
        from playwright.sync_api import sync_playwright
        return sync_playwright
    except ImportError:
        from src.core.erros import ErroDependencia
        raise ErroDependencia(
            "Biblioteca 'playwright' não instalada.",
            "Rode: pip install -r requirements.txt && playwright install chromium",
        )


def sanitizar_url(u: str) -> str:
    try:
        sp = urlsplit(str(u))
        sensiveis = {"authenticity_token", "csrf", "token", "signature", "x-amz-signature", "x-amz-credential"}
        qs = [
            (k, "[REDACTED]" if any(s in k.lower() for s in sensiveis) else v[:80])
            for k, v in parse_qsl(sp.query, keep_blank_values=True)
        ]
        q = urlencode(qs)
        return f"{sp.path}{'?' + q if q else ''}"
    except Exception:
        return "[url-invalida]"


def esperar_ajax(page, timeout: int = 15000, pausa_inicial_ms: int = 200):
    if pausa_inicial_ms > 0:
        page.wait_for_timeout(pausa_inicial_ms)
    try:
        page.wait_for_function("() => !window.jQuery || window.jQuery.active === 0", timeout=timeout)
    except Exception:
        pass


class RastreadorPagina:
    """Coleta erros de console e respostas XHR (incluindo /conteudos.json) sem expor segredos."""

    def __init__(self, page):
        self.console_erros = []
        self.rede = []
        self.ultimos_conteudos_xhr = {}
        page.on("console", self._on_console)
        page.on("pageerror", self._on_pageerror)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_requestfailed)

    def limpar(self):
        self.console_erros.clear()
        self.rede.clear()
        self.ultimos_conteudos_xhr.clear()

    def _on_console(self, msg):
        try:
            if msg.type in ("error", "warning"):
                self.console_erros.append({"tipo": msg.type, "texto": (msg.text or "")[:300]})
                if len(self.console_erros) > 25:
                    self.console_erros.pop(0)
        except Exception:
            pass

    def _on_pageerror(self, err):
        try:
            self.console_erros.append({"tipo": "pageerror", "texto": str(err)[:300]})
            if len(self.console_erros) > 25:
                self.console_erros.pop(0)
        except Exception:
            pass

    def _on_response(self, resp):
        try:
            req = resp.request
            if req.resource_type in ("xhr", "fetch", "document"):
                resumo = None
                if req.resource_type in ("xhr", "fetch"):
                    try:
                        ctype = (resp.headers.get("content-type") or "").lower()
                        if any(k in ctype for k in ("json", "html", "javascript", "text")):
                            raw = resp.text()
                            if "/conteudos.json" in resp.url and resp.status == 200:
                                try:
                                    parsed = json.loads(raw)
                                    if isinstance(parsed, dict) and isinstance(parsed.get("contents"), list):
                                        qs_dict = dict(parse_qsl(urlsplit(resp.url).query))
                                        self.ultimos_conteudos_xhr[
                                            (str(qs_dict.get("discipline_id", "")), str(qs_dict.get("date", "")))
                                        ] = parsed["contents"]
                                except Exception:
                                    pass
                            resumo = re.sub(
                                r'authenticity_token["\'\s:=]+[^"\'&\s<>]+',
                                'authenticity_token=[REDACTED]',
                                raw,
                            )[:240].strip()
                    except Exception:
                        resumo = None
                self.rede.append({
                    "metodo": req.method,
                    "tipo": req.resource_type,
                    "url": sanitizar_url(resp.url),
                    "status": resp.status,
                    "amostra": resumo,
                })
                if len(self.rede) > 30:
                    self.rede.pop(0)
        except Exception:
            pass

    def _on_requestfailed(self, req):
        try:
            if req.resource_type in ("xhr", "fetch", "document"):
                self.rede.append({
                    "metodo": req.method,
                    "tipo": req.resource_type,
                    "url": sanitizar_url(req.url),
                    "status": "FAILED",
                    "amostra": str(req.failure)[:200] if req.failure else "failed",
                })
        except Exception:
            pass


def executar_com_retry(fn, tentativas: int = 3, espera_s: float = 1.5, nao_repetir: tuple = ()):
    """Executa fn() com retentativa automática em falhas transitórias de rede/timeout."""
    ultimo_erro = None
    for tentativa in range(1, max(1, tentativas) + 1):
        try:
            return fn()
        except Exception as e:
            if nao_repetir and isinstance(e, nao_repetir):
                raise
            msg = str(e).lower()
            if "sessão expirada" in msg or "sessao expirada" in msg:
                raise
            ultimo_erro = e
            if tentativa < tentativas:
                time.sleep(espera_s * tentativa)
    raise ultimo_erro
