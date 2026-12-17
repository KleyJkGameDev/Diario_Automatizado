"""Utilitários de datas, dias letivos e detecção de restrições de calendário."""
import re
from datetime import date, timedelta


class DiaNaoLetivoError(RuntimeError):
    """Sinaliza que o i-Diário recusou a data por não ser dia letivo."""


class DataFuturaError(RuntimeError):
    """Sinaliza que o i-Diário recusou a data por ser posterior à data atual."""


def eh_erro_dia_nao_letivo(msg: str) -> bool:
    t = (msg or "").lower()
    return any(p in t for p in (
        "deve ser um dia letivo",
        "não é um dia letivo",
        "dia não letivo",
        "nao e um dia letivo",
        "dia nao letivo",
    ))


def eh_erro_data_futura(msg: str) -> bool:
    t = (msg or "").lower()
    return "deve ser igual ou antes de" in t or "data futura" in t


def fmt(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def parse_data(s: str) -> date:
    """Aceita DD/MM/AAAA ou AAAA-MM-DD."""
    s = (s or "").strip()
    m_br = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", s)
    if m_br:
        return date(int(m_br.group(3)), int(m_br.group(2)), int(m_br.group(1)))
    m_iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m_iso:
        return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
    raise ValueError(f"Data inválida (use DD/MM/AAAA ou AAAA-MM-DD): {s!r}")


def parse_data_br_em_texto(s: str):
    m = re.search(r"(\d{2})/(\d{2})/(\d{4})", s or "")
    if not m:
        return None
    return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))


def data_limite_segura(ate_arg, fim_periodo: date, limitar_hoje: bool = True) -> date:
    """Se --ate não for passado, usa min(hoje, fim) quando limitar_hoje=True."""
    if ate_arg:
        return parse_data(ate_arg)
    if limitar_hoje:
        return min(date.today(), fim_periodo)
    return fim_periodo


def datas_de_aula(nome_disciplina: str, inicio: date, fim: date, horario: dict, nao_letivos: dict) -> list:
    out, d = [], inicio
    while d <= fim:
        if d not in nao_letivos and any(n == nome_disciplina for n, _ in horario.get(d.weekday(), [])):
            out.append(d)
        d += timedelta(days=1)
    return out
