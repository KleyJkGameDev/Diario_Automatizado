#!/usr/bin/env python3
"""
Automação de frequência - i-Diário (ambiente de TESTE)
Turma 2° ETAPA-NÍVEL I | período 18/08/2026 a 27/10/2026

Uso:
    pip install playwright && playwright install chromium
    python lancar_frequencia.py --url https://SEU-DOMINIO-DO-DIARIO --listar
    python lancar_frequencia.py --url https://SEU-DOMINIO-DO-DIARIO --teste     # só a 1ª data, sem salvar
    python lancar_frequencia.py --url https://SEU-DOMINIO-DO-DIARIO --limite 1  # salva SÓ 1 e confere
    python lancar_frequencia.py --url https://SEU-DOMINIO-DO-DIARIO             # roda tudo

Opções úteis: --seed 42 (sorteio reproduzível), --prob 0.5, --sobrescrever, --devagar
"""
import argparse
import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

# --------------------------------------------------------------------------
# CONFIGURAÇÃO
# --------------------------------------------------------------------------
INICIO = date(2026, 8, 18)
FIM = date(2026, 10, 27)

# Feriados / recessos no período (nacionais, MA e Santa Inês-MA).
# Santa Inês: municipais caem em 21/01 e 14/03; estadual MA em 28/07 -> fora do período.
NAO_LETIVOS = {
    date(2026, 9, 7): "Independência do Brasil",
    date(2026, 10, 12): "Nossa Sra. Aparecida",
    date(2026, 10, 15): "Dia do Professor (recesso escolar usual - remova se houve aula)",
}

# ids dos componentes no i-Diário
DISC = {
    "Arte": 18, "Ciências": 15, "Ensino Religioso": 19, "Filosofia": 21,
    "Geografia": 17, "História": 16, "Língua Portuguesa": 13, "Matemática": 14,
}

# weekday(): segunda=0 ... sexta=4  ->  lista de (componente, [aulas])
HORARIO = {
    0: [("Matemática", [1, 2]), ("Língua Portuguesa", [3, 4])],
    1: [("Geografia", [1, 2]), ("Ensino Religioso", [3]), ("Língua Portuguesa", [4, 5])],
    2: [("História", [1, 2]), ("Ciências", [3, 4])],
    3: [("Matemática", [1, 2]), ("História", [3]), ("Filosofia", [4])],
    4: [("Ciências", [1]), ("Geografia", [2]), ("Arte", [3]), ("Ensino Religioso", [4])],
}

# Alunos que faltam (student_id): seq 2, 6, 7, 9, 14, 15, 19
ALUNOS_FALTOSOS = {
    8173: "Flávio Correia Pinheiro",
    18001: "Karliane de Paula Silva",
    18779: "Marcelina Santos Silva",
    14331: "Maria das Dores Cardoso Silva",
    8199: "Maria do Socorro Silva",
    14332: "Raimunda Barbosa da Silva",
    18983: "Rosimary Lima Sousa",
}

PERIODO = 3          # daily_frequency[period] da sua tela
CLASSROOM_ID = 743   # 2° ETAPA-NÍVEL I
LOG = Path("log_frequencia.csv")
PROFILE_DIR = Path("perfil_navegador")   # guarda o login entre execuções


# --------------------------------------------------------------------------
# AGENDA
# --------------------------------------------------------------------------
def gerar_agenda():
    """[(data, componente, [aulas]), ...] já sem feriados."""
    agenda = []
    d = INICIO
    while d <= FIM:
        if d.weekday() in HORARIO and d not in NAO_LETIVOS:
            for comp, aulas in HORARIO[d.weekday()]:
                agenda.append((d, comp, aulas))
        d += timedelta(days=1)
    return agenda


def sortear_faltas(agenda, prob, rng):
    """Sorteia 1x por aluno por DIA; vale para todas as aulas do dia."""
    faltas_dia = {}
    for d in sorted({a[0] for a in agenda}):
        faltas_dia[d] = {sid for sid in ALUNOS_FALTOSOS if rng.random() < prob}
    return faltas_dia


def ja_feitos():
    if not LOG.exists():
        return set()
    with LOG.open(encoding="utf-8") as f:
        return {(r["data"], r["componente"]) for r in csv.DictReader(f) if r["status"] == "OK"}


def registrar(d, comp, aulas, status, detalhe=""):
    novo = not LOG.exists()
    with LOG.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if novo:
            w.writerow(["data", "componente", "aulas", "status", "detalhe"])
        w.writerow([d.strftime("%d/%m/%Y"), comp, ",".join(map(str, aulas)), status, detalhe])


# --------------------------------------------------------------------------
# NAVEGADOR
# --------------------------------------------------------------------------
JS_PREENCHER = """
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

JS_MARCAR_FALTAS = """
(faltosos) => {
  const set = new Set(faltosos.map(String));
  let marcados = 0;
  document.querySelectorAll('tr.nested-fields').forEach(tr => {
    const sid = tr.querySelector('input[name$="[student_id]"]').value;
    const falta = set.has(sid);
    tr.querySelectorAll('input[type=checkbox][data-id="checkbox-id"]').forEach(cb => {
      if (cb.checked === falta) { cb.click(); }   // click dispara os eventos do site
      if (falta) marcados++;
    });
  });
  return marcados;
}
"""

JS_ESTADO = """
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


def lancar(page, base, d, comp, aulas, faltosos, args):
    page.goto(f"{base}/diario-de-frequencia/novo", wait_until="domcontentloaded")
    page.wait_for_selector("#daily_frequency_frequency_date")
    page.wait_for_timeout(600)

    # Escola/Turma já vêm preenchidas pelo perfil; se a turma não estiver, define:
    page.evaluate(
        "(c)=>{const $=window.jQuery; const el=$('#daily_frequency_classroom_id');"
        "if(!el.val()) el.select2('val', String(c)).trigger('change');}", CLASSROOM_ID)

    ret = page.evaluate(JS_PREENCHER, [d.strftime("%d/%m/%Y"), DISC[comp], aulas])
    page.wait_for_timeout(400)
    if ret["data"] != d.strftime("%d/%m/%Y") or str(ret["disc"]) != str(DISC[comp]) \
            or sorted(map(int, ret["aulas"] or [])) != sorted(aulas):
        return "ERRO", f"campos não preenchidos como esperado: {ret}"

    page.click("input[type=submit][value='Carregar']")
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(500)

    if page.locator("tr.nested-fields").count() == 0:
        msg = " ".join(page.locator("#flash-messages .alert").all_inner_texts()).strip()
        return "ERRO", f"lista de alunos não carregou: {msg or 'sem mensagem'}"

    estado = page.evaluate(JS_ESTADO)
    if estado["novo"] == "false" and not args.sobrescrever:
        return "PULADO", "frequência já lançada (use --sobrescrever)"

    page.evaluate(JS_MARCAR_FALTAS, sorted(faltosos))
    estado = page.evaluate(JS_ESTADO)
    esperado = {str(s) for s in faltosos}
    if set(estado["ausentes"]) != esperado:
        return "ERRO", f"conferência falhou: esperado {sorted(esperado)} / marcado {estado['ausentes']}"

    if args.teste:
        page.screenshot(path="teste_frequencia.png", full_page=True)
        return "TESTE", f"não salvou; faltas={sorted(esperado)}; screenshot teste_frequencia.png"

    page.click("input[type=submit][value='Salvar']")
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(800)
    erros = page.locator(".alert-danger:visible").all_inner_texts()
    if erros:
        return "ERRO", " ".join(erros).strip()[:200]

    # Conferência: reabre o mesmo lançamento e compara o que o sistema gravou.
    page.goto(f"{base}/diario-de-frequencia/novo", wait_until="domcontentloaded")
    page.wait_for_selector("#daily_frequency_frequency_date")
    page.wait_for_timeout(600)
    page.evaluate(JS_PREENCHER, [d.strftime("%d/%m/%Y"), DISC[comp], aulas])
    page.wait_for_timeout(400)
    page.click("input[type=submit][value='Carregar']")
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(500)
    gravado = page.evaluate(JS_ESTADO)
    if gravado["novo"] != "false" or set(gravado["ausentes"]) != esperado:
        return "ERRO", f"CONFERÊNCIA PÓS-SALVAR FALHOU: gravado={gravado} esperado={sorted(esperado)}"
    return "OK", f"faltas={len(esperado)} (conferido no sistema)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="endereço base do diário, ex.: https://seudominio.com.br")
    ap.add_argument("--listar", action="store_true", help="só mostra a agenda e sai")
    ap.add_argument("--teste", action="store_true", help="processa só a 1ª entrada, sem salvar")
    ap.add_argument("--prob", type=float, default=0.5, help="chance de falta por aluno/dia")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--sobrescrever", action="store_true")
    ap.add_argument("--devagar", action="store_true")
    ap.add_argument("--limite", type=int, default=None, help="salva só N lançamentos e para")
    ap.add_argument("--continuar", action="store_true", help="não parar no primeiro erro")
    args = ap.parse_args()

    agenda = gerar_agenda()
    rng = random.Random(args.seed)
    faltas = sortear_faltas(agenda, args.prob, rng)

    if args.listar:
        print(f"{len(agenda)} lançamentos em {len(faltas)} dias letivos")
        for d in sorted(faltas):
            itens = "; ".join(f"{c} {a}" for dd, c, a in agenda if dd == d)
            print(f"{d:%d/%m/%Y} {['seg','ter','qua','qui','sex'][d.weekday()]} | {itens} | faltas: {len(faltas[d])}")
        print("\nIgnorados:", {k.strftime('%d/%m'): v for k, v in NAO_LETIVOS.items()})
        return
    if not args.url:
        sys.exit("Informe --url")

    base = args.url.rstrip("/")
    feitos = ja_feitos()
    feitos_agora = 0
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(PROFILE_DIR), headless=False, slow_mo=250 if args.devagar else 0,
            viewport={"width": 1366, "height": 900})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(base)
        input("\nFaça o login no navegador (selecione o perfil de Professor) e aperte ENTER aqui... ")

        for d, comp, aulas in agenda:
            if (d.strftime("%d/%m/%Y"), comp) in feitos:
                continue
            try:
                status, det = lancar(page, base, d, comp, aulas, faltas[d], args)
            except PWTimeout as e:
                status, det = "ERRO", f"timeout: {e}"
            except Exception as e:  # noqa
                status, det = "ERRO", str(e)[:200]
            print(f"{d:%d/%m/%Y} {comp:<18} aulas {aulas}: {status} {det}")
            registrar(d, comp, aulas, status, det)
            if args.teste:
                break
            if status == "OK":
                feitos_agora += 1
                if args.limite and feitos_agora >= args.limite:
                    print(f"Limite de {args.limite} lançamento(s) atingido.")
                    break
            elif status == "ERRO" and not args.continuar:
                print("Parando no primeiro erro (use --continuar para ignorar).")
                break
        ctx.close()


if __name__ == "__main__":
    main()
