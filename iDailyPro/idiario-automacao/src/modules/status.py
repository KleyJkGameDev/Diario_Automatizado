"""Painel de auditoria (status): compara o planejado em config/ com os logs locais ou com o i-Diário ao vivo."""
import csv
import sys
from pathlib import Path

from src.core.browser import import_playwright
from src.core.calendario import data_limite_segura, fmt
from src.core.config_loader import ConfigProjeto
from src.core.erros import ErroSessao
from src.core.ui import (
    criar_progresso,
    print_alerta,
    print_resumo,
    print_secao,
    print_status,
    print_tabela,
)
from src.modules.avaliacoes import existentes_avaliacoes, montar_lista_avaliacoes
from src.modules.conteudos import existentes_conteudos, montar_plano_conteudos
from src.modules.frequencia import gerar_agenda_frequencia


def _contar_ok_csv(path: Path, colunas_chave: tuple) -> int:
    if not path.exists():
        return 0
    chaves = set()
    with path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter=";"):
            if (row.get("status") or "").strip().upper() == "OK":
                chaves.add(tuple((row.get(c) or "").strip() for c in colunas_chave))
    return len(chaves)


def coletar_status_offline(cfg: ConfigProjeto, ate=None) -> list:
    dt_ate = data_limite_segura(ate, cfg.fim, cfg.limite_data_hoje)
    avals = montar_lista_avaliacoes(cfg)
    plano, _ = montar_plano_conteudos(cfg, dt_ate)
    agenda = gerar_agenda_frequencia(cfg, dt_ate)

    ok_aval = _contar_ok_csv(cfg.logs_dir / f"log_avaliacoes_{cfg.periodo}p.csv", ("data", "disciplina", "descricao"))
    ok_notas = _contar_ok_csv(cfg.logs_dir / f"log_notas_{cfg.periodo}p.csv", ("data", "disciplina", "descricao"))
    ok_cont = _contar_ok_csv(cfg.logs_dir / f"log_conteudos_{cfg.periodo}p.csv", ("data", "disciplina"))
    ok_freq = _contar_ok_csv(cfg.logs_dir / f"log_frequencia_{cfg.periodo}p.csv", ("data", "componente"))

    return [
        {"modulo": "Avaliações Numéricas", "planejado": len(avals), "lancado": min(ok_aval, len(avals)), "fonte": "log local"},
        {"modulo": "Notas (Diário)", "planejado": len(avals), "lancado": min(ok_notas, len(avals)), "fonte": "log local"},
        {"modulo": f"Conteúdos (até {fmt(dt_ate)})", "planejado": len(plano), "lancado": min(ok_cont, len(plano)), "fonte": "log local"},
        {"modulo": f"Frequência (até {fmt(dt_ate)})", "planejado": len(agenda), "lancado": min(ok_freq, len(agenda)), "fonte": "log local"},
    ]


def coletar_status_online(cfg: ConfigProjeto, ate=None, headed: bool = False) -> list:
    if not cfg.state_file.exists():
        raise ErroSessao("Sessão de login não encontrada para consulta ao vivo.", "Rode primeiro: python main.py login (ou opção 1 no menu).")

    dt_ate = data_limite_segura(ate, cfg.fim, cfg.limite_data_hoje)
    avals = montar_lista_avaliacoes(cfg)
    plano, _ = montar_plano_conteudos(cfg, dt_ate)
    agenda = gerar_agenda_frequencia(cfg, dt_ate)

    with import_playwright()() as p:
        b = p.chromium.launch(headless=not headed)
        c = b.new_context(storage_state=str(cfg.state_file))
        page = c.new_page()
        page.set_default_timeout(15000)

        with criar_progresso() as prog:
            task = prog.add_task("Consultando i-Diário (Avaliações)", total=2)
            ja_avals = existentes_avaliacoes(page, cfg)
            avals_ok = sum(1 for it in avals if (it["disciplina"], fmt(it["data"]), it["descricao"].lower()) in ja_avals)
            prog.update(task, advance=1, description="Consultando i-Diário (Conteúdos)")
            ja_conts = existentes_conteudos(page, cfg)
            conts_ok = sum(1 for r in plano if (r["disciplina"], fmt(r["data"])) in ja_conts)
            prog.update(task, advance=1)

        b.close()

    ok_notas = _contar_ok_csv(cfg.logs_dir / f"log_notas_{cfg.periodo}p.csv", ("data", "disciplina", "descricao"))
    ok_freq = _contar_ok_csv(cfg.logs_dir / f"log_frequencia_{cfg.periodo}p.csv", ("data", "componente"))

    return [
        {"modulo": "Avaliações Numéricas", "planejado": len(avals), "lancado": avals_ok, "fonte": "i-Diário (ao vivo)"},
        {"modulo": "Notas (Diário)", "planejado": len(avals), "lancado": min(ok_notas, len(avals)), "fonte": "log local"},
        {"modulo": f"Conteúdos (até {fmt(dt_ate)})", "planejado": len(plano), "lancado": conts_ok, "fonte": "i-Diário (ao vivo)"},
        {"modulo": f"Frequência (até {fmt(dt_ate)})", "planejado": len(agenda), "lancado": min(ok_freq, len(agenda)), "fonte": "log local"},
    ]


def cmd_status(cfg: ConfigProjeto, args):
    modo = "Online (i-Diário)" if args.online else "Offline (logs locais)"
    encerrado = cfg.periodo_encerrado()
    cor_sec = "bold bright_red" if encerrado else "bold white"
    tag_st = " [ENCERRADO]" if encerrado else " [ABERTO]"
    print_secao(f"Painel de Auditoria — {cfg.periodo}º Período{tag_st} ({modo})", estilo=cor_sec)

    if args.online:
        print_status("Consultando registros existentes no i-Diário...", "info")
        linhas_raw = coletar_status_online(cfg, ate=args.ate, headed=args.headed)
    else:
        linhas_raw = coletar_status_offline(cfg, ate=args.ate)

    linhas = []
    total_plan = total_lanc = total_pend = 0
    for item in linhas_raw:
        plan = item["planejado"]
        lanc = item["lancado"]
        pend = max(0, plan - lanc)
        pct = int(round((lanc / plan) * 100)) if plan > 0 else 100
        total_plan += plan
        total_lanc += lanc
        total_pend += pend

        if pend == 0:
            pend_fmt = "[dim]0[/]"
            st_fmt = "[bold bright_green]✓ Completo[/]"
            pct_fmt = "[bold bright_green]100%[/]"
        elif encerrado:
            pend_fmt = f"[bold bright_red]{pend}[/]"
            st_fmt = f"[bold bright_red]✕ {pend} pendente(s) (encerrado)[/]"
            pct_fmt = f"[bold bright_red]{pct}%[/]"
        else:
            pend_fmt = f"[bold yellow]{pend}[/]"
            st_fmt = f"[bold yellow]• {pend} pendente(s)[/]"
            pct_fmt = f"[yellow]{pct}%[/]"

        linhas.append([item["modulo"], plan, lanc, pend_fmt, pct_fmt, st_fmt, item["fonte"]])

    print_tabela(
        "",
        [
            ("Módulo", "bold white", "left"),
            ("Planejado", "dim", "right"),
            ("Lançado", "cyan", "right"),
            ("Pendente", "white", "right"),
            ("Progresso", "white", "right"),
            ("Situação", "white", "left"),
            ("Fonte", "dim", "left"),
        ],
        linhas,
    )

    pct_geral = int(round((total_lanc / total_plan) * 100)) if total_plan > 0 else 100
    nivel_res = "ok" if total_pend == 0 else ("erro" if encerrado else "aviso")
    prazo_txt = f"Prazo de lançamentos: até {fmt(cfg.fim_lancamento)}" if cfg.fim_lancamento else f"Fim do período: {fmt(cfg.fim)}"
    print_resumo(
        "Resumo da Auditoria",
        [
            ("Progresso", f"{pct_geral}% ({total_lanc}/{total_plan})"),
            ("Pendências", total_pend),
            ("Período", f"{cfg.periodo}º ({'ENCERRADO' if encerrado else 'ABERTO'})"),
        ],
        nota_rodape=f"{prazo_txt}  ·  Use 'python main.py status --online' para conferir direto no servidor.",
        nivel=nivel_res,
    )
