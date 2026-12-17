"""Módulo de criação de Avaliações Numéricas (/avaliacoes/novo)."""
import csv
import re
import sys
import time

from src.core.browser import esperar_ajax, import_playwright
from src.core.calendario import fmt
from src.core.config_loader import ConfigProjeto
from src.core.erros import ErroSessao
from src.core.ui import criar_progresso, criar_spinner, log_item, print_resumo, print_secao, print_status, print_tabela


def montar_lista_avaliacoes(cfg: ConfigProjeto, peso_padrao: int = None) -> list:
    itens = []
    for disc, lista in cfg.provas.items():
        if disc not in cfg.disciplinas:
            continue
        disc_id = cfg.disciplinas[disc]["disc_id"]
        for pd, tipo in lista:
            desc = tipo[0].upper() + tipo[1:]
            peso = peso_padrao if peso_padrao is not None else cfg.pesos_provas.get((disc, pd, tipo.lower()), 1)
            itens.append(dict(data=pd, disciplina=disc, disc_id=disc_id, descricao=desc, peso=peso))
    itens.sort(key=lambda x: (x["data"], x["disciplina"]))
    return itens


def existentes_avaliacoes(page, cfg: ConfigProjeto) -> set:
    achados, n = set(), 1
    while n <= 30:
        page.goto(f"{cfg.base_url}/avaliacoes?page={n}")
        if "/usuarios/" in page.url:
            raise RuntimeError("Sessão expirada: rode novamente com 'login'")
        page.wait_for_selector("#resources-tbody", state="attached")
        linhas = page.locator("#resources-tbody tr")
        if linhas.count() == 0:
            break
        for i in range(linhas.count()):
            tds = linhas.nth(i).locator("td")
            if tds.count() < 6:
                continue
            disc = re.sub(r"\s*\(EJAI\)", "", tds.nth(2).inner_text().strip())
            data_s = tds.nth(3).inner_text().strip()
            desc = tds.nth(5).inner_text().strip().lower()
            achados.add((disc, data_s, desc))
        if page.locator("ul.pagination a[rel='next']").count() == 0:
            break
        n += 1
    return achados


def lancar_avaliacao(page, cfg: ConfigProjeto, item: dict):
    page.goto(f"{cfg.base_url}/avaliacoes/novo", wait_until="domcontentloaded")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com 'login'")
    page.wait_for_selector("#new_avaliation", state="attached", timeout=15000)
    page.wait_for_selector("#avaliation_test_date", state="visible", timeout=15000)

    page.evaluate("""([discId, dataBr, desc, peso, gradeId]) => {
        const $ = window.jQuery;
        $('#avaliation_discipline_id').select2('val', String(discId)).trigger('change');
        const dt = document.querySelector('#avaliation_test_date');
        dt.value = dataBr;
        dt.dispatchEvent(new Event('input', {bubbles: true}));
        dt.dispatchEvent(new Event('change', {bubbles: true}));
        document.querySelector('#avaliation_description').value = desc;
        const pw = document.querySelector('#avaliation_weight');
        pw.value = String(peso);
        pw.dispatchEvent(new Event('input', {bubbles: true}));
        pw.dispatchEvent(new Event('change', {bubbles: true}));
        const gr = $('#avaliation_grade_ids');
        if (!gr.val()) gr.select2('val', [String(gradeId)]).trigger('change');
    }""", [item["disc_id"], fmt(item["data"]), item["descricao"], item["peso"], cfg.grade_id])
    esperar_ajax(page, pausa_inicial_ms=300)

    page.click("input[type=submit][value='Salvar']")
    page.wait_for_load_state("networkidle", timeout=20000)

    erros = page.locator("#flash-messages .alert-danger, .has-error, .help-inline, .error").all_inner_texts()
    erros = [e.strip() for e in erros if e.strip()]
    if erros or page.url.rstrip("/").endswith("/novo"):
        raise RuntimeError("falha ao salvar avaliação: " + (" | ".join(erros) or "permaneceu em /novo"))


def cmd_avaliacoes(cfg: ConfigProjeto, args):
    itens = montar_lista_avaliacoes(cfg, peso_padrao=args.peso)
    print_secao(f"Avaliações Numéricas — {cfg.periodo}º Período")

    if not args.execute:
        print_tabela(
            f"{len(itens)} avaliações planejadas",
            [("Data", "cyan", "left"), ("Disciplina", "bold white", "left"), ("Descrição", "white", "left"), ("Peso", "dim", "right")],
            [[fmt(it["data"]), it["disciplina"], it["descricao"], it["peso"]] for it in itens],
            caption="Modo DRY-RUN — nenhum registro foi enviado ao i-Diário.",
        )
        return

    if not cfg.state_file.exists():
        raise ErroSessao("Sessão de login não encontrada.", "Rode primeiro: python main.py login (ou opção 1 no menu).")

    ok_cnt = pul_cnt = err_cnt = 0
    with import_playwright()() as p:
        b = p.chromium.launch(headless=not args.headed)
        c = b.new_context(storage_state=str(cfg.state_file))
        page = c.new_page()
        page.set_default_timeout(15000)
        with criar_spinner("Verificando avaliações já existentes no i-Diário..."):
            ja = existentes_avaliacoes(page, cfg)
        print_status(f"{len(ja)} avaliações já existentes no sistema (serão puladas se idênticas).", "dim")

        log_path = cfg.logs_dir / f"log_avaliacoes_{cfg.periodo}p.csv"
        novo_log = not log_path.exists()
        with log_path.open("a", newline="", encoding="utf-8") as lf, criar_progresso() as prog:
            task = prog.add_task("Criando avaliações", total=len(itens))
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "disciplina", "descricao", "status", "detalhe"])
            feitos, erros_seq = 0, 0
            for it in itens:
                chave = (it["disciplina"], fmt(it["data"]), it["descricao"].lower())
                if chave in ja:
                    lw.writerow([fmt(it["data"]), it["disciplina"], it["descricao"], "PULADO", "já existe"])
                    pul_cnt += 1
                    prog.update(task, advance=1)
                    continue
                if args.limit and feitos >= args.limit:
                    break
                try:
                    lancar_avaliacao(page, cfg, it)
                    lw.writerow([fmt(it["data"]), it["disciplina"], it["descricao"], "OK", ""])
                    log_item("OK", fmt(it["data"]), it["disciplina"], it["descricao"])
                    ok_cnt += 1
                    erros_seq = 0
                except Exception as e:
                    lw.writerow([fmt(it["data"]), it["disciplina"], it["descricao"], "ERRO", str(e)])
                    log_item("ERRO", fmt(it["data"]), it["disciplina"], str(e))
                    err_cnt += 1
                    try:
                        page.screenshot(path=str(cfg.logs_dir / f"erro_aval_{it['data'].isoformat()}_{it['disc_id']}.png"))
                    except Exception:
                        pass
                    erros_seq += 1
                    if erros_seq >= 3:
                        print_status("Abortando: 3 erros consecutivos.", "erro")
                        break
                lf.flush()
                prog.update(task, advance=1)
                feitos += 1
                time.sleep(0.8)
        b.close()

    print_resumo(
        "Resumo — Avaliações Numéricas",
        [("OK", ok_cnt), ("Pulados", pul_cnt), ("Erros", err_cnt)],
        nota_rodape=f"Log salvo em {log_path}",
    )
