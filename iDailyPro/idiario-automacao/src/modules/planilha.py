"""Exportação de modelo Excel (.xlsx) e importação de dados pedagógicos para config/."""
import csv
import json
import sys
from datetime import date, datetime
from pathlib import Path

from src.core.calendario import fmt, parse_data
from src.core.erros import ErroDependencia
from src.core.ui import print_resumo, print_secao, print_status


def _import_openpyxl():
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill
        return openpyxl, Font, PatternFill
    except ImportError:
        raise ErroDependencia("Biblioteca 'openpyxl' não instalada.", "Rode: pip install openpyxl")


def _cell_to_date_str(val) -> str:
    """Converte célula do Excel (date, datetime ou string) para DD/MM/AAAA."""
    if val is None:
        return ""
    if isinstance(val, datetime):
        return fmt(val.date())
    if isinstance(val, date):
        return fmt(val)
    s = str(val).strip()
    if not s:
        return ""
    return fmt(parse_data(s))


def _cell_to_iso_str(val) -> str:
    """Converte célula do Excel (date, datetime ou string) para AAAA-MM-DD."""
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    s = str(val).strip()
    if not s:
        return ""
    return parse_data(s).isoformat()


def exportar_modelo_xlsx(config_dir: Path, destino: Path) -> Path:
    """
    Gera um arquivo .xlsx pronto para edição no Excel com 3 abas:
      - Horario (dia_semana, disciplina, aulas)
      - Avaliacoes (data, disciplina, tipo, peso)
      - Feriados_Recessos (tipo, inicio, fim, motivo)
    Se config/ já tiver dados, pré-preenche a planilha com os valores atuais.
    """
    openpyxl, Font, PatternFill = _import_openpyxl()
    wb = openpyxl.Workbook()

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")

    def style_header(ws, widths):
        for col_idx, width in enumerate(widths, 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill
            col_letter = openpyxl.utils.get_column_letter(col_idx)
            ws.column_dimensions[col_letter].width = width

    # --- Aba 1: Horario ---
    ws_hor = wb.active
    ws_hor.title = "Horario"
    ws_hor.append(["dia_semana", "disciplina", "aulas"])
    horario_path = config_dir / "horario.csv"
    if horario_path.exists():
        with horario_path.open(encoding="utf-8") as f:
            for row in csv.DictReader(f, delimiter=";"):
                ws_hor.append([row.get("dia_semana", ""), row.get("disciplina", ""), row.get("aulas", "")])
    else:
        ws_hor.append(["segunda", "Matemática", "1,2"])
        ws_hor.append(["terca", "Língua Portuguesa", "3,4"])
    style_header(ws_hor, [16, 26, 14])

    # --- Aba 2: Avaliacoes ---
    ws_aval = wb.create_sheet("Avaliacoes")
    ws_aval.append(["data", "disciplina", "tipo", "peso"])
    aval_path = config_dir / "avaliacoes.csv"
    if aval_path.exists():
        with aval_path.open(encoding="utf-8") as f:
            for row in csv.DictReader(f, delimiter=";"):
                ws_aval.append([
                    row.get("data", ""),
                    row.get("disciplina", ""),
                    row.get("tipo", ""),
                    int(row.get("peso") or 1),
                ])
    else:
        ws_aval.append(["10/11/2026", "Matemática", "prova objetiva", 1])
    style_header(ws_aval, [15, 26, 36, 10])

    # --- Aba 3: Feriados_Recessos ---
    ws_fer = wb.create_sheet("Feriados_Recessos")
    ws_fer.append(["tipo", "inicio", "fim", "motivo"])
    perfil_path = config_dir / "perfil.json"
    if perfil_path.exists():
        try:
            perfil = json.loads(perfil_path.read_text(encoding="utf-8"))
            for nl in perfil.get("nao_letivos", []):
                dt_br = _cell_to_date_str(nl.get("data"))
                ws_fer.append(["feriado", dt_br, dt_br, nl.get("motivo", "")])
            for rec in perfil.get("recessos", []):
                ws_fer.append([
                    "recesso",
                    _cell_to_date_str(rec.get("inicio")),
                    _cell_to_date_str(rec.get("fim")),
                    rec.get("motivo", ""),
                ])
        except Exception:
            pass
    if ws_fer.max_row == 1:
        ws_fer.append(["feriado", "02/11/2026", "02/11/2026", "Finados"])
        ws_fer.append(["recesso", "23/12/2026", "04/01/2027", "Recesso de Natal e Ano Novo"])
    style_header(ws_fer, [14, 15, 15, 38])

    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(destino))
    return destino


def ler_planilha_xlsx(arquivo_xlsx: Path) -> dict:
    """Lê e valida as abas Horario, Avaliacoes e Feriados_Recessos de um .xlsx."""
    openpyxl, _, _ = _import_openpyxl()
    if not arquivo_xlsx.exists():
        raise FileNotFoundError(f"Planilha não encontrada: {arquivo_xlsx}")

    wb = openpyxl.load_workbook(str(arquivo_xlsx), data_only=True)
    abas_norm = {name.strip().lower(): name for name in wb.sheetnames}

    resultado = {"horario": None, "avaliacoes": None, "nao_letivos": None, "recessos": None}

    if "horario" in abas_norm:
        ws = wb[abas_norm["horario"]]
        linhas = []
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not row or all(v is None or str(v).strip() == "" for v in row[:3]):
                continue
            dia = str(row[0] or "").strip()
            disc = str(row[1] or "").strip()
            aulas = str(row[2] or "").strip().replace(" ", "")
            if not dia or not disc or not aulas:
                raise ValueError(f"Aba 'Horario', linha {idx}: preencha dia_semana, disciplina e aulas.")
            linhas.append([dia, disc, aulas])
        resultado["horario"] = linhas

    if "avaliacoes" in abas_norm:
        ws = wb[abas_norm["avaliacoes"]]
        linhas = []
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not row or all(v is None or str(v).strip() == "" for v in row[:3]):
                continue
            dt_br = _cell_to_date_str(row[0])
            disc = str(row[1] or "").strip()
            tipo = str(row[2] or "").strip()
            peso = int(row[3]) if len(row) > 3 and row[3] not in (None, "") else 1
            if not dt_br or not disc or not tipo:
                raise ValueError(f"Aba 'Avaliacoes', linha {idx}: preencha data, disciplina e tipo.")
            linhas.append([dt_br, disc, tipo, str(peso)])
        resultado["avaliacoes"] = linhas

    if "feriados_recessos" in abas_norm:
        ws = wb[abas_norm["feriados_recessos"]]
        nao_letivos, recessos = [], []
        for idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not row or all(v is None or str(v).strip() == "" for v in row[:2]):
                continue
            tipo = str(row[0] or "feriado").strip().lower()
            ini_iso = _cell_to_iso_str(row[1])
            fim_iso = _cell_to_iso_str(row[2]) if len(row) > 2 and row[2] not in (None, "") else ini_iso
            motivo = str(row[3] or "").strip() if len(row) > 3 else ""
            if not ini_iso:
                raise ValueError(f"Aba 'Feriados_Recessos', linha {idx}: data inicial obrigatória.")
            if tipo.startswith("rec") or fim_iso != ini_iso:
                recessos.append({"inicio": ini_iso, "fim": fim_iso, "motivo": motivo or "Recesso escolar"})
            else:
                nao_letivos.append({"data": ini_iso, "motivo": motivo or "Feriado / não letivo"})
        resultado["nao_letivos"] = nao_letivos
        resultado["recessos"] = recessos

    return resultado


def importar_planilha_xlsx(config_dir: Path, arquivo_xlsx: Path, dry_run: bool = False) -> dict:
    dados = ler_planilha_xlsx(arquivo_xlsx)
    resumo = {
        "horario": len(dados["horario"]) if dados["horario"] is not None else 0,
        "avaliacoes": len(dados["avaliacoes"]) if dados["avaliacoes"] is not None else 0,
        "nao_letivos": len(dados["nao_letivos"]) if dados["nao_letivos"] is not None else 0,
        "recessos": len(dados["recessos"]) if dados["recessos"] is not None else 0,
    }
    if dry_run:
        return resumo

    config_dir.mkdir(parents=True, exist_ok=True)
    if dados["horario"] is not None:
        with (config_dir / "horario.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["dia_semana", "disciplina", "aulas"])
            w.writerows(dados["horario"])

    if dados["avaliacoes"] is not None:
        with (config_dir / "avaliacoes.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["data", "disciplina", "tipo", "peso"])
            w.writerows(dados["avaliacoes"])

    if dados["nao_letivos"] is not None or dados["recessos"] is not None:
        perfil_path = config_dir / "perfil.json"
        if perfil_path.exists():
            perfil = json.loads(perfil_path.read_text(encoding="utf-8"))
            if dados["nao_letivos"] is not None:
                perfil["nao_letivos"] = dados["nao_letivos"]
            if dados["recessos"] is not None:
                perfil["recessos"] = dados["recessos"]
            perfil_path.write_text(json.dumps(perfil, ensure_ascii=False, indent=2), encoding="utf-8")

    return resumo


def cmd_template_xlsx(config_dir_str: str, args):
    cdir = Path(config_dir_str)
    destino = Path(args.saida) if args.saida else (cdir / "modelo_turma.xlsx")
    out = exportar_modelo_xlsx(cdir, destino)
    print_secao("Planilha Excel (.xlsx)")
    print_status(f"Modelo gerado em: {out}", "ok")
    print_status(f'Edite no Excel/LibreOffice e importe com: python main.py --config-dir {config_dir_str} import-xlsx "{out}"', "dim")


def cmd_import_xlsx(config_dir_str: str, args):
    cdir = Path(config_dir_str)
    arq = Path(args.arquivo)
    resumo = importar_planilha_xlsx(cdir, arq, dry_run=args.dry_run)
    print_secao("Importação de Planilha (.xlsx)")
    titulo = "Simulação (DRY-RUN) — Importação .xlsx" if args.dry_run else "Importação .xlsx Concluída"
    nota = (
        "Nenhum arquivo foi alterado."
        if args.dry_run
        else f"Arquivos atualizados em '{cdir}/'. Rode 'python main.py --config-dir {config_dir_str} test-self' para validar."
    )
    print_resumo(
        titulo,
        [
            ("Horário", f"{resumo['horario']} linhas"),
            ("Avaliações", f"{resumo['avaliacoes']} linhas"),
            ("Feriados", resumo["nao_letivos"]),
            ("Recessos", resumo["recessos"]),
        ],
        nota_rodape=nota,
    )


def exportar_planilha_notas_faltas(cfg, destino: Path) -> Path:
    """
    Gera planilha .xlsx com 2 abas para lançamento REAL (sem sorteio):
      - Notas_Reais  : student_id | aluno | <data | disciplina | descricao> ...
      - Faltas_Reais : student_id | aluno | <DD/MM/AAAA> ... (marque 'F' ou 'X' para falta)
    """
    from src.modules.avaliacoes import montar_lista_avaliacoes
    from src.modules.frequencia import gerar_agenda_frequencia

    openpyxl, Font, PatternFill = _import_openpyxl()
    wb = openpyxl.Workbook()
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")

    alunos_path = cfg.config_dir / "alunos.json"
    if alunos_path.exists():
        alunos = json.loads(alunos_path.read_text(encoding="utf-8"))
    else:
        alunos = [{"seq": 1, "student_id": 10001, "nome": "Exemplo de Aluno (rode sync para listar reais)"}]

    avals = montar_lista_avaliacoes(cfg)
    agenda = gerar_agenda_frequencia(cfg, cfg.fim)
    dias_unicos = sorted({d for d, _, _ in agenda})

    # --- Aba Notas_Reais ---
    ws_n = wb.active
    ws_n.title = "Notas_Reais"
    cols_n = ["student_id", "aluno"] + [f"{fmt(a['data'])} | {a['disciplina']} | {a['descricao']}" for a in avals]
    ws_n.append(cols_n)
    for a in alunos:
        ws_n.append([a["student_id"], a["nome"]] + [""] * len(avals))
    for idx in range(1, len(cols_n) + 1):
        c = ws_n.cell(row=1, column=idx)
        c.font = header_font
        c.fill = header_fill
        ws_n.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = 14 if idx == 1 else (30 if idx == 2 else 22)

    # --- Aba Faltas_Reais ---
    ws_f = wb.create_sheet("Faltas_Reais")
    cols_f = ["student_id", "aluno"] + [fmt(d) for d in dias_unicos]
    ws_f.append(cols_f)
    for a in alunos:
        ws_f.append([a["student_id"], a["nome"]] + [""] * len(dias_unicos))
    for idx in range(1, len(cols_f) + 1):
        c = ws_f.cell(row=1, column=idx)
        c.font = header_font
        c.fill = header_fill
        ws_f.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = 14 if idx == 1 else (30 if idx == 2 else 13)

    destino.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(destino))
    return destino


def ler_notas_reais_xlsx(arquivo_xlsx: Path) -> dict:
    """
    Lê a aba 'Notas_Reais' e retorna:
      {(data_br, disciplina, descricao_lower): {str(student_id): str(nota)}}
    """
    openpyxl, _, _ = _import_openpyxl()
    if not arquivo_xlsx.exists():
        raise FileNotFoundError(f"Planilha de notas não encontrada: {arquivo_xlsx}")
    wb = openpyxl.load_workbook(str(arquivo_xlsx), data_only=True)
    abas = {n.strip().lower(): n for n in wb.sheetnames}
    if "notas_reais" not in abas:
        raise ValueError("Aba 'Notas_Reais' não encontrada na planilha.")
    ws = wb[abas["notas_reais"]]
    headers = [str(c or "").strip() for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
    col_chaves = {}
    for idx, h in enumerate(headers[2:], start=2):
        partes = [p.strip() for p in h.split("|")]
        if len(partes) >= 3:
            col_chaves[idx] = (partes[0], partes[1], partes[2].lower())

    resultado = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or row[0] in (None, ""):
            continue
        sid = str(int(row[0]))
        for idx, chave in col_chaves.items():
            if idx < len(row) and row[idx] not in (None, ""):
                val = str(row[idx]).strip()
                if val.endswith(".0"):
                    val = val[:-2]
                resultado.setdefault(chave, {})[sid] = val
    return resultado


def ler_faltas_reais_xlsx(arquivo_xlsx: Path) -> dict:
    """
    Lê a aba 'Faltas_Reais' e retorna:
      {date(...): {int(student_id), ...}}
    Qualquer célula preenchida com F, X, 1, S ou FALTA conta como ausência.
    """
    openpyxl, _, _ = _import_openpyxl()
    if not arquivo_xlsx.exists():
        raise FileNotFoundError(f"Planilha de faltas não encontrada: {arquivo_xlsx}")
    wb = openpyxl.load_workbook(str(arquivo_xlsx), data_only=True)
    abas = {n.strip().lower(): n for n in wb.sheetnames}
    if "faltas_reais" not in abas:
        raise ValueError("Aba 'Faltas_Reais' não encontrada na planilha.")
    ws = wb[abas["faltas_reais"]]
    headers = list(next(ws.iter_rows(min_row=1, max_row=1, values_only=True)))
    col_datas = {}
    for idx, h in enumerate(headers[2:], start=2):
        dt_s = _cell_to_date_str(h)
        if dt_s:
            col_datas[idx] = parse_data(dt_s)

    resultado = {d: set() for d in col_datas.values()}
    marcadores = {"f", "x", "1", "s", "sim", "falta", "ausente"}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or row[0] in (None, ""):
            continue
        sid = int(row[0])
        for idx, dt in col_datas.items():
            if idx < len(row) and row[idx] not in (None, ""):
                if str(row[idx]).strip().lower() in marcadores:
                    resultado[dt].add(sid)
    return resultado


def cmd_template_diario_xlsx(cfg, args):
    destino = Path(args.saida) if args.saida else (cfg.config_dir / "notas_e_faltas.xlsx")
    out = exportar_planilha_notas_faltas(cfg, destino)
    print_secao("Planilha de Notas e Faltas Reais (.xlsx)")
    print_status(f"Planilha gerada em: {out}", "ok")
    print_status(
        f'Preencha no Excel e use com --arquivo-notas "{out}" (em notas) ou --arquivo-faltas "{out}" (em frequencia).',
        "dim",
    )
