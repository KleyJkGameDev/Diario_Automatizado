"""Módulo de lançamento de notas via /avaliacoes -> 'Salvar e lançar notas' (sorteio ou planilha real)."""
import csv
import random
import re
import sys
import time
from pathlib import Path

from src.core.browser import import_playwright
from src.core.calendario import fmt, parse_data_br_em_texto
from src.core.config_loader import ConfigProjeto
from src.core.erros import ErroSessao, ErroValidacao
from src.core.ui import criar_progresso, criar_spinner, log_item, print_resumo, print_secao, print_status
from src.modules.avaliacoes import montar_lista_avaliacoes
from src.modules.planilha import ler_notas_reais_xlsx


def listar_avaliacoes_para_notas(page, cfg: ConfigProjeto) -> list:
    encontrados, vistos = [], set()
    n = 1
    etapa_marker = f"{cfg.periodo}º Período"
    while n <= 30:
        page.goto(f"{cfg.base_url}/avaliacoes?filter[by_step_id]={cfg.step_id}&page={n}", wait_until="domcontentloaded")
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
            disc = re.sub(r"\s*\(EJAI\)", "", tds.nth(2).inner_text().strip())
            data_s = tds.nth(3).inner_text().strip()
            etapa = tds.nth(4).inner_text().strip()
            desc = tds.nth(5).inner_text().strip()
            dt = parse_data_br_em_texto(data_s)
            if etapa_marker not in etapa and (not dt or not (cfg.inicio <= dt <= cfg.fim)):
                continue
            link_loc = tr.locator("a[href*='/avaliacoes/'][href$='/editar']").first
            if link_loc.count() == 0:
                continue
            href = link_loc.get_attribute("href")
            if not href or href in vistos:
                continue
            vistos.add(href)
            encontrados.append({
                "href": href,
                "data": dt or cfg.inicio,
                "data_s": data_s,
                "disciplina": disc,
                "descricao": desc,
            })
        if page.locator("ul.pagination a[rel='next']").count() == 0:
            break
        n += 1
    encontrados.sort(key=lambda x: (x["data"], x["disciplina"], x["href"]))
    return encontrados


def lancar_notas_via_avaliacao(
    page,
    cfg: ConfigProjeto,
    item: dict,
    min_nota: int,
    max_nota: int,
    rng,
    sobrescrever: bool,
    notas_reais_item: dict = None,
):
    url = item["href"] if item["href"].startswith("http") else f"{cfg.base_url}{item['href']}"
    page.goto(url, wait_until="domcontentloaded")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com 'login'")
    btn_lancar = page.locator("input[type=submit][value='Salvar e lançar notas']")
    btn_lancar.wait_for(state="visible", timeout=15000)
    btn_lancar.click()
    page.wait_for_load_state("domcontentloaded", timeout=20000)
    page.wait_for_selector("tbody#students tr.student-tr", state="attached", timeout=15000)

    alunos = page.evaluate("""() => {
        return Array.from(document.querySelectorAll('tbody#students tr.student-tr')).map(tr => {
            const inp = tr.querySelector('input[name$="[note]"]');
            const sid = tr.querySelector('input[name$="[student_id]"]');
            return {
                id: inp ? inp.id : null,
                student_id: sid ? sid.value : null,
                atual: inp ? inp.value.trim() : '',
                disabled: inp ? inp.disabled : true,
            };
        });
    }""")
    if not alunos:
        return "ERRO", "nenhum aluno encontrado na tabela"

    ativos = [a for a in alunos if not a["disabled"] and a["id"]]
    ja_preenchidos = [a for a in ativos if a["atual"] != ""]
    if ativos and len(ja_preenchidos) == len(ativos) and not sobrescrever:
        return "PULADO", "todas as notas já preenchidas"

    notas_map = {}
    for a in ativos:
        if a["atual"] != "" and not sobrescrever:
            continue
        if notas_reais_item is not None:
            sid = str(a["student_id"])
            if sid in notas_reais_item:
                notas_map[a["id"]] = str(notas_reais_item[sid])
        else:
            notas_map[a["id"]] = str(rng.randint(min_nota, max_nota))

    if not notas_map:
        return "PULADO", "nenhuma nota real/elegível para preencher"

    page.evaluate("""(notasMap) => {
        for (const [id, val] of Object.entries(notasMap)) {
            const el = document.getElementById(id);
            if (!el || el.disabled) continue;
            el.value = val;
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
            el.dispatchEvent(new Event('blur', {bubbles: true}));
        }
    }""", notas_map)

    page.click("input[type=submit][value='Salvar']")
    page.wait_for_load_state("networkidle", timeout=20000)

    erros = page.locator("#flash-messages .alert-danger, .has-error, .help-inline, .error").all_inner_texts()
    erros = [e.strip() for e in erros if e.strip()]
    if erros:
        return "ERRO", " | ".join(erros)[:200]
    origem = "planilha real" if notas_reais_item is not None else f"faixa {min_nota}–{max_nota}"
    return "OK", f"{len(notas_map)} notas ({origem})"


def cmd_notas(cfg: ConfigProjeto, args):
    notas_reais = None
    arq_notas = getattr(args, "arquivo_notas", None)
    if arq_notas:
        notas_reais = ler_notas_reais_xlsx(Path(arq_notas))
    elif args.min_nota < 0 or args.max_nota > 10 or args.min_nota > args.max_nota:
        raise ErroValidacao("Faixa de notas inválida.", "Use inteiros entre 0 e 10 com --min-nota <= --max-nota.")

    rng = random.Random(args.seed)
    print_secao(f"Lançamento de Notas — {cfg.periodo}º Período")

    if not args.execute:
        itens = montar_lista_avaliacoes(cfg)
        if notas_reais is not None:
            total_cel = sum(len(v) for v in notas_reais.values())
            print_resumo(
                "Simulação (DRY-RUN) — Notas Reais (.xlsx)",
                [
                    ("Planilha", Path(arq_notas).name),
                    ("Avaliações na planilha", len(notas_reais)),
                    ("Notas lidas", total_cel),
                    ("Sobrescrever", "Sim" if args.sobrescrever else "Não"),
                ],
                nota_rodape="Nenhuma nota foi enviada. Use --execute para lançar no i-Diário.",
            )
        else:
            amostra = ", ".join(str(rng.randint(args.min_nota, args.max_nota)) for _ in range(5))
            print_resumo(
                "Simulação (DRY-RUN) — Notas",
                [
                    ("Avaliações", len(itens)),
                    ("Faixa", f"{args.min_nota} a {args.max_nota}"),
                    ("Sobrescrever", "Sim" if args.sobrescrever else "Não"),
                    ("Amostra", f"[{amostra}]"),
                ],
                nota_rodape="Nenhuma nota foi enviada. Use --execute para lançar no i-Diário.",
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

        with criar_spinner("Buscando avaliações do período no i-Diário..."):
            avals = listar_avaliacoes_para_notas(page, cfg)
        print_status(f"{len(avals)} avaliações do {cfg.periodo}º período encontradas.", "dim")

        log_path = cfg.logs_dir / f"log_notas_{cfg.periodo}p.csv"
        novo_log = not log_path.exists()
        with log_path.open("a", newline="", encoding="utf-8") as lf, criar_progresso() as prog:
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "disciplina", "descricao", "href", "status", "detalhe"])
            task = prog.add_task("Lançando notas", total=len(avals))
            feitos, erros_seq = 0, 0
            for item in avals:
                if args.limit and feitos >= args.limit:
                    break
                chave_plan = (item["data_s"], item["disciplina"], item["descricao"].lower())
                notas_item = notas_reais.get(chave_plan, {}) if notas_reais is not None else None
                try:
                    status, det = lancar_notas_via_avaliacao(
                        page, cfg, item, args.min_nota, args.max_nota, rng, args.sobrescrever, notas_item
                    )
                except Exception as e:
                    status, det = "ERRO", str(e)[:200]
                log_item(status, item["data_s"], item["disciplina"], f"{item['descricao']} ({det})")
                lw.writerow([item["data_s"], item["disciplina"], item["descricao"], item["href"], status, det])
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
                time.sleep(0.6)
        b.close()

    print_resumo(
        "Resumo — Lançamento de Notas",
        [("OK", ok_cnt), ("Pulados", pul_cnt), ("Erros", err_cnt)],
        nota_rodape=f"Log salvo em {log_path}",
    )
