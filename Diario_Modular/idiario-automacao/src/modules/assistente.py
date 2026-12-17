"""Assistente interativo de terminal para editar horário, avaliações, feriados e alunos faltosos."""
import csv
import json
from pathlib import Path

from src.core.calendario import fmt, parse_data
from src.core.ui import (
    limpar_tela,
    perguntar,
    print_menu,
    print_secao,
    print_status,
    print_tabela,
)


def _ler_csv(path: Path) -> list:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter=";"))


def _gravar_csv(path: Path, fieldnames: list, rows: list):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, delimiter=";")
        w.writeheader()
        w.writerows(rows)


def _editar_feriados_recessos(perfil_path: Path):
    perfil = json.loads(perfil_path.read_text(encoding="utf-8"))
    while True:
        nls = perfil.get("nao_letivos", [])
        recs = perfil.get("recessos", [])
        print_secao("Feriados e Recessos (perfil.json)")
        linhas = [[f"F{i}", "Feriado", it["data"], it.get("motivo", "")] for i, it in enumerate(nls, 1)]
        linhas += [[f"R{i}", "Recesso", f"{r['inicio']} → {r['fim']}", r.get("motivo", "")] for i, r in enumerate(recs, 1)]
        if linhas:
            print_tabela("", [("Cód", "cyan", "right"), ("Tipo", "dim", "left"), ("Data(s)", "white", "left"), ("Motivo", "dim", "left")], linhas)
        else:
            print_status("Nenhum feriado ou recesso cadastrado.", "dim")

        print_menu([("", "white", [("1", "Adicionar feriado", ""), ("2", "Adicionar recesso", "intervalo de datas"), ("3", "Remover item", "ex.: F1 ou R1"), ("0", "Voltar", "")])])
        op = perguntar("Escolha", "0")
        if op == "0":
            break
        if op == "1":
            dt = parse_data(perguntar("Data (DD/MM/AAAA ou AAAA-MM-DD)"))
            motivo = perguntar("Motivo", "Não letivo")
            nls.append({"data": dt.isoformat(), "motivo": motivo})
            perfil["nao_letivos"] = nls
        elif op == "2":
            d1 = parse_data(perguntar("Data início (DD/MM/AAAA ou AAAA-MM-DD)"))
            d2 = parse_data(perguntar("Data fim (DD/MM/AAAA ou AAAA-MM-DD)"))
            motivo = perguntar("Motivo", "Recesso escolar")
            recs.append({"inicio": d1.isoformat(), "fim": d2.isoformat(), "motivo": motivo})
            perfil["recessos"] = recs
        elif op == "3":
            cod = perguntar("Código para remover (ex.: F1 ou R1)").upper()
            if cod.startswith("F") and cod[1:].isdigit():
                idx = int(cod[1:]) - 1
                if 0 <= idx < len(nls):
                    nls.pop(idx)
            elif cod.startswith("R") and cod[1:].isdigit():
                idx = int(cod[1:]) - 1
                if 0 <= idx < len(recs):
                    recs.pop(idx)
        perfil_path.write_text(json.dumps(perfil, ensure_ascii=False, indent=2), encoding="utf-8")
        print_status("Salvo em perfil.json.", "ok")


def _editar_horario(horario_path: Path):
    while True:
        rows = _ler_csv(horario_path)
        print_secao("Grade de Horários (horario.csv)")
        print_tabela(
            "",
            [("#", "cyan", "right"), ("Dia", "white", "left"), ("Disciplina", "bold white", "left"), ("Aulas", "dim", "left")],
            [[i, r["dia_semana"], r["disciplina"], r["aulas"]] for i, r in enumerate(rows, 1)],
        )
        print_menu([("", "white", [("1", "Adicionar aula", ""), ("2", "Remover linha", ""), ("0", "Voltar", "")])])
        op = perguntar("Escolha", "0")
        if op == "0":
            break
        if op == "1":
            dia = perguntar("Dia da semana (segunda, terca, quarta, quinta, sexta)").lower()
            disc = perguntar("Disciplina (ex.: Matemática)")
            aulas = perguntar("Aulas separadas por vírgula (ex.: 1,2)").replace(" ", "")
            if dia and disc and aulas:
                rows.append({"dia_semana": dia, "disciplina": disc, "aulas": aulas})
                _gravar_csv(horario_path, ["dia_semana", "disciplina", "aulas"], rows)
                print_status("Salvo em horario.csv.", "ok")
        elif op == "2":
            idx_s = perguntar("Número da linha para remover")
            if idx_s.isdigit() and 1 <= int(idx_s) <= len(rows):
                rows.pop(int(idx_s) - 1)
                _gravar_csv(horario_path, ["dia_semana", "disciplina", "aulas"], rows)
                print_status("Linha removida.", "ok")


def _editar_avaliacoes(aval_path: Path):
    while True:
        rows = _ler_csv(aval_path)
        print_secao("Cronograma de Avaliações (avaliacoes.csv)")
        print_tabela(
            "",
            [("#", "cyan", "right"), ("Data", "cyan", "left"), ("Disciplina", "bold white", "left"), ("Tipo", "white", "left"), ("Peso", "dim", "right")],
            [[i, r["data"], r["disciplina"], r["tipo"], r.get("peso", 1)] for i, r in enumerate(rows, 1)],
        )
        print_menu([("", "white", [("1", "Adicionar avaliação", ""), ("2", "Remover avaliação", ""), ("0", "Voltar", "")])])
        op = perguntar("Escolha", "0")
        if op == "0":
            break
        if op == "1":
            dt = parse_data(perguntar("Data (DD/MM/AAAA)"))
            disc = perguntar("Disciplina")
            tipo = perguntar("Tipo (ex.: prova objetiva, trabalho escrito)")
            peso = perguntar("Peso", "1")
            if disc and tipo:
                rows.append({"data": fmt(dt), "disciplina": disc, "tipo": tipo, "peso": peso})
                _gravar_csv(aval_path, ["data", "disciplina", "tipo", "peso"], rows)
                print_status("Salvo em avaliacoes.csv.", "ok")
        elif op == "2":
            idx_s = perguntar("Número da linha para remover")
            if idx_s.isdigit() and 1 <= int(idx_s) <= len(rows):
                rows.pop(int(idx_s) - 1)
                _gravar_csv(aval_path, ["data", "disciplina", "tipo", "peso"], rows)
                print_status("Avaliação removida.", "ok")


def _editar_alunos_faltosos(config_dir: Path):
    perfil_path = config_dir / "perfil.json"
    alunos_path = config_dir / "alunos.json"
    perfil = json.loads(perfil_path.read_text(encoding="utf-8"))
    atuais = set(int(x) for x in perfil.get("alunos_faltosos_ids", []))
    if not alunos_path.exists():
        print_status("Arquivo alunos.json não encontrado. Rode 'sync' primeiro.", "aviso")
        return
    alunos = json.loads(alunos_path.read_text(encoding="utf-8"))
    print_secao("Alunos da Turma (* = marcado na lista de faltosos)")
    print_tabela(
        "",
        [("Faltoso", "cyan", "center"), ("Seq", "dim", "right"), ("Nome", "white", "left"), ("ID", "dim", "right")],
        [["*" if int(a["student_id"]) in atuais else "", a["seq"], a["nome"], a["student_id"]] for a in alunos],
    )
    entrada = perguntar("Sequenciais separados por vírgula (ou 'nenhum' para limpar, Enter para cancelar)")
    if not entrada:
        return
    if entrada.lower() == "nenhum":
        perfil["alunos_faltosos_ids"] = []
    else:
        seqs = {int(x.strip()) for x in entrada.split(",") if x.strip().isdigit()}
        perfil["alunos_faltosos_ids"] = [int(a["student_id"]) for a in alunos if int(a["seq"]) in seqs]
    perfil_path.write_text(json.dumps(perfil, ensure_ascii=False, indent=2), encoding="utf-8")
    print_status(f"Salvo: {len(perfil['alunos_faltosos_ids'])} aluno(s) na lista de faltosos.", "ok")


def cmd_configurar(config_dir_str: str, _args):
    cdir = Path(config_dir_str)
    perfil_path = cdir / "perfil.json"
    if not perfil_path.exists():
        print_status(f"Configuração '{cdir}' não encontrada. Rode 'sync' primeiro.", "aviso")
        return

    while True:
        limpar_tela()
        print_secao(f"Assistente de Configuração ({cdir})")
        print_menu([
            ("", "white", [
                ("1", "Feriados e recessos", "perfil.json"),
                ("2", "Grade de horários", "horario.csv"),
                ("3", "Cronograma de avaliações", "avaliacoes.csv"),
                ("4", "Alunos faltosos", "alunos.json → perfil.json"),
                ("0", "Voltar", "Retorna ao menu principal"),
            ])
        ])
        try:
            op = perguntar("Escolha", "0")
        except (EOFError, KeyboardInterrupt):
            return
        if op == "0":
            return
        try:
            if op == "1":
                _editar_feriados_recessos(perfil_path)
            elif op == "2":
                _editar_horario(cdir / "horario.csv")
            elif op == "3":
                _editar_avaliacoes(cdir / "avaliacoes.csv")
            elif op == "4":
                _editar_alunos_faltosos(cdir)
            else:
                print_status("Opção inválida.", "aviso")
        except KeyboardInterrupt:
            print_status("\nEdição cancelada.", "aviso")
        except Exception as e:
            print_status(f"Erro: {e}", "erro")
