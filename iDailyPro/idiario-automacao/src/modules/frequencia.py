"""Módulo de lançamento de Frequência com % de faltas configurável (inclui 0%)."""
import csv
import random
import sys
import time
from datetime import date, timedelta
from pathlib import Path

from src.core.browser import import_playwright
from src.core.calendario import (
    data_limite_segura,
    eh_erro_data_futura,
    eh_erro_dia_nao_letivo,
    fmt,
)
from src.core.config_loader import ConfigProjeto
from src.core.erros import ErroSessao, ErroValidacao
from src.core.ui import criar_progresso, log_item, print_resumo, print_secao, print_status, print_tabela
from src.modules.planilha import ler_faltas_reais_xlsx

JS_FREQ_PREENCHER = """
([dataBr, discId, aulas]) => {
  const $ = window.jQuery;
  const dt = document.querySelector('#daily_frequency_frequency_date');
  dt.value = dataBr;
  dt.dispatchEvent(new Event('input', {bubbles: true}));
  dt.dispatchEvent(new Event('change', {bubbles: true}));
  $('#daily_frequency_discipline_id').select2('val', String(discId)).trigger('change');
  $('#class_numbers').select2('val', aulas).trigger('change');
  return {
    data: dt.value,
    disc: $('#daily_frequency_discipline_id').select2('val'),
    aulas: $('#class_numbers').select2('val'),
  };
}
"""

JS_FREQ_MARCAR = """
(faltosos) => {
  const set = new Set(faltosos.map(String));
  let marcados = 0;
  document.querySelectorAll('tr.nested-fields').forEach(tr => {
    const sid = tr.querySelector('input[name$="[student_id]"]').value;
    const falta = set.has(sid);
    tr.querySelectorAll('input[type=checkbox][data-id="checkbox-id"]').forEach(cb => {
      if (cb.checked === falta) { cb.click(); }
      if (falta) marcados++;
    });
  });
  return marcados;
}
"""

JS_FREQ_ESTADO = """
() => {
  const rows = [...document.querySelectorAll('tr.nested-fields')];
  const ausentes = [];
  rows.forEach(tr => {
    const sid = tr.querySelector('input[name$="[student_id]"]').value;
    const cbs = [...tr.querySelectorAll('input[type=checkbox][data-id="checkbox-id"]')];
    if (cbs.length && cbs.every(c => !c.checked)) ausentes.push(sid);
  });
  const nr = document.querySelector('#new_record');
  return {alunos: rows.length, ausentes, novo: nr ? nr.value : null};
}
"""


def gerar_agenda_frequencia(cfg: ConfigProjeto, ate: date) -> list:
    agenda = []
    d = cfg.inicio
    while d <= min(cfg.fim, ate):
        if d.weekday() in cfg.horario and d not in cfg.nao_letivos:
            for comp, aulas in cfg.horario[d.weekday()]:
                if comp in cfg.disciplinas:
                    agenda.append((d, comp, aulas))
        d += timedelta(days=1)
    return agenda


def sortear_faltas_por_dia(cfg: ConfigProjeto, agenda: list, faltas_pct: float, rng) -> dict:
    prob = max(0.0, min(100.0, float(faltas_pct))) / 100.0
    dias = sorted({a[0] for a in agenda})
    if prob == 0.0 or not cfg.alunos_faltosos_ids:
        return {d: set() for d in dias}
    return {d: {sid for sid in cfg.alunos_faltosos_ids if rng.random() < prob} for d in dias}


def lancar_frequencia_item(page, cfg: ConfigProjeto, d: date, comp: str, aulas: list, faltosos: set, args):
    disc_id = cfg.disciplinas[comp]["disc_id"]
    page.goto(f"{cfg.base_url}/diario-de-frequencia/novo", wait_until="domcontentloaded")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com 'login'")
    page.wait_for_selector("#daily_frequency_frequency_date")
    page.wait_for_timeout(600)

    page.evaluate(
        "(c)=>{const $=window.jQuery; const el=$('#daily_frequency_classroom_id');"
        "if(!el.val()) el.select2('val', String(c)).trigger('change');}",
        cfg.classroom_id,
    )

    ret = page.evaluate(JS_FREQ_PREENCHER, [fmt(d), disc_id, aulas])
    page.wait_for_timeout(400)
    if ret["data"] != fmt(d) or str(ret["disc"]) != str(disc_id) \
            or sorted(map(int, ret["aulas"] or [])) != sorted(aulas):
        return "ERRO", f"campos não preenchidos: {ret}"

    page.click("input[type=submit][value='Carregar']")
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(500)

    if page.locator("tr.nested-fields").count() == 0:
        msg = " ".join(page.locator("#flash-messages .alert").all_inner_texts()).strip()
        if eh_erro_dia_nao_letivo(msg):
            return "PULADO_NAO_LETIVO", msg
        if eh_erro_data_futura(msg):
            return "PARADO_DATA_FUTURA", msg
        return "ERRO", f"lista de alunos não carregou: {msg or 'sem mensagem'}"

    estado = page.evaluate(JS_FREQ_ESTADO)
    if estado["novo"] == "false" and not args.sobrescrever:
        return "PULADO", "frequência já lançada (use --sobrescrever)"

    page.evaluate(JS_FREQ_MARCAR, sorted(faltosos))
    estado = page.evaluate(JS_FREQ_ESTADO)
    esperado = {str(s) for s in faltosos}
    if set(estado["ausentes"]) != esperado:
        return "ERRO", f"conferência falhou: esperado {sorted(esperado)} / marcado {estado['ausentes']}"

    page.click("input[type=submit][value='Salvar']")
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(800)
    erros = page.locator(".alert-danger:visible").all_inner_texts()
    if erros:
        txt_err = " ".join(erros).strip()[:200]
        if eh_erro_dia_nao_letivo(txt_err):
            return "PULADO_NAO_LETIVO", txt_err
        if eh_erro_data_futura(txt_err):
            return "PARADO_DATA_FUTURA", txt_err
        return "ERRO", txt_err
    return "OK", f"faltas={len(esperado)}"


def cmd_frequencia(cfg: ConfigProjeto, args):
    arq_faltas = getattr(args, "arquivo_faltas", None)
    if not arq_faltas and not (0.0 <= args.faltas_pct <= 100.0):
        raise ErroValidacao("--faltas-pct deve estar entre 0 e 100.", "Informe um valor numérico de 0 a 100 (ex.: 0 para nenhuma falta).")
    ate = data_limite_segura(args.ate, cfg.fim, cfg.limite_data_hoje)
    agenda = gerar_agenda_frequencia(cfg, ate)
    rng = random.Random(args.seed)

    if arq_faltas:
        faltas_plan = ler_faltas_reais_xlsx(Path(arq_faltas))
        faltas = {d: faltas_plan.get(d, set()) for d in sorted({a[0] for a in agenda})}
        origem_lbl = f"planilha {Path(arq_faltas).name}"
    else:
        faltas = sortear_faltas_por_dia(cfg, agenda, args.faltas_pct, rng)
        origem_lbl = f"prob. {args.faltas_pct:g}%"

    total_faltas = sum(len(v) for v in faltas.values())
    print_secao(f"Frequência — {cfg.periodo}º Período")

    if not args.execute:
        dias_ord = sorted(faltas)
        linhas = []
        for d in dias_ord:
            itens = "  ·  ".join(f"{c} {a}" for dd, c, a in agenda if dd == d)
            linhas.append([fmt(d), ["seg", "ter", "qua", "qui", "sex", "sab"][d.weekday()], itens, len(faltas[d])])
        print_tabela(
            f"{len(agenda)} lançamentos em {len(faltas)} dias letivos (até {fmt(ate)})",
            [("Data", "cyan", "left"), ("Dia", "dim", "left"), ("Aulas", "white", "left"), ("Faltas", "dim", "right")],
            linhas,
            caption=f"Modo DRY-RUN  •  Origem: {origem_lbl}  •  Total de faltas: {total_faltas}",
        )
        return

    if not cfg.state_file.exists():
        raise ErroSessao("Sessão de login não encontrada.", "Rode primeiro: python main.py login (ou opção 1 no menu).")

    log_path = cfg.logs_dir / f"log_frequencia_{cfg.periodo}p.csv"
    feitos_prev = set()
    if log_path.exists():
        with log_path.open(encoding="utf-8") as f:
            feitos_prev = {(r["data"], r["componente"]) for r in csv.DictReader(f, delimiter=";") if r["status"] == "OK"}

    ok_cnt = pul_cnt = err_cnt = 0
    with import_playwright()() as p:
        b = p.chromium.launch(headless=not args.headed)
        c = b.new_context(storage_state=str(cfg.state_file))
        page = c.new_page()
        page.set_default_timeout(15000)

        novo_log = not log_path.exists()
        with log_path.open("a", newline="", encoding="utf-8") as lf, criar_progresso() as prog:
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "componente", "aulas", "status", "detalhe"])
            task = prog.add_task("Lançando frequência", total=len(agenda))
            feitos, erros_seq = 0, 0
            dias_nao_letivos_detectados = set()
            for d, comp, aulas in agenda:
                if (fmt(d), comp) in feitos_prev:
                    pul_cnt += 1
                    prog.update(task, advance=1)
                    continue
                if d in dias_nao_letivos_detectados:
                    log_item("PULADO_NAO_LETIVO", fmt(d), comp, "dia não letivo")
                    lw.writerow([fmt(d), comp, ",".join(map(str, aulas)), "PULADO_NAO_LETIVO", "dia não letivo no calendário"])
                    pul_cnt += 1
                    prog.update(task, advance=1)
                    lf.flush()
                    continue
                if args.limit and feitos >= args.limit:
                    break
                try:
                    status, det = lancar_frequencia_item(page, cfg, d, comp, aulas, faltas[d], args)
                except Exception as e:
                    status, det = "ERRO", str(e)[:200]
                if status == "PULADO_NAO_LETIVO":
                    dias_nao_letivos_detectados.add(d)
                    log_item("PULADO_NAO_LETIVO", fmt(d), comp, "dia não letivo (pulando restante do dia)")
                    pul_cnt += 1
                elif status == "PARADO_DATA_FUTURA":
                    log_item("PARADO_DATA_FUTURA", fmt(d), comp, "data futura recusada pelo sistema")
                    lw.writerow([fmt(d), comp, ",".join(map(str, aulas)), status, det])
                    lf.flush()
                    break
                else:
                    log_item(status, fmt(d), comp, f"aulas {aulas} ({det})")
                lw.writerow([fmt(d), comp, ",".join(map(str, aulas)), status, det])
                lf.flush()
                prog.update(task, advance=1)
                if status == "OK":
                    ok_cnt += 1
                    feitos += 1
                    erros_seq = 0
                elif status == "PULADO":
                    pul_cnt += 1
                elif status == "ERRO":
                    err_cnt += 1
                    erros_seq += 1
                    if erros_seq >= 3:
                        print_status("Abortando: 3 erros consecutivos.", "erro")
                        break
                time.sleep(0.5)
        b.close()

    print_resumo(
        "Resumo — Frequência",
        [("OK", ok_cnt), ("Pulados", pul_cnt), ("Erros", err_cnt), ("Origem", origem_lbl)],
        nota_rodape=f"Log salvo em {log_path}",
    )
