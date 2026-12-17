"""Módulo de autodescoberta (sync): lê turmas, calendário letivo, eventos, períodos, conteúdos, metodologias e alunos."""
import csv
import html
import json
import os
import re
import sys
import unicodedata
from datetime import date, timedelta
from pathlib import Path

from src.core.browser import executar_com_retry, import_playwright
from src.core.erros import ErroConfiguracao, ErroSessao, ErroValidacao
from src.core.calendario import fmt, parse_data, parse_data_br_em_texto
from src.core.ui import (
    criar_progresso,
    criar_spinner,
    log_item,
    perguntar,
    print_menu,
    print_resumo,
    print_secao,
    print_status,
    print_tabela,
)

# Defaults pedagógicos usados apenas quando uma disciplina é descoberta pela primeira vez
FIXACAO_PADRAO = {
    "Língua Portuguesa": "exercícios de interpretação, escrita e análise de frases",
    "Matemática": "resolução de exercícios e situações-problema",
    "Ciências": "atividades de observação, registro e questões no caderno",
    "História": "questões de compreensão e discussão em grupo",
    "Geografia": "atividades com mapas e questões no caderno",
    "Arte": "prática de criação e produção artística em sala",
    "Ensino Religioso": "reflexão em grupo e registro escrito das ideias",
    "Filosofia": "questões reflexivas e registro escrito de opiniões",
    "Educação Física": "atividades práticas orientadas e reflexão em grupo",
    "Língua Inglesa": "exercícios de leitura, vocabulário e compreensão textual",
}


def _norm_cmp(texto: str) -> str:
    s = unicodedata.normalize("NFKD", (texto or "").strip().lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "", s)


def normalizar_nome_disciplina(desc: str) -> str:
    """Remove sufixos de modalidade como '(EJAI)' ou '(EJA)' preservando o nome limpo."""
    s = re.sub(r"\s*\((?:EJAI|EJA)\)\s*", " ", desc or "", flags=re.IGNORECASE)
    return " ".join(s.split()).strip()


def parsear_metodologia_html(raw_html: str) -> list:
    """Extrai lista limpa de atividades a partir do HTML (Summernote) do campo Metodologia."""
    if not raw_html:
        return []
    txt = html.unescape(str(raw_html))
    txt = re.sub(r"(?i)<\s*br\s*/?\s*>", "\n", txt)
    txt = re.sub(r"(?i)</\s*(?:p|div|li)\s*>", "\n", txt)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = txt.replace("•", "\n• ")

    itens, vistos = [], set()
    for linha in txt.splitlines():
        limpa = re.sub(r"^\s*(?:[•\-\*\–\—]|\d+[\.\)])\s*", "", linha)
        limpa = " ".join(limpa.split()).strip().rstrip(".")
        if len(limpa) < 6:
            continue
        chave = limpa.lower()
        if chave not in vistos:
            vistos.add(chave)
            itens.append(limpa)
    return itens


def parsear_etapas_select2(elementos: list) -> list:
    """
    Converte os itens de data-elements de #filter_by_step_id em uma lista estruturada:
      [{"step_id": 3664, "periodo": 4, "nome": "...", "inicio": date(...), "fim": date(...)}]
    """
    etapas = []
    for el in elementos or []:
        if not isinstance(el, dict):
            continue
        raw_id = el.get("id")
        if raw_id in (None, "", "empty"):
            continue
        try:
            step_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        nome = (el.get("name") or el.get("text") or "").strip()
        datas = re.findall(r"\d{2}/\d{2}/\d{4}", nome)
        if len(datas) < 2:
            continue
        dt_ini = parse_data_br_em_texto(datas[0])
        dt_fim = parse_data_br_em_texto(datas[1])
        m_per = re.search(r"(\d+)\s*[º°o]", nome)
        periodo = int(m_per.group(1)) if m_per else len(etapas) + 1
        etapas.append({
            "step_id": step_id,
            "periodo": periodo,
            "nome": nome,
            "inicio": dt_ini,
            "fim": dt_fim,
            "inicio_lancamento": dt_ini,
            "fim_lancamento": dt_fim,
        })
    etapas.sort(key=lambda x: (x["periodo"], x["step_id"]))
    return etapas


def parsear_eventos_calendario(linhas_eventos: list, turma_nome: str = "", ano_nome: str = "") -> tuple:
    """
    Recebe linhas extraídas de /calendarios-letivo/<id>/eventos:
      [{"duracao": "01/01/2026 à 01/01/2026", "titulo": "...", "tipo": "...", "ano": "...", "turma": "..."}]
    Retorna (nao_letivos, recessos) apenas para eventos que bloqueiam lançamentos e se aplicam à turma/escola.
    """
    nao_letivos, recessos = [], []
    vistos_nl, vistos_rec = set(), set()
    turma_norm = _norm_cmp(turma_nome)
    ano_norm = _norm_cmp(ano_nome)

    for ev in linhas_eventos or []:
        tipo_norm = _norm_cmp(ev.get("tipo", ""))
        # Apenas eventos que impedem lançamentos ("Não letivo - não permite lançamentos" ou "Letivo - não permite lançamentos")
        if "naopermitelancamentos" not in tipo_norm:
            continue

        ev_turma = _norm_cmp(ev.get("turma", ""))
        ev_ano = _norm_cmp(ev.get("ano", ""))
        if ev_turma and turma_norm and ev_turma != turma_norm:
            continue
        if ev_ano and ano_norm and ev_ano != ano_norm:
            continue

        datas = re.findall(r"\d{2}/\d{2}/\d{4}", ev.get("duracao", ""))
        if not datas:
            continue
        d_ini = parse_data(datas[0])
        d_fim = parse_data(datas[1]) if len(datas) >= 2 else d_ini
        titulo = " ".join((ev.get("titulo") or "Dia não letivo").split()).strip()

        if d_fim > d_ini:
            chave = (d_ini.isoformat(), d_fim.isoformat())
            if chave not in vistos_rec:
                vistos_rec.add(chave)
                recessos.append({"inicio": d_ini.isoformat(), "fim": d_fim.isoformat(), "motivo": titulo})
        else:
            chave = d_ini.isoformat()
            if chave not in vistos_nl:
                vistos_nl.add(chave)
                nao_letivos.append({"data": d_ini.isoformat(), "motivo": titulo})

    nao_letivos.sort(key=lambda x: x["data"])
    recessos.sort(key=lambda x: (x["inicio"], x["fim"]))
    return nao_letivos, recessos


def _unir_nao_letivos(existentes: list, novos: list) -> list:
    por_data = {}
    for item in existentes or []:
        if item.get("data"):
            por_data[item["data"]] = item.get("motivo", "Não letivo")
    for item in novos or []:
        if item.get("data") and item["data"] not in por_data:
            por_data[item["data"]] = item.get("motivo", "Não letivo")
    return [{"data": d, "motivo": m} for d, m in sorted(por_data.items())]


def _unir_recessos(existentes: list, novos: list) -> list:
    por_chave = {}
    for rec in existentes or []:
        if rec.get("inicio") and rec.get("fim"):
            por_chave[(rec["inicio"], rec["fim"])] = rec.get("motivo", "Recesso escolar")
    for rec in novos or []:
        if rec.get("inicio") and rec.get("fim") and (rec["inicio"], rec["fim"]) not in por_chave:
            por_chave[(rec["inicio"], rec["fim"])] = rec.get("motivo", "Recesso escolar")
    return [{"inicio": k[0], "fim": k[1], "motivo": m} for k, m in sorted(por_chave.items())]


def mesclar_perfil(existente: dict, descoberto: dict) -> dict:
    """Atualiza IDs, datas, etapas e eventos do calendário sem apagar customizações do usuário."""
    base = {
        "base_url": descoberto["base_url"],
        "state_file": "estado_login.json",
        "periodo": descoberto["periodo"],
        "step_id": descoberto["step_id"],
        "classroom_id": descoberto["classroom_id"],
        "grade_id": descoberto["grade_id"],
        "test_setting_id": descoberto.get("test_setting_id", 1),
        "max_aulas_turno": descoberto.get("max_aulas_turno", 5),
        "inicio": descoberto["inicio"],
        "fim": descoberto["fim"],
        "inicio_lancamento": descoberto.get("inicio_lancamento", descoberto["inicio"]),
        "fim_lancamento": descoberto.get("fim_lancamento", descoberto["fim"]),
        "limite_data_hoje": True,
        "etapas": descoberto.get("etapas", []),
        "nao_letivos": descoberto.get("nao_letivos", []),
        "recessos": descoberto.get("recessos", []),
        "alunos_faltosos_ids": [],
    }
    if existente:
        for chave_preservar in ("state_file", "limite_data_hoje", "alunos_faltosos_ids"):
            if chave_preservar in existente:
                base[chave_preservar] = existente[chave_preservar]
        base["nao_letivos"] = _unir_nao_letivos(existente.get("nao_letivos", []), descoberto.get("nao_letivos", []))
        base["recessos"] = _unir_recessos(existente.get("recessos", []), descoberto.get("recessos", []))
        if not base["etapas"] and existente.get("etapas"):
            base["etapas"] = existente["etapas"]
    return base


def mesclar_planos(
    existente: dict,
    disciplinas_descobertas: list,
    conteudos_por_disc: dict,
    metodologias_por_disc: dict = None,
) -> dict:
    """
    Gera planos_conteudo.json atualizado:
    - Atualiza disc_id e conteudos com os IDs oficiais do servidor.
    - Quando houver Metodologia lida do Plano de Ensino, preenche 'atividades' automaticamente.
    - Caso contrário, preserva atividades/fixacao customizadas ou aplica defaults.
    """
    resultado = {}
    existente = existente or {}
    metodologias_por_disc = metodologias_por_disc or {}
    for d in disciplinas_descobertas:
        nome = normalizar_nome_disciplina(d["description"])
        disc_id = int(d["id"])
        prev = existente.get(nome, {})
        conteudos_raw = conteudos_por_disc.get(disc_id, [])
        conteudos = [
            {"id": int(c["id"]), "descricao": " ".join(str(c.get("description", "")).split())}
            for c in conteudos_raw
            if c.get("id") is not None
        ]
        if not conteudos and prev.get("disc_id") == disc_id and prev.get("conteudos"):
            conteudos = prev["conteudos"]
        ativ_servidor = metodologias_por_disc.get(nome) or []
        atividades = ativ_servidor or prev.get("atividades") or [
            f"Aula expositiva e dialogada de {nome} relacionada ao cotidiano dos estudantes",
            f"Atividade prática e discussão orientada em grupo sobre os temas de {nome}",
        ]
        resultado[nome] = {
            "disc_id": disc_id,
            "fixacao": prev.get("fixacao") or FIXACAO_PADRAO.get(nome, "atividades de fixação e registro no caderno"),
            "atividades": atividades,
            "conteudos": conteudos,
        }
    return resultado


def _escolher_item(titulo: str, itens: list, fmt_fn, default_idx: int = 0):
    if len(itens) == 1:
        log_item("INFO", titulo, fmt_fn(itens[0]), "única opção")
        return itens[0]
    print_secao(titulo)
    opcoes = [
        (str(idx), fmt_fn(it), "padrão" if (idx - 1) == default_idx else "")
        for idx, it in enumerate(itens, 1)
    ]
    print_menu([("", "white", opcoes)])
    resp = perguntar(f"Escolha [1-{len(itens)}]", str(default_idx + 1))
    try:
        i = int(resp) - 1
        if 0 <= i < len(itens):
            return itens[i]
    except ValueError:
        pass
    print_status("Opção inválida; usando padrão.", "aviso")
    return itens[default_idx]


def _resolver_base_url_e_state(config_dir: Path, url_arg: str):
    perfil_path = config_dir / "perfil.json"
    existente = {}
    if perfil_path.exists():
        try:
            existente = json.loads(perfil_path.read_text(encoding="utf-8"))
        except Exception:
            existente = {}
    base_url = (url_arg or os.environ.get("DIARIO_URL") or existente.get("base_url") or "").strip().rstrip("/")
    if not base_url or "SEU-MUNICIPIO" in base_url:
        base_url = perguntar("URL base do i-Diário (ex.: https://idiario.semed.bacabal.ma.gov.br)").rstrip("/")
    if not base_url:
        raise ErroValidacao("URL base do i-Diário não informada.", "Ex.: https://idiario.semed.bacabal.ma.gov.br")
    state_file = Path(existente.get("state_file", "estado_login.json"))
    return base_url, state_file, existente


def _extrair_calendario_letivo(page, base_url: str, ano_letivo, turma_nome: str, ano_nome: str = "") -> dict:
    """
    Lê /calendarios-letivo -> /calendarios-letivo/<id>/editar e todas as páginas de /eventos:
    - max_aulas_turno
    - etapas_calendario (com inicio_lancamento e fim_lancamento)
    - nao_letivos e recessos oficiais da escola/turma
    """
    resultado = {"max_aulas_turno": 5, "etapas_por_step_id": {}, "nao_letivos": [], "recessos": []}
    try:
        page.goto(f"{base_url}/calendarios-letivo", wait_until="domcontentloaded")
        if "/usuarios/" in page.url:
            return resultado
        page.wait_for_selector("#resources-tbody", state="attached", timeout=10000)
        cal_links = page.evaluate("""(anoAlvo) => {
            const rows = Array.from(document.querySelectorAll('#resources-tbody tr'));
            let chosen = null;
            for (const tr of rows) {
                const tds = tr.querySelectorAll('td');
                if (tds.length < 4) continue;
                const anoTxt = (tds[0].textContent || '').trim();
                const evLink = tr.querySelector('a[href*="/eventos"]');
                const edLink = tr.querySelector('a[href*="/editar"]');
                const item = {
                    ano: anoTxt,
                    eventos: evLink ? evLink.getAttribute('href') : null,
                    editar: edLink ? edLink.getAttribute('href') : null,
                };
                if (!chosen) chosen = item;
                if (anoAlvo && anoTxt === String(anoAlvo)) { chosen = item; break; }
            }
            return chosen;
        }""", ano_letivo)
        if not cal_links:
            return resultado

        # 1. Lê etapas (datas de lançamento) e número de aulas por turno em /editar
        if cal_links.get("editar"):
            ed_url = cal_links["editar"] if cal_links["editar"].startswith("http") else f"{base_url}{cal_links['editar']}"
            page.goto(ed_url, wait_until="domcontentloaded")
            dados_ed = page.evaluate("""(turmaAlvo) => {
                const norm = s => (s || '').toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g, '').replace(/[^a-z0-9]+/g, '');
                const numEl = document.querySelector('#school_calendar_number_of_classes');
                const maxAulas = numEl && numEl.value ? (parseInt(numEl.value, 10) || 5) : 5;

                const extrairTabela = (tbody) => {
                    if (!tbody) return [];
                    const out = [];
                    const trs = Array.from(tbody.querySelectorAll('tr.nested-fields'));
                    trs.forEach((tr, idx) => {
                        const s = tr.querySelector('input[name$="[start_at]"]');
                        const e = tr.querySelector('input[name$="[end_at]"]');
                        const sp = tr.querySelector('input[name$="[start_date_for_posting]"]');
                        const ep = tr.querySelector('input[name$="[end_date_for_posting]"]');
                        let idEl = tr.nextElementSibling;
                        let stepId = null;
                        if (idEl && idEl.tagName === 'INPUT' && idEl.name && idEl.name.endsWith('[id]')) {
                            stepId = parseInt(idEl.value, 10) || null;
                        }
                        out.push({
                            periodo: idx + 1,
                            step_id: stepId,
                            inicio: s ? s.value.trim() : '',
                            fim: e ? e.value.trim() : '',
                            inicio_lancamento: sp ? sp.value.trim() : '',
                            fim_lancamento: ep ? ep.value.trim() : '',
                        });
                    });
                    return out;
                };

                let etapas = [];
                const fsCls = document.querySelector('#school_calendar_classroom_steps');
                if (fsCls && turmaAlvo) {
                    const alvoNorm = norm(turmaAlvo);
                    const h3s = Array.from(fsCls.querySelectorAll('h3'));
                    for (const h3 of h3s) {
                        if (norm(h3.textContent) === alvoNorm) {
                            const tbl = h3.nextElementSibling;
                            if (tbl && tbl.tagName === 'TABLE') {
                                etapas = extrairTabela(tbl.querySelector('tbody'));
                                break;
                            }
                        }
                    }
                }
                if (!etapas.length) {
                    etapas = extrairTabela(document.querySelector('#school-calendar-steps'));
                }
                return {max_aulas_turno: maxAulas, etapas};
            }""", turma_nome)

            resultado["max_aulas_turno"] = int(dados_ed.get("max_aulas_turno") or 5)
            for et in dados_ed.get("etapas", []):
                if et.get("step_id"):
                    resultado["etapas_por_step_id"][int(et["step_id"])] = et

        # 2. Lê todas as páginas de /eventos
        if cal_links.get("eventos"):
            ev_base = cal_links["eventos"] if cal_links["eventos"].startswith("http") else f"{base_url}{cal_links['eventos']}"
            linhas_eventos = []
            n = 1
            while n <= 30:
                sep = "&" if "?" in ev_base else "?"
                page.goto(f"{ev_base}{sep}page={n}", wait_until="domcontentloaded")
                if "/usuarios/" in page.url:
                    break
                try:
                    page.wait_for_selector("#resources-tbody", state="attached", timeout=10000)
                except Exception:
                    break
                page_rows = page.evaluate("""() => {
                    return Array.from(document.querySelectorAll('#resources-tbody tr')).map(tr => {
                        const tds = tr.querySelectorAll('td');
                        if (tds.length < 5) return null;
                        return {
                            duracao: (tds[0].textContent || '').trim(),
                            titulo: (tds[1].textContent || '').trim(),
                            tipo: (tds[2].textContent || '').trim(),
                            ano: (tds[3].textContent || '').trim(),
                            turma: (tds[4].textContent || '').trim(),
                        };
                    }).filter(Boolean);
                }""")
                if not page_rows:
                    break
                linhas_eventos.extend(page_rows)
                if page.locator("ul.pagination a[rel='next']").count() == 0:
                    break
                n += 1

            nls, recs = parsear_eventos_calendario(linhas_eventos, turma_nome=turma_nome, ano_nome=ano_nome)
            resultado["nao_letivos"] = nls
            resultado["recessos"] = recs
    except Exception:
        pass
    return resultado


def _extrair_alunos_do_diario(page, base_url: str) -> list:
    """Tenta coletar a lista de alunos (student_id, nome) a partir de um diário de avaliações existente."""
    try:
        page.goto(f"{base_url}/diario-de-avaliacoes", wait_until="domcontentloaded")
        link = page.locator("#resources-tbody a[href*='/diario-de-avaliacoes/'][href$='/editar']").first
        if link.count() == 0:
            return []
        href = link.get_attribute("href")
        if not href:
            return []
        url = href if href.startswith("http") else f"{base_url}{href}"
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_selector("tbody#students tr.student-tr", state="attached", timeout=10000)
        return page.evaluate("""() => {
            return Array.from(document.querySelectorAll('tbody#students tr.student-tr')).map((tr, i) => {
                const sid = tr.querySelector('input[name$="[student_id]"]');
                const span = tr.querySelector('span[id^="student_name_"], span.multiline');
                return {
                    seq: i + 1,
                    student_id: sid ? parseInt(sid.value, 10) : null,
                    nome: span ? span.textContent.trim() : ''
                };
            }).filter(a => a.student_id !== null);
        }""")
    except Exception:
        return []


def _extrair_metodologias_planos_ensino(page, base_url: str, periodo: int) -> dict:
    """
    Percorre /planos-de-ensino-por-disciplina (Meus planos, filtrado pelo período)
    e extrai o campo Metodologia de cada disciplina cadastrada.
    """
    links_por_disc = {}
    n = 1
    while n <= 20:
        url = (
            f"{base_url}/planos-de-ensino-por-disciplina"
            f"?filter[by_author]=my_plans&filter[by_school_term_type_step_id]={periodo}&page={n}"
        )
        page.goto(url, wait_until="domcontentloaded")
        if "/usuarios/" in page.url:
            break
        try:
            page.wait_for_selector("#resources-tbody", state="attached", timeout=10000)
        except Exception:
            break
        linhas = page.locator("#resources-tbody tr")
        if linhas.count() == 0:
            break
        for i in range(linhas.count()):
            tr = linhas.nth(i)
            tds = tr.locator("td")
            if tds.count() < 6:
                continue
            disc = normalizar_nome_disciplina(tds.nth(2).inner_text().strip())
            if disc in links_por_disc:
                continue
            ver = tr.locator("td.actions a[data-original-title='Visualizar']").first
            href = ver.get_attribute("href") if ver.count() > 0 else None
            if href:
                links_por_disc[disc] = href
        if page.locator("ul.pagination a[rel='next']").count() == 0:
            break
        n += 1

    metodologias = {}
    if not links_por_disc:
        return metodologias
    with criar_progresso() as prog:
        task = prog.add_task("Lendo metodologias dos Planos de Ensino", total=len(links_por_disc))
        for disc, href in links_por_disc.items():
            try:
                full_url = href if href.startswith("http") else f"{base_url}{href}"
                executar_com_retry(lambda u=full_url: page.goto(u, wait_until="domcontentloaded"), tentativas=2)
                raw = page.evaluate("""() => {
                    const el = document.querySelector('#discipline_teaching_plan_teaching_plan_attributes_methodology');
                    return el ? (el.value || el.textContent || '') : '';
                }""")
                ativs = parsear_metodologia_html(raw)
                if ativs:
                    metodologias[disc] = ativs
            except Exception:
                pass
            prog.update(task, advance=1)
    return metodologias


def _criar_csvs_iniciais_se_ausentes(config_dir: Path, disciplinas_nomes: list, inicio: date):
    dias = ["segunda", "terca", "quarta", "quinta", "sexta"]
    dia_por_disc = {nome: idx % 5 for idx, nome in enumerate(disciplinas_nomes)}

    horario_path = config_dir / "horario.csv"
    if not horario_path.exists():
        with horario_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["dia_semana", "disciplina", "aulas"])
            for nome in disciplinas_nomes:
                w.writerow([dias[dia_por_disc[nome]], nome, "1,2"])
        log_item("OK", "Modelo criado", str(horario_path), "ajuste com sua grade semanal real")

    aval_path = config_dir / "avaliacoes.csv"
    if not aval_path.exists():
        base_dt = inicio + timedelta(days=14)
        with aval_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["data", "disciplina", "tipo", "peso"])
            for nome in disciplinas_nomes:
                wd_alvo = dia_por_disc[nome]
                delta = (wd_alvo - base_dt.weekday()) % 7
                d_exemplo = base_dt + timedelta(days=delta)
                w.writerow([fmt(d_exemplo), nome, "prova objetiva", "1"])
        log_item("OK", "Modelo criado", str(aval_path), "ajuste com as datas reais de avaliação")


def cmd_sync(config_dir_str: str, args):
    config_dir = Path(config_dir_str)
    print_secao("Sync — Autodescoberta Completa do i-Diário")
    base_url, state_file, perfil_existente = _resolver_base_url_e_state(config_dir, args.url)

    if not state_file.exists():
        raise ErroSessao(f"Sessão '{state_file}' não encontrada.", f"Rode primeiro: python main.py login --url {base_url}")

    print_status(f"Conectando a {base_url}...", "info")
    with import_playwright()() as p:
        b = p.chromium.launch(headless=not args.headed)
        c = b.new_context(storage_state=str(state_file))
        page = c.new_page()
        page.set_default_timeout(15000)

        executar_com_retry(lambda: page.goto(f"{base_url}/avaliacoes", wait_until="domcontentloaded"), tentativas=2)
        if "/usuarios/" in page.url:
            b.close()
            raise ErroSessao("Sessão expirada.", "Rode novamente: python main.py login")
        page.wait_for_selector("#filter_by_step_id", state="attached", timeout=15000)

        state_data = page.evaluate("""() => {
            const st = window.state || {};
            const stepEl = document.querySelector('#filter_by_step_id');
            let steps = [];
            try {
                steps = stepEl ? JSON.parse(stepEl.getAttribute('data-elements') || '[]') : [];
            } catch (e) {}
            return {
                unity: st.current_unity || null,
                school_year: st.current_school_year || null,
                classrooms: st.available_classrooms || [],
                disciplines: st.available_disciplines || [],
                profiles: st.profiles || [],
                steps_raw: steps,
            };
        }""")

        classrooms = state_data["classrooms"]
        if not classrooms:
            b.close()
            raise ErroConfiguracao("Nenhuma turma encontrada no perfil logado.", "Verifique se selecionou o perfil de Professor ao fazer login.")

        if args.classroom_id:
            turma = next((t for t in classrooms if int(t["id"]) == int(args.classroom_id)), None)
            if not turma:
                b.close()
                raise ErroValidacao(f"Turma ID {args.classroom_id} não encontrada.", f"IDs disponíveis: {[t['id'] for t in classrooms]}")
        else:
            turma = _escolher_item("Turma", classrooms, lambda t: f"{t['description']} (ID {t['id']})")
        classroom_id = int(turma["id"])
        turma_nome = turma["description"]

        # Lê grade_id e nome do ano em /avaliacoes/novo
        page.goto(f"{base_url}/avaliacoes/novo", wait_until="domcontentloaded")
        aval_meta = page.evaluate("""() => {
            const ts = document.querySelector('#avaliation_test_setting_id');
            const gr = document.querySelector('#avaliation_grade_ids');
            let gradeId = 0;
            let gradeName = '';
            if (gr) {
                let els = [];
                try { els = JSON.parse(gr.getAttribute('data-elements') || '[]'); } catch (e) {}
                if (gr.value) {
                    gradeId = parseInt(gr.value.split(',')[0], 10) || 0;
                    const found = els.find(x => String(x.id) === String(gradeId));
                    if (found) gradeName = found.name || found.text || '';
                }
                if (!gradeId) {
                    const valid = els.find(x => x.id && x.id !== 'empty');
                    if (valid) {
                        gradeId = parseInt(valid.id, 10) || 0;
                        gradeName = valid.name || valid.text || '';
                    }
                }
            }
            return {
                test_setting_id: ts && ts.value ? (parseInt(ts.value, 10) || 1) : 1,
                grade_id: gradeId,
                grade_name: gradeName,
            };
        }""")

        # Lê Calendário Letivo completo (etapas + datas de lançamento + eventos não letivos)
        ano_letivo = (state_data.get("school_year") or {}).get("name")
        with criar_spinner("Lendo calendário letivo e eventos (todas as páginas)..."):
            cal_info = _extrair_calendario_letivo(page, base_url, ano_letivo, turma_nome, aval_meta.get("grade_name", ""))

        etapas = parsear_etapas_select2(state_data["steps_raw"])
        if not etapas:
            b.close()
            raise ErroConfiguracao("Não foi possível ler os períodos (etapas) em /avaliacoes.", "Verifique se a turma possui calendário letivo configurado.")

        # Enriquece cada etapa com inicio_lancamento / fim_lancamento do calendário letivo
        for et in etapas:
            cal_et = cal_info["etapas_por_step_id"].get(et["step_id"])
            if cal_et:
                if cal_et.get("inicio_lancamento"):
                    et["inicio_lancamento"] = parse_data(cal_et["inicio_lancamento"])
                if cal_et.get("fim_lancamento"):
                    et["fim_lancamento"] = parse_data(cal_et["fim_lancamento"])

        hoje = date.today()
        if args.periodo:
            etapa = next((e for e in etapas if e["periodo"] == int(args.periodo)), None)
            if not etapa:
                b.close()
                raise ErroValidacao(f"Período {args.periodo} não encontrado.", f"Períodos disponíveis: {[e['periodo'] for e in etapas]}")
        else:
            idx_def = next(
                (i for i, e in enumerate(etapas) if e["inicio"] <= hoje <= e["fim_lancamento"]),
                len(etapas) - 1,
            )

            def _fmt_etapa(e):
                if hoje > e["fim_lancamento"]:
                    st = "[bold bright_red]ENCERRADO[/]"
                else:
                    st = "[bold bright_green]ABERTO[/]"
                return f"{e['nome']}  |  lanç. até {fmt(e['fim_lancamento'])}  {st}"

            etapa = _escolher_item("Período Letivo", etapas, _fmt_etapa, default_idx=idx_def)

        profs_turma = [pr for pr in state_data["profiles"] if int(pr.get("classroom_id", -1)) == classroom_id]
        if profs_turma:
            disciplinas_turma = [{"id": int(pr["discipline_id"]), "description": pr["description"]} for pr in profs_turma]
        else:
            disciplinas_turma = [{"id": int(d["id"]), "description": d["description"]} for d in state_data["disciplines"]]
        vistas_d, disciplinas_unicas = set(), []
        for d in disciplinas_turma:
            if d["id"] not in vistas_d:
                vistas_d.add(d["id"])
                disciplinas_unicas.append(d)

        page.goto(f"{base_url}/registros-de-conteudos-por-disciplina/novo", wait_until="domcontentloaded")
        meio_periodo = etapa["inicio"] + (etapa["fim"] - etapa["inicio"]) // 2
        datas_tentativa = [fmt(meio_periodo), fmt(etapa["inicio"]), fmt(etapa["fim"])]

        conteudos_por_disc = {}
        linhas_disc = []
        with criar_progresso() as prog:
            task = prog.add_task("Buscando conteúdos oficiais", total=len(disciplinas_unicas))
            for d in disciplinas_unicas:
                disc_id = d["id"]
                lista_c = []
                for dt_s in datas_tentativa:
                    resp_c = page.evaluate("""async ([clsId, dId, dtStr]) => {
                        const params = new URLSearchParams({
                            classroom_id: String(clsId),
                            discipline_id: String(dId),
                            date: String(dtStr),
                            fetch_for_discipline_records: 'true'
                        });
                        const r = await fetch('/conteudos.json?' + params.toString(), {
                            headers: {'Accept': 'application/json, text/javascript, */*; q=0.01', 'X-Requested-With': 'XMLHttpRequest'},
                            credentials: 'same-origin'
                        });
                        if (!r.ok) return [];
                        const j = await r.json();
                        return (j && Array.isArray(j.contents)) ? j.contents : [];
                    }""", [classroom_id, disc_id, dt_s])
                    if resp_c:
                        lista_c = resp_c
                        break
                conteudos_por_disc[disc_id] = lista_c
                linhas_disc.append([disc_id, normalizar_nome_disciplina(d["description"]), len(lista_c)])
                prog.update(task, advance=1)

        metodologias_por_disc = _extrair_metodologias_planos_ensino(page, base_url, etapa["periodo"])
        with criar_spinner("Coletando lista de alunos da turma..."):
            alunos = _extrair_alunos_do_diario(page, base_url)
        b.close()

    linhas_disc_full = []
    for d_id, nome_d, qtd_c in linhas_disc:
        qtd_m = len(metodologias_por_disc.get(nome_d, []))
        c_fmt = f"[bold bright_red]0 (sem plano)[/]" if qtd_c == 0 else f"[bold white]{qtd_c}[/]"
        m_fmt = f"[yellow]0 (padrão)[/]" if qtd_m == 0 else f"[bold bright_green]{qtd_m}[/]"
        linhas_disc_full.append([d_id, nome_d, c_fmt, m_fmt])
    print_tabela(
        f"Disciplinas, Conteúdos e Metodologia — {etapa['nome']}",
        [
            ("ID", "cyan", "right"),
            ("Disciplina", "bold white", "left"),
            ("Conteúdos", "dim", "right"),
            ("Atividades (Metodologia)", "bright_green", "right"),
        ],
        linhas_disc_full,
        caption=(
            f"{len(alunos)} alunos  ·  {len(cal_info['nao_letivos'])} feriados e "
            f"{len(cal_info['recessos'])} recessos do calendário  ·  {cal_info['max_aulas_turno']} aulas/turno"
        ),
    )

    etapas_serializadas = [
        {
            "periodo": e["periodo"],
            "step_id": e["step_id"],
            "nome": e["nome"],
            "inicio": e["inicio"].isoformat(),
            "fim": e["fim"].isoformat(),
            "inicio_lancamento": e["inicio_lancamento"].isoformat(),
            "fim_lancamento": e["fim_lancamento"].isoformat(),
        }
        for e in etapas
    ]

    perfil_descoberto = {
        "base_url": base_url,
        "periodo": etapa["periodo"],
        "step_id": etapa["step_id"],
        "classroom_id": classroom_id,
        "grade_id": aval_meta["grade_id"],
        "test_setting_id": aval_meta["test_setting_id"],
        "max_aulas_turno": cal_info["max_aulas_turno"],
        "inicio": etapa["inicio"].isoformat(),
        "fim": etapa["fim"].isoformat(),
        "inicio_lancamento": etapa["inicio_lancamento"].isoformat(),
        "fim_lancamento": etapa["fim_lancamento"].isoformat(),
        "etapas": etapas_serializadas,
        "nao_letivos": cal_info["nao_letivos"],
        "recessos": cal_info["recessos"],
    }
    perfil_final = mesclar_perfil(perfil_existente, perfil_descoberto)

    planos_path = config_dir / "planos_conteudo.json"
    planos_existente = {}
    if planos_path.exists():
        try:
            planos_existente = json.loads(planos_path.read_text(encoding="utf-8"))
        except Exception:
            planos_existente = {}
    planos_final = mesclar_planos(planos_existente, disciplinas_unicas, conteudos_por_disc, metodologias_por_disc)

    if args.dry_run:
        print_resumo(
            "Simulação (DRY-RUN) — Sync",
            [
                ("Turma", classroom_id),
                ("Período", f"{etapa['periodo']}º (até {fmt(etapa['fim_lancamento'])})"),
                ("Disciplinas", len(planos_final)),
                ("Eventos não letivos", len(cal_info["nao_letivos"]) + len(cal_info["recessos"])),
            ],
            nota_rodape="Nenhum arquivo foi gravado.",
        )
        return

    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "perfil.json").write_text(json.dumps(perfil_final, ensure_ascii=False, indent=2), encoding="utf-8")
    planos_path.write_text(json.dumps(planos_final, ensure_ascii=False, indent=2), encoding="utf-8")
    if alunos:
        (config_dir / "alunos.json").write_text(json.dumps(alunos, ensure_ascii=False, indent=2), encoding="utf-8")

    _criar_csvs_iniciais_se_ausentes(config_dir, list(planos_final.keys()), etapa["inicio"])

    print_resumo(
        f"Sync Concluído ({config_dir}/)",
        [
            ("Turma", classroom_id),
            ("Período", f"{etapa['periodo']}º (lanç. até {fmt(etapa['fim_lancamento'])})"),
            ("Disciplinas", len(planos_final)),
            ("Eventos não letivos", len(perfil_final["nao_letivos"])),
        ],
        nota_rodape="Use 'python main.py periodo' para alternar entre períodos sem rodar sync novamente.",
    )
