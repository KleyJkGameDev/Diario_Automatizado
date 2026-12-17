"""Módulo de exportação de relatórios em PDF (Registro de Frequência e Planos de Ensino)."""
import re
import sys
import time
from pathlib import Path

from src.core.browser import esperar_ajax, import_playwright
from src.core.calendario import data_limite_segura, fmt
from src.core.config_loader import ConfigProjeto
from src.core.erros import ErroSessao
from src.core.ui import criar_progresso, log_item, print_resumo, print_secao, print_status, print_tabela


def _slug(texto: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (texto or "").strip())
    return s.strip("_").lower() or "item"


def _baixar_pdfs_planos_ensino(page, cfg: ConfigProjeto, pasta_out: Path) -> tuple:
    """Baixa todos os PDFs de /planos-de-ensino-por-disciplina/<id>.pdf do período configurado."""
    ok_cnt = err_cnt = 0
    vistos = set()
    itens = []
    n = 1
    while n <= 20:
        url = (
            f"{cfg.base_url}/planos-de-ensino-por-disciplina"
            f"?filter[by_author]=my_plans&filter[by_school_term_type_step_id]={cfg.periodo}&page={n}"
        )
        page.goto(url, wait_until="domcontentloaded")
        if "/usuarios/" in page.url:
            raise RuntimeError("Sessão expirada: rode novamente com 'login'")
        page.wait_for_selector("#resources-tbody", state="attached", timeout=15000)
        linhas = page.locator("#resources-tbody tr")
        if linhas.count() == 0:
            break
        for i in range(linhas.count()):
            tr = linhas.nth(i)
            tds = tr.locator("td")
            if tds.count() < 6:
                continue
            disc = re.sub(r"\s*\((?:EJAI|EJA)\)", "", tds.nth(2).inner_text().strip(), flags=re.IGNORECASE).strip()
            pdf_link = tr.locator("a[href$='.pdf']").first
            if pdf_link.count() == 0:
                continue
            href = pdf_link.get_attribute("href")
            if href and href not in vistos:
                vistos.add(href)
                itens.append((disc, href))
        if page.locator("ul.pagination a[rel='next']").count() == 0:
            break
        n += 1

    subpasta = pasta_out / "planos_ensino"
    subpasta.mkdir(parents=True, exist_ok=True)
    with criar_progresso() as prog:
        task = prog.add_task("Baixando PDFs de Planos de Ensino", total=len(itens))
        for disc, href in itens:
            full_url = href if href.startswith("http") else f"{cfg.base_url}{href}"
            arq_id = re.search(r"/(\d+)\.pdf", href)
            suf = arq_id.group(1) if arq_id else "plano"
            destino = subpasta / f"plano_ensino_{cfg.periodo}p_{_slug(disc)}_{suf}.pdf"
            try:
                resp = page.request.get(full_url)
                if resp.ok and resp.body():
                    destino.write_bytes(resp.body())
                    log_item("OK", disc, destino.name)
                    ok_cnt += 1
                else:
                    log_item("ERRO", disc, f"HTTP {resp.status}")
                    err_cnt += 1
            except Exception as e:
                log_item("ERRO", disc, str(e)[:120])
                err_cnt += 1
            prog.update(task, advance=1)
    return ok_cnt, err_cnt


def _baixar_pdfs_frequencia(page, cfg: ConfigProjeto, ate, pasta_out: Path) -> tuple:
    """
    Gera e salva os PDFs de /relatorios/registro-de-frequencia para cada disciplina
    entre cfg.inicio e ate, interceptando a nova aba ou o download disparado pelo botão Imprimir.
    """
    subpasta = pasta_out / "frequencia"
    subpasta.mkdir(parents=True, exist_ok=True)
    ok_cnt = err_cnt = 0
    discs = sorted(cfg.disciplinas.items())

    with criar_progresso() as prog:
        task = prog.add_task("Baixando PDFs de Frequência", total=len(discs))
        for disc_nome, info in discs:
            disc_id = info["disc_id"]
            destino = subpasta / f"frequencia_{cfg.periodo}p_{_slug(disc_nome)}.pdf"
            try:
                page.goto(f"{cfg.base_url}/relatorios/registro-de-frequencia", wait_until="domcontentloaded")
                if "/usuarios/" in page.url:
                    raise RuntimeError("Sessão expirada: rode novamente com 'login'")
                page.wait_for_selector("#new_attendance_record_report_form", state="attached", timeout=15000)

                page.evaluate("""([clsId, dId, dtIni, dtFim]) => {
                    const $ = window.jQuery;
                    $('#attendance_record_report_form_classroom_id').select2('val', String(clsId)).trigger('change');
                    $('#attendance_record_report_form_discipline_id').select2('val', String(dId)).trigger('change');
                    const s = document.querySelector('#attendance_record_report_form_start_at');
                    const e = document.querySelector('#attendance_record_report_form_end_at');
                    s.value = dtIni;
                    s.dispatchEvent(new Event('change', {bubbles: true}));
                    e.value = dtFim;
                    e.dispatchEvent(new Event('change', {bubbles: true}));
                }""", [cfg.classroom_id, disc_id, fmt(cfg.inicio), fmt(ate)])
                esperar_ajax(page, pausa_inicial_ms=300)

                sel_all = page.locator("#select-all-classes")
                if sel_all.count() > 0 and sel_all.first.is_visible():
                    sel_all.first.click()
                    page.wait_for_timeout(150)

                # Captura download direto ou nova aba com PDF
                salvo = False
                try:
                    with page.expect_download(timeout=15000) as dl_info:
                        page.click("#send-form")
                    dl_info.value.save_as(str(destino))
                    salvo = True
                except Exception:
                    pass

                if not salvo:
                    with page.context.expect_page(timeout=15000) as pop_info:
                        page.click("#send-form")
                    pop = pop_info.value
                    pop.wait_for_load_state("load", timeout=20000)
                    if pop.url and pop.url != "about:blank":
                        resp = page.request.get(pop.url)
                        if resp.ok and resp.body():
                            destino.write_bytes(resp.body())
                            salvo = True
                    pop.close()

                if salvo:
                    log_item("OK", disc_nome, destino.name)
                    ok_cnt += 1
                else:
                    log_item("ERRO", disc_nome, "não foi possível capturar o PDF")
                    err_cnt += 1
            except Exception as e:
                log_item("ERRO", disc_nome, str(e)[:120])
                err_cnt += 1
            prog.update(task, advance=1)
            time.sleep(0.5)
    return ok_cnt, err_cnt


def cmd_relatorios(cfg: ConfigProjeto, args):
    ate = data_limite_segura(args.ate, cfg.fim, cfg.limite_data_hoje)
    pasta_out = Path(args.saida) if args.saida else (Path("relatorios") / f"{cfg.periodo}p")
    tipos = ["planos", "frequencia"] if args.tipo == "todos" else [args.tipo]

    print_secao(f"Exportação de Relatórios PDF — {cfg.periodo}º Período")
    if not args.execute:
        linhas = []
        if "planos" in tipos:
            linhas.append(["Planos de Ensino", f"até {len(cfg.disciplinas)} PDF(s)", str(pasta_out / "planos_ensino")])
        if "frequencia" in tipos:
            linhas.append([f"Registro de Frequência ({fmt(cfg.inicio)} → {fmt(ate)})", f"{len(cfg.disciplinas)} PDF(s)", str(pasta_out / "frequencia")])
        print_tabela(
            "Relatórios planejados para download",
            [("Relatório", "bold white", "left"), ("Quantidade", "cyan", "right"), ("Destino", "dim", "left")],
            linhas,
            caption="Modo DRY-RUN — nenhum PDF foi baixado. Use --execute para baixar.",
        )
        return

    if not cfg.state_file.exists():
        raise ErroSessao("Sessão de login não encontrada.", "Rode primeiro: python main.py login (ou opção 1 no menu).")

    total_ok = total_err = 0
    with import_playwright()() as p:
        b = p.chromium.launch(headless=not args.headed)
        c = b.new_context(storage_state=str(cfg.state_file), accept_downloads=True)
        page = c.new_page()
        page.set_default_timeout(15000)

        if "planos" in tipos:
            ok, err = _baixar_pdfs_planos_ensino(page, cfg, pasta_out)
            total_ok += ok
            total_err += err
        if "frequencia" in tipos:
            ok, err = _baixar_pdfs_frequencia(page, cfg, ate, pasta_out)
            total_ok += ok
            total_err += err

        b.close()

    print_resumo(
        "Resumo — Relatórios PDF",
        [("OK", total_ok), ("Erros", total_err), ("Pasta", str(pasta_out))],
    )
