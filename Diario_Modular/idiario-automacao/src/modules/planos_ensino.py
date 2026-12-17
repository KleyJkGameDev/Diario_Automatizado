"""Módulo de cadastro de Planos de Ensino (/planos-de-ensino-por-disciplina/novo) a partir de JSONs de pré-plano."""
import csv
import html
import json
import re
import sys
import time
from pathlib import Path

from src.core.browser import esperar_ajax, import_playwright
from src.core.config_loader import ConfigProjeto
from src.core.erros import ErroSessao
from src.core.ui import criar_progresso, criar_spinner, log_item, print_resumo, print_secao, print_status, print_tabela

SEL_FORM = "#discipline_teaching_plan"
SEL_GRADE = "#discipline_teaching_plan_teaching_plan_attributes_grade_id"
SEL_DISC = "#discipline_teaching_plan_discipline_id"
SEL_TERM_TYPE = "#discipline_teaching_plan_teaching_plan_attributes_school_term_type_id"
SEL_TERM_STEP = "#discipline_teaching_plan_teaching_plan_attributes_school_term_type_step_id"
SEL_UNIT = "#discipline_teaching_plan_thematic_unit"
SEL_CONT_TAGS = "#discipline_teaching_plan_teaching_plan_attributes_contents_tags"
SEL_OBJ_TAGS = "#discipline_teaching_plan_teaching_plan_attributes_objectives_tags"
SEL_MET = "#discipline_teaching_plan_teaching_plan_attributes_methodology"
SEL_EVAL = "#discipline_teaching_plan_teaching_plan_attributes_evaluation"
SEL_REF = "#discipline_teaching_plan_teaching_plan_attributes_references"


def formatar_html_lista(itens: list) -> str:
    """Converte lista de strings em HTML limpo (<p>• item<br>...</p>) compatível com Summernote."""
    limpos = [html.escape(str(x).strip()) for x in (itens or []) if str(x).strip()]
    if not limpos:
        return ""
    if len(limpos) == 1:
        return f"<p>{limpos[0]}</p>"
    return "<p>" + "<br>".join(f"• {it}" for it in limpos) + "</p>"


def carregar_pre_planos(alvo: Path) -> list:
    """Carrega um arquivo JSON de pré-plano ou todos os *.json de uma pasta."""
    if not alvo.exists():
        raise FileNotFoundError(f"Pré-plano não encontrado: {alvo}")
    arquivos = [alvo] if alvo.is_file() else sorted(alvo.glob("*.json"))
    planos = []
    for arq in arquivos:
        dados = json.loads(arq.read_text(encoding="utf-8"))
        if not isinstance(dados, dict) or not dados.get("disciplina"):
            continue
        dados["_arquivo"] = str(arq)
        planos.append(dados)
    return planos


def existentes_planos_ensino(page, cfg: ConfigProjeto) -> set:
    """Retorna conjunto de (disciplina_normalizada, periodo_int) já cadastrados em Meus planos."""
    achados, n = set(), 1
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
            tds = linhas.nth(i).locator("td")
            if tds.count() < 6:
                continue
            disc = re.sub(r"\s*\((?:EJAI|EJA)\)", "", tds.nth(2).inner_text().strip(), flags=re.IGNORECASE).strip()
            per_txt = tds.nth(5).inner_text().strip()
            m_per = re.search(r"(\d+)\s*[º°o]", per_txt)
            per_num = int(m_per.group(1)) if m_per else cfg.periodo
            achados.add((disc.lower(), per_num))
        if page.locator("ul.pagination a[rel='next']").count() == 0:
            break
        n += 1
    return achados


def _adicionar_tags_select2(page, input_id: str, itens: list):
    """Adiciona tags em campos Select2 (.select2-tags / .select2-content-tags-ajax) simulando digitação + Enter."""
    limpos = [str(x).strip() for x in (itens or []) if str(x).strip()]
    if not limpos:
        return
    s2_input = page.locator(f"#s2id_{input_id.lstrip('#')} input.select2-input")
    if s2_input.count() > 0 and s2_input.first.is_visible():
        for item in limpos:
            s2_input.first.click()
            s2_input.first.fill(item)
            page.wait_for_timeout(120)
            page.keyboard.press("Enter")
            page.wait_for_timeout(120)
        return
    # Fallback programático via API Select2 v3
    page.evaluate("""([sel, vals]) => {
        const $ = window.jQuery;
        const el = document.querySelector(sel);
        if (!el) return;
        if ($ && $(el).data('select2')) {
            $(el).select2('val', vals, true);
        } else {
            el.value = vals.join(',');
            el.dispatchEvent(new Event('change', {bubbles: true}));
        }
    }""", [input_id, limpos])


def _preencher_summernote(page, sel: str, html_val: str):
    if not html_val:
        return
    page.evaluate("""([sel, htmlVal]) => {
        const $ = window.jQuery;
        const el = document.querySelector(sel);
        if (!el) return;
        if ($ && typeof $(el).summernote === 'function') {
            try { $(el).summernote('code', htmlVal); } catch (e) {}
        }
        el.value = htmlVal;
        el.dispatchEvent(new Event('input', {bubbles: true}));
        el.dispatchEvent(new Event('change', {bubbles: true}));
    }""", [sel, html_val])


def enviar_plano_ensino(page, cfg: ConfigProjeto, plano: dict):
    disc_nome = plano["disciplina"].strip()
    if disc_nome not in cfg.disciplinas:
        raise RuntimeError(f"Disciplina '{disc_nome}' não encontrada em config/planos_conteudo.json.")
    disc_id = cfg.disciplinas[disc_nome]["disc_id"]
    periodo = int(plano.get("periodo") or cfg.periodo)

    page.goto(f"{cfg.base_url}/planos-de-ensino-por-disciplina/novo", wait_until="domcontentloaded")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com 'login'")
    page.wait_for_selector(SEL_FORM, state="attached", timeout=15000)

    # 1. Seleciona Ano (grade_id), Disciplina e Tipo de período (2 = Período 4 etapas)
    page.evaluate("""([selGrade, gradeId, selDisc, discId, selType]) => {
        const $ = window.jQuery;
        $(selGrade).select2('val', String(gradeId)).trigger('change');
        $(selDisc).select2('val', String(discId)).trigger('change');
        $(selType).select2('val', '2').trigger('change');
    }""", [SEL_GRADE, cfg.grade_id, SEL_DISC, disc_id, SEL_TERM_TYPE])
    esperar_ajax(page, pausa_inicial_ms=400)

    # 2. Seleciona Período escolar (1..4) após o AJAX popular school_term_type_step_id
    page.evaluate("""([selStep, per]) => {
        const $ = window.jQuery;
        $(selStep).select2('val', String(per)).trigger('change');
    }""", [SEL_TERM_STEP, periodo])
    esperar_ajax(page, pausa_inicial_ms=300)

    # 3. Unidade temática
    if plano.get("unidade_tematica"):
        page.fill(SEL_UNIT, str(plano["unidade_tematica"]).strip())

    # 4. Conteúdos e Objetivos via Select2 tags
    _adicionar_tags_select2(page, SEL_CONT_TAGS, plano.get("conteudos", []))
    _adicionar_tags_select2(page, SEL_OBJ_TAGS, plano.get("objetivos", []))

    # 5. Metodologia, Avaliação e Referências (Summernote)
    _preencher_summernote(page, SEL_MET, formatar_html_lista(plano.get("metodologia", [])))
    _preencher_summernote(page, SEL_EVAL, formatar_html_lista(plano.get("avaliacao", [])))
    _preencher_summernote(page, SEL_REF, formatar_html_lista(plano.get("referencias", [])))

    # 6. Salvar
    page.click("input[type=submit][value='Salvar']")
    page.wait_for_load_state("networkidle", timeout=20000)

    erros = page.locator("#flash-messages .alert-danger, .has-error, .help-inline, .error").all_inner_texts()
    erros = [e.strip() for e in erros if e.strip()]
    if erros or page.url.rstrip("/").endswith("/novo"):
        raise RuntimeError("falha ao salvar plano de ensino: " + (" | ".join(erros) or "permaneceu em /novo"))


def cmd_planos_ensino(cfg: ConfigProjeto, args):
    alvo = Path(args.origem) if args.origem else (cfg.config_dir / "pre_planos")
    planos = carregar_pre_planos(alvo)
    print_secao(f"Cadastro de Planos de Ensino — {cfg.periodo}º Período")

    if not planos:
        print_status(f"Nenhum JSON de pré-plano encontrado em '{alvo}'. Rode 'pre-plano' primeiro.", "aviso")
        return

    if not args.execute:
        print_tabela(
            f"{len(planos)} pré-plano(s) pronto(s) para envio",
            [("Disciplina", "bold white", "left"), ("Período", "cyan", "right"), ("Unidade Temática", "white", "left"), ("Conteúdos", "dim", "right"), ("Objetivos", "dim", "right")],
            [
                [p["disciplina"], f"{p.get('periodo', cfg.periodo)}º", (p.get("unidade_tematica") or "")[:36], len(p.get("conteudos", [])), len(p.get("objetivos", []))]
                for p in planos
            ],
            caption="Modo DRY-RUN — nenhum plano foi enviado ao i-Diário.",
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
        with criar_spinner("Verificando planos de ensino já cadastrados..."):
            ja = existentes_planos_ensino(page, cfg)
        print_status(f"{len(ja)} planos já existentes no {cfg.periodo}º período (serão pulados).", "dim")

        log_path = cfg.logs_dir / f"log_planos_ensino_{cfg.periodo}p.csv"
        novo_log = not log_path.exists()
        with log_path.open("a", newline="", encoding="utf-8") as lf, criar_progresso() as prog:
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["disciplina", "periodo", "status", "detalhe"])
            task = prog.add_task("Enviando planos de ensino", total=len(planos))
            feitos, erros_seq = 0, 0
            for pl in planos:
                disc = pl["disciplina"].strip()
                per = int(pl.get("periodo") or cfg.periodo)
                if (disc.lower(), per) in ja and not args.sobrescrever:
                    lw.writerow([disc, per, "PULADO", "já existe"])
                    log_item("PULADO", disc, f"{per}º período", "já cadastrado")
                    pul_cnt += 1
                    prog.update(task, advance=1)
                    continue
                if args.limit and feitos >= args.limit:
                    break
                try:
                    enviar_plano_ensino(page, cfg, pl)
                    lw.writerow([disc, per, "OK", ""])
                    log_item("OK", disc, f"{per}º período", pl.get("unidade_tematica", "")[:40])
                    ok_cnt += 1
                    erros_seq = 0
                    feitos += 1
                except Exception as e:
                    lw.writerow([disc, per, "ERRO", str(e)])
                    log_item("ERRO", disc, f"{per}º período", str(e))
                    err_cnt += 1
                    erros_seq += 1
                    if erros_seq >= 3:
                        print_status("Abortando: 3 erros consecutivos.", "erro")
                        break
                lf.flush()
                prog.update(task, advance=1)
                time.sleep(0.8)
        b.close()

    print_resumo(
        "Resumo — Planos de Ensino",
        [("OK", ok_cnt), ("Pulados", pul_cnt), ("Erros", err_cnt)],
        nota_rodape=f"Log salvo em {log_path}  •  Rode 'sync' depois para puxar os novos IDs de conteúdo.",
    )
