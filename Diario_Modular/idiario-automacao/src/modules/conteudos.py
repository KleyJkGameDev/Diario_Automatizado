"""Módulo de planejamento pedagógico e lançamento de Registro de Conteúdo."""
import csv
import re
import sys
import time
from datetime import date

from src.core.browser import RastreadorPagina, esperar_ajax, import_playwright
from src.core.calendario import (
    DataFuturaError,
    DiaNaoLetivoError,
    data_limite_segura,
    datas_de_aula,
    eh_erro_data_futura,
    eh_erro_dia_nao_letivo,
    fmt,
)
from src.core.config_loader import ConfigProjeto
from src.core.erros import ErroSessao
from src.core.ui import criar_progresso, criar_spinner, log_item, print_resumo, print_secao, print_status

SEL_FORM = "#new_discipline_content_record"
SEL_DISC = "#discipline_content_record_discipline_id"
SEL_DATA = "#discipline_content_record_content_record_attributes_record_date"
SEL_ATIV = "#discipline_content_record_content_record_attributes_daily_activities_record"

FRASE_PROVA = {
    "prova objetiva": "Aplicação de prova objetiva",
    "prova avaliativa": "Aplicação de prova avaliativa",
    "trabalho individual": "Entrega e correção de trabalho individual",
    "trabalho escrito": "Entrega e correção de trabalho escrito",
    "trabalho prático": "Apresentação e avaliação de trabalho prático",
    "apresentação oral": "Apresentações orais dos estudantes",
    "atividade individual": "Realização de atividade individual avaliativa",
    "atividade individual e prova objetiva": "Realização de atividade individual avaliativa e aplicação de prova objetiva",
}


def _limpo(s: str) -> str:
    return s.strip().rstrip(".")


def dividir_grupos(n: int, m: int) -> list:
    if m <= 0:
        return [list(range(n))]
    if n >= m:
        base, extra = divmod(n, m)
        grupos, i = [], 0
        for j in range(m):
            t = base + (1 if j < extra else 0)
            grupos.append(list(range(i, i + t)))
            i += t
        return grupos
    return [[i] if i < n else list(range(n)) for i in range(m)]


def texto_aula(fixacao: str, conteudo: str, pos: int, tam: int, atividades: list, retomada: bool = False) -> str:
    c, fx = _limpo(conteudo), fixacao
    a1 = _limpo(atividades[pos % len(atividades)])
    a2 = _limpo(atividades[(pos + 1) % len(atividades)])
    if retomada:
        opcoes = [
            f'Retomada do conteúdo "{c}" em consolidação para a avaliação final: revisão dos pontos principais e {fx}, com correção coletiva.',
            f'Consolidação de "{c}". Atividade desenvolvida: {a1}. Socialização das respostas e esclarecimento de dúvidas.',
            f'Revisão e aprofundamento de "{c}" com {fx} e síntese no caderno. Atividade desenvolvida: {a2}.',
        ]
        return opcoes[pos % 3]
    if pos >= 4:
        pos = 1 + (pos - 1) % 3
    if tam == 1:
        return (f'Apresentação e desenvolvimento do conteúdo "{c}": roda de conversa para levantar os '
                f'conhecimentos prévios dos estudantes e aula expositiva e dialogada. Atividade desenvolvida: '
                f'{a1}. Fixação com {fx} e correção coletiva.')
    fases = [
        f'Apresentação do conteúdo "{c}": roda de conversa para levantar os conhecimentos prévios dos estudantes e explanação inicial do tema, com registro no quadro.',
        f'Aula expositiva e dialogada sobre "{c}", relacionando o tema ao cotidiano dos estudantes. Atividade desenvolvida: {a1}.',
        f'Aprofundamento de "{c}" com {fx}, correção coletiva no quadro e esclarecimento de dúvidas.',
        f'Retomada e sistematização de "{c}". Atividade desenvolvida: {a2}. Socialização das produções e síntese final no caderno.',
    ]
    return fases[pos % 4]


def montar_plano_conteudos(cfg: ConfigProjeto, ate: date):
    plano, avisos = [], []
    for nome, info in cfg.disciplinas.items():
        disc_id = info["disc_id"]
        conteudos = info["conteudos"]
        atividades = info["atividades"]
        fx = info["fixacao"]
        aulas = datas_de_aula(nome, cfg.inicio, cfg.fim, cfg.horario, cfg.nao_letivos)
        if not aulas:
            continue
        provas_disc = cfg.provas.get(nome, [])
        provas = sorted((d, t) for d, t in provas_disc if d in aulas)
        for d, t in provas_disc:
            if d not in aulas:
                avisos.append(f"{nome}: avaliação '{t}' em {fmt(d)} cai em dia SEM aula/feriado -> ignorada")
        desc = [c["descricao"] for c in conteudos]
        regs = {}
        if provas:
            grupos = dividir_grupos(len(conteudos), len(provas))
            ini, vistos = None, set()
            for j, (pd, tipo) in enumerate(provas):
                L = [d for d in aulas if (ini is None or d > ini) and d <= pd]
                ini = pd
                g = grupos[j]
                retomada = bool(vistos) and set(g) <= vistos
                vistos |= set(g)
                lista = "; ".join(_limpo(desc[i]) for i in g)
                regs[pd] = (g, f"{FRASE_PROVA.get(tipo.lower(), 'Avaliação (' + tipo + ')')} sobre: {lista}. "
                               f"Orientação dos estudantes, aplicação/recolhimento e registro da participação.")
                if len(L) >= 3:
                    rev = L[-2]
                    ensino = L[:-2]
                    regs[rev] = (g, f"Revisão dirigida dos conteúdos ({lista}) em preparação para a avaliação "
                                    f"({tipo}) do dia {fmt(pd)}: retomada dos pontos principais, {fx} e "
                                    f"orientações aos estudantes.")
                else:
                    ensino = L[:-1]
                if ensino:
                    blocos = [min(len(g) - 1, k * len(g) // len(ensino)) for k in range(len(ensino))]
                    for k, d in enumerate(ensino):
                        b = blocos[k]
                        regs[d] = ([g[b]], texto_aula(fx, desc[g[b]], blocos[:k].count(b), blocos.count(b), atividades, retomada))
            ultima_prova = provas[-1][0]
            todos = list(range(len(conteudos)))
            lista_todos = "; ".join(_limpo(c) for c in desc)
            for k, d in enumerate(d for d in aulas if d > ultima_prova):
                if k % 2 == 0:
                    t = (f"Devolutiva e correção coletiva das avaliações do período, com revisão geral dos conteúdos "
                         f"({lista_todos}) e retomada dos pontos com maior dificuldade.")
                else:
                    t = (f"Atividade de recuperação da aprendizagem e fechamento do {cfg.periodo}º período, com {fx} "
                         f"sobre os conteúdos trabalhados ({lista_todos}).")
                regs[d] = (todos, t)
        else:
            g = list(range(len(conteudos)))
            blocos = [min(len(g) - 1, k * len(g) // len(aulas)) for k in range(len(aulas))]
            for k, d in enumerate(aulas):
                b = blocos[k]
                regs[d] = ([g[b]], texto_aula(fx, desc[g[b]], blocos[:k].count(b), blocos.count(b), atividades, False))

        for d, (idx, txt) in regs.items():
            if d <= ate:
                plano.append(dict(
                    data=d,
                    disciplina=nome,
                    disc_id=disc_id,
                    conteudos=[conteudos[i]["id"] for i in idx],
                    atividade=txt,
                ))
    plano.sort(key=lambda r: (r["data"], r["disciplina"]))
    return plano, avisos


def existentes_conteudos(page, cfg: ConfigProjeto) -> set:
    achados, n = set(), 1
    while n <= 80:
        page.goto(f"{cfg.base_url}/registros-de-conteudos-por-disciplina?filter[by_author]=my_plans&page={n}")
        if "/usuarios/" in page.url:
            raise RuntimeError("Sessão expirada: rode novamente com 'login'")
        page.wait_for_selector("#resources-tbody", state="attached")
        linhas = page.locator("#resources-tbody tr:has(td.discipline)")
        if linhas.count() == 0:
            break
        for i in range(linhas.count()):
            disc = linhas.nth(i).locator("td.discipline").inner_text().strip()
            data = linhas.nth(i).locator("td.record_date").inner_text().strip()
            achados.add((re.sub(r"\s*\(EJAI\)", "", disc), data))
        n += 1
    return achados


def _obter_ids_lista_atual(page) -> list:
    try:
        return page.evaluate("""() => {
            return Array.from(document.querySelectorAll('#contents-list [id^="content_record_"]'))
                .map(el => parseInt(el.id.replace('content_record_', ''), 10))
                .filter(n => !Number.isNaN(n));
        }""")
    except Exception:
        return []


def _selecionar_disciplina_select2(page, disc_id: int, disc_nome: str):
    val_str = str(disc_id)
    page.wait_for_selector(SEL_DISC, state="attached", timeout=10000)
    interagiu_ui = False
    s2_choice = page.locator("#s2id_discipline_content_record_discipline_id .select2-choice")
    if s2_choice.count() > 0 and s2_choice.first.is_visible():
        try:
            s2_choice.first.click(timeout=4000)
            campo_busca = page.locator("#select2-drop input.select2-input:visible")
            if campo_busca.count() > 0:
                campo_busca.first.fill(disc_nome)
                page.wait_for_timeout(120)
            opcoes = page.locator("#select2-drop .select2-results li.select2-result-selectable")
            for idx in range(opcoes.count()):
                item = opcoes.nth(idx)
                if (item.inner_text() or "").strip().lower().startswith(disc_nome.lower()):
                    item.click(timeout=4000)
                    interagiu_ui = True
                    break
            if not interagiu_ui and campo_busca.count() > 0:
                page.keyboard.press("Enter")
                interagiu_ui = True
        except Exception:
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass
    esperar_ajax(page, pausa_inicial_ms=250)
    val_atual = page.evaluate("sel => { const el = document.querySelector(sel); return el ? String(el.value) : ''; }", SEL_DISC)
    if val_atual != val_str:
        page.evaluate("""([sel, val]) => {
            const el = document.querySelector(sel);
            if (!el) throw new Error('Campo de disciplina não encontrado: ' + sel);
            const $ = window.jQuery;
            if ($ && $(el).data('select2')) {
                $(el).select2('val', String(val), true);
            } else {
                el.value = String(val);
                el.dispatchEvent(new Event('change', {bubbles: true}));
                if ($) $(el).trigger('change');
            }
        }""", [SEL_DISC, val_str])
        esperar_ajax(page, pausa_inicial_ms=250)
    page.wait_for_function(
        "([sel, val]) => { const el = document.querySelector(sel); return !!el && String(el.value) === String(val); }",
        arg=[SEL_DISC, val_str], timeout=10000,
    )


def _preencher_data(page, data_str: str):
    page.wait_for_selector(SEL_DATA, state="visible", timeout=10000)
    data_atual = page.evaluate("sel => { const el = document.querySelector(sel); return el ? el.value.trim() : ''; }", SEL_DATA)
    if data_atual != data_str:
        page.click(SEL_DATA)
        page.keyboard.press("Control+A")
        page.keyboard.type(data_str, delay=25)
        page.keyboard.press("Escape")
        page.evaluate("""([sel, val]) => {
            const el = document.querySelector(sel);
            if (!el) return;
            if (el.value !== val) el.value = val;
            if (window.jQuery) window.jQuery(el).trigger('change');
            else el.dispatchEvent(new Event('change', {bubbles: true}));
        }""", [SEL_DATA, data_str])
        esperar_ajax(page, pausa_inicial_ms=250)
    page.locator(SEL_ATIV).click()
    esperar_ajax(page, pausa_inicial_ms=150)


def _garantir_lista_conteudos(page, cfg: ConfigProjeto, r: dict, rastreador):
    alvos = [int(x) for x in r["conteudos"]]
    disc_id_str = str(r["disc_id"])
    data_str = fmt(r["data"])

    def alvos_no_dom():
        atuais = set(_obter_ids_lista_atual(page))
        return all(cid in atuais for cid in alvos)

    fim_espera = time.time() + 5.0
    while time.time() < fim_espera:
        esperar_ajax(page, pausa_inicial_ms=100)
        if alvos_no_dom():
            return
        page.wait_for_timeout(200)

    val_disc = page.evaluate("sel => { const el = document.querySelector(sel); return el ? String(el.value) : ''; }", SEL_DISC)
    if val_disc != disc_id_str:
        _selecionar_disciplina_select2(page, r["disc_id"], r["disciplina"])
        fim_espera2 = time.time() + 4.0
        while time.time() < fim_espera2:
            if alvos_no_dom():
                return
            page.wait_for_timeout(200)

    conteudos_servidor = None
    if rastreador is not None:
        conteudos_servidor = rastreador.ultimos_conteudos_xhr.get((disc_id_str, data_str))
        if not conteudos_servidor:
            for (d_id, _dt), cont_list in reversed(list(rastreador.ultimos_conteudos_xhr.items())):
                if d_id == disc_id_str and cont_list:
                    conteudos_servidor = cont_list
                    break

    if not conteudos_servidor:
        conteudos_servidor = page.evaluate("""async ([discId, dateStr, defaultCls]) => {
            const clsEl = document.querySelector('#discipline_content_record_content_record_attributes_classroom_id');
            const classroomId = clsEl ? clsEl.value : String(defaultCls);
            const params = new URLSearchParams({
                classroom_id: String(classroomId), discipline_id: String(discId),
                date: String(dateStr), fetch_for_discipline_records: 'true'
            });
            const resp = await fetch('/conteudos.json?' + params.toString(), {
                headers: {'Accept': 'application/json, text/javascript, */*; q=0.01', 'X-Requested-With': 'XMLHttpRequest'},
                credentials: 'same-origin'
            });
            if (!resp.ok) return null;
            const data = await resp.json();
            return (data && Array.isArray(data.contents)) ? data.contents : null;
        }""", [disc_id_str, data_str, cfg.classroom_id])

    if conteudos_servidor and not alvos_no_dom():
        page.evaluate("""([contents]) => {
            const ul = document.querySelector('#contents-list');
            if (!ul) return;
            ul.innerHTML = '';
            for (const item of contents) {
                const li = document.createElement('li');
                li.className = 'list-group-item manual';
                li.style.display = 'flex';
                li.id = 'content_record_' + item.id;
                const inp = document.createElement('input');
                inp.type = 'checkbox';
                inp.name = 'discipline_content_record[content_record_attributes][content_ids][]';
                inp.id = 'discipline_content_record_content_record_attributes_content_ids_';
                inp.value = String(item.id);
                inp.hidden = true;
                inp.setAttribute('hidden', 'hidden');
                inp.setAttribute('data-content_description', item.description || '');
                const span = document.createElement('span');
                span.style.marginLeft = '5px';
                span.style.display = 'block';
                span.style.width = 'calc(100% - 85px)';
                span.textContent = item.description || '';
                li.appendChild(inp);
                li.appendChild(span);
                ul.appendChild(li);
            }
            if (window.jQuery && typeof window.initializeListEvents === 'function') {
                window.jQuery('#contents-list .list-group-item').each(window.initializeListEvents);
            }
        }""", [conteudos_servidor])
        page.wait_for_timeout(150)


def _marcar_conteudos_exatos(page, alvos: list):
    alvos_set = {int(x) for x in alvos}
    page.evaluate("""([alvos]) => {
        const alvosSet = new Set(alvos.map(Number));
        document.querySelectorAll('#contents-list li[id^="content_record_"]').forEach(li => {
            const inp = li.querySelector('input[type="checkbox"]');
            if (!inp) return;
            if (inp.checked && !alvosSet.has(Number(inp.value))) {
                if (window.jQuery && window.jQuery(li).hasClass('initialized')) window.jQuery(li).trigger('click');
                else { inp.checked = false; inp.dispatchEvent(new Event('change', {bubbles: true})); }
            }
        });
    }""", [list(alvos_set)])

    for cid in alvos:
        ja_marcado = page.evaluate("""id => {
            const li = document.getElementById('content_record_' + id);
            const inp = li ? li.querySelector('input[type="checkbox"]') : null;
            return !!(inp && inp.checked);
        }""", cid)
        if not ja_marcado:
            try:
                page.locator(f"#content_record_{cid}").click(timeout=3000)
            except Exception:
                pass
            page.wait_for_timeout(100)
        marcado_pos = page.evaluate("""id => {
            const li = document.getElementById('content_record_' + id);
            const inp = li ? li.querySelector('input[type="checkbox"]') : null;
            if (!li || !inp) return false;
            if (!inp.checked && window.jQuery) {
                if (!window.jQuery(li).hasClass('initialized') && typeof window.initializeListEvents === 'function') {
                    window.initializeListEvents.call(li);
                }
                window.jQuery(li).trigger('click');
            }
            if (!inp.checked) {
                inp.checked = true;
                if (window.jQuery) window.jQuery(inp).triggerHandler('change');
                inp.dispatchEvent(new Event('change', {bubbles: true}));
            }
            return !!inp.checked;
        }""", cid)
        if not marcado_pos:
            raise RuntimeError(f"Não foi possível marcar o checkbox do conteúdo {cid}.")


def lancar_conteudo(page, cfg: ConfigProjeto, r: dict, rastreador=None):
    if rastreador is not None:
        rastreador.limpar()
    data_str = fmt(r["data"])
    disc_id = int(r["disc_id"])
    disc_nome = r["disciplina"]
    alvos = [int(x) for x in r["conteudos"]]

    ids_validos = set(cfg.disc_id_para_conteudos.get(disc_id, []))
    for cid in alvos:
        if cid not in ids_validos:
            raise RuntimeError(f"Conteúdo {cid} não pertence à disciplina {disc_nome} (ID {disc_id}).")

    page.goto(f"{cfg.base_url}/registros-de-conteudos-por-disciplina/novo")
    if "/usuarios/" in page.url:
        raise RuntimeError("Sessão expirada: rode novamente com 'login'")
    page.wait_for_selector(SEL_FORM, state="attached", timeout=15000)
    page.wait_for_selector(SEL_DATA, state="visible", timeout=15000)

    _preencher_data(page, data_str)
    _selecionar_disciplina_select2(page, disc_id, disc_nome)
    _garantir_lista_conteudos(page, cfg, r, rastreador)

    for cid in alvos:
        page.wait_for_selector(f"#content_record_{cid}", state="attached", timeout=8000)

    _marcar_conteudos_exatos(page, alvos)
    marcados = page.evaluate(
        "() => [...document.querySelectorAll('#contents-list input[type=\"checkbox\"]:checked')].map(i => +i.value)"
    )
    if sorted(marcados) != sorted(alvos):
        raise RuntimeError(f"conteúdos marcados {marcados} != esperados {alvos}")

    texto_esperado = r["atividade"].strip()
    page.fill(SEL_ATIV, texto_esperado)
    page.evaluate("""sel => {
        const el = document.querySelector(sel);
        if (el) {
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
        }
    }""", SEL_ATIV)

    page.click("input[type=submit][value=Salvar]")
    page.wait_for_load_state("networkidle", timeout=20000)

    erro_dom = page.locator("#flash-messages .alert-danger, .has-error, .help-inline, .error").count()
    if erro_dom or page.url.rstrip("/").endswith("/novo"):
        msg = page.locator("#flash-messages, .has-error, .help-inline, .error").all_inner_texts()
        detalhe = " | ".join(m.strip() for m in msg if m.strip()) or "permaneceu em /novo"
        if eh_erro_dia_nao_letivo(detalhe):
            raise DiaNaoLetivoError(detalhe)
        if eh_erro_data_futura(detalhe):
            raise DataFuturaError(detalhe)
        raise RuntimeError("falha ao salvar: " + detalhe)


def cmd_conteudos(cfg: ConfigProjeto, args):
    ate = data_limite_segura(args.ate, cfg.fim, cfg.limite_data_hoje)
    plano, avisos = montar_plano_conteudos(cfg, ate)
    plano_csv = cfg.logs_dir / f"plano_{cfg.periodo}p.csv"
    with plano_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["data", "disciplina", "conteudos", "atividade"])
        for r in plano:
            w.writerow([fmt(r["data"]), r["disciplina"], ",".join(map(str, r["conteudos"])), r["atividade"]])

    print_secao(f"Registro de Conteúdo — {cfg.periodo}º Período")
    for av in avisos:
        log_item("AVISO", av)

    if not args.execute:
        dias_unicos = len({r["data"] for r in plano})
        print_resumo(
            "Simulação (DRY-RUN) — Registro de Conteúdo",
            [("Registros", len(plano)), ("Dias letivos", dias_unicos), ("Até", fmt(ate))],
            nota_rodape=f"Plano completo salvo em {plano_csv}  •  Use --execute para lançar.",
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
        rastreador = RastreadorPagina(page)
        with criar_spinner("Verificando registros de conteúdo já existentes..."):
            ja = existentes_conteudos(page, cfg)
        print_status(f"{len(ja)} registros já existentes no sistema (serão pulados).", "dim")

        log_path = cfg.logs_dir / f"log_conteudos_{cfg.periodo}p.csv"
        novo_log = not log_path.exists()
        with log_path.open("a", newline="", encoding="utf-8") as lf, criar_progresso() as prog:
            task = prog.add_task("Lançando conteúdos", total=len(plano))
            lw = csv.writer(lf, delimiter=";")
            if novo_log:
                lw.writerow(["data", "disciplina", "status", "detalhe"])
            feitos, erros_seq = 0, 0
            dias_nao_letivos_detectados = set()
            for r in plano:
                chave = (r["disciplina"], fmt(r["data"]))
                if chave in ja:
                    lw.writerow([chave[1], chave[0], "PULADO", "já existe"])
                    pul_cnt += 1
                    prog.update(task, advance=1)
                    continue
                if r["data"] in dias_nao_letivos_detectados:
                    lw.writerow([chave[1], chave[0], "PULADO_NAO_LETIVO", "dia não letivo no calendário"])
                    log_item("PULADO_NAO_LETIVO", chave[1], chave[0], "dia não letivo")
                    pul_cnt += 1
                    prog.update(task, advance=1)
                    lf.flush()
                    continue
                if args.limit and feitos >= args.limit:
                    break
                try:
                    lancar_conteudo(page, cfg, r, rastreador)
                    lw.writerow([chave[1], chave[0], "OK", ""])
                    log_item("OK", chave[1], chave[0])
                    ok_cnt += 1
                    erros_seq = 0
                    feitos += 1
                except DiaNaoLetivoError as e:
                    dias_nao_letivos_detectados.add(r["data"])
                    lw.writerow([chave[1], chave[0], "PULADO_NAO_LETIVO", str(e)])
                    log_item("PULADO_NAO_LETIVO", chave[1], chave[0], "dia não letivo (pulando restante do dia)")
                    pul_cnt += 1
                except DataFuturaError as e:
                    lw.writerow([chave[1], chave[0], "PARADO_DATA_FUTURA", str(e)])
                    log_item("PARADO_DATA_FUTURA", chave[1], chave[0], "data futura recusada pelo sistema")
                    lf.flush()
                    break
                except Exception as e:
                    lw.writerow([chave[1], chave[0], "ERRO", str(e)])
                    log_item("ERRO", chave[1], chave[0], str(e))
                    err_cnt += 1
                    try:
                        page.screenshot(path=str(cfg.logs_dir / f"erro_cont_{r['data'].isoformat()}_{r['disc_id']}.png"))
                    except Exception:
                        pass
                    erros_seq += 1
                    feitos += 1
                    if erros_seq >= 3:
                        print_status("Abortando: 3 erros consecutivos.", "erro")
                        break
                lf.flush()
                prog.update(task, advance=1)
                time.sleep(1)
        b.close()

    print_resumo(
        "Resumo — Registro de Conteúdo",
        [("OK", ok_cnt), ("Pulados", pul_cnt), ("Erros", err_cnt)],
        nota_rodape=f"Log salvo em {log_path}",
    )
