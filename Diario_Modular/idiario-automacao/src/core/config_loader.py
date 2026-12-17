"""Carregamento e validação dos arquivos externos de configuração (config/)."""
import csv
import json
import os
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from src.core.calendario import parse_data
from src.core.erros import ErroConfiguracao

DIAS_SEMANA_MAP = {
    "segunda": 0, "segunda-feira": 0, "seg": 0, "0": 0,
    "terca": 1, "terca-feira": 1, "ter": 1, "1": 1,
    "quarta": 2, "quarta-feira": 2, "qua": 2, "2": 2,
    "quinta": 3, "quinta-feira": 3, "qui": 3, "3": 3,
    "sexta": 4, "sexta-feira": 4, "sex": 4, "4": 4,
    "sabado": 5, "sab": 5, "5": 5,
}


def _norm(texto: str) -> str:
    s = unicodedata.normalize("NFKD", (texto or "").strip().lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


@dataclass
class ConfigProjeto:
    config_dir: Path
    logs_dir: Path
    base_url: str
    state_file: Path
    periodo: int
    step_id: int
    classroom_id: int
    grade_id: int
    test_setting_id: int
    inicio: date
    fim: date
    limite_data_hoje: bool
    max_aulas_turno: int = 5
    inicio_lancamento: Optional[date] = None
    fim_lancamento: Optional[date] = None
    etapas: list = field(default_factory=list)
    nao_letivos: dict = field(default_factory=dict)
    alunos_faltosos_ids: list = field(default_factory=list)
    horario: dict = field(default_factory=dict)
    disciplinas: dict = field(default_factory=dict)
    provas: dict = field(default_factory=dict)
    pesos_provas: dict = field(default_factory=dict)

    @property
    def disc_id_para_conteudos(self) -> dict:
        return {
            info["disc_id"]: [c["id"] for c in info["conteudos"]]
            for info in self.disciplinas.values()
        }

    def periodo_encerrado(self, referencia: Optional[date] = None) -> bool:
        """Retorna True se a data de referência ultrapassou a data final de lançamentos do período."""
        ref = referencia or date.today()
        if self.fim_lancamento is not None:
            return ref > self.fim_lancamento
        return False


def _ler_json_seguro(path: Path, dica: str) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ErroConfiguracao(
            f"Erro de sintaxe em '{path}' (linha {e.lineno}, coluna {e.colno}): {e.msg}",
            dica,
        ) from e


def trocar_periodo_no_perfil(config_dir: Path, novo_periodo: int) -> dict:
    """Alterna o período ativo em perfil.json usando a lista 'etapas' salva pelo sync."""
    perfil_path = config_dir / "perfil.json"
    if not perfil_path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {perfil_path}")
    perfil = _ler_json_seguro(perfil_path, "Verifique vírgulas e aspas em perfil.json ou rode 'sync'.")
    etapas = perfil.get("etapas") or []
    alvo = next((e for e in etapas if int(e.get("periodo", -1)) == int(novo_periodo)), None)
    if not alvo:
        disponiveis = [e.get("periodo") for e in etapas]
        raise ValueError(
            f"Período {novo_periodo} não encontrado em perfil.json (disponíveis: {disponiveis}). "
            f"Rode 'python main.py sync' para atualizar o calendário letivo."
        )
    perfil["periodo"] = int(alvo["periodo"])
    perfil["step_id"] = int(alvo["step_id"])
    perfil["inicio"] = alvo["inicio"]
    perfil["fim"] = alvo["fim"]
    if alvo.get("inicio_lancamento"):
        perfil["inicio_lancamento"] = alvo["inicio_lancamento"]
    if alvo.get("fim_lancamento"):
        perfil["fim_lancamento"] = alvo["fim_lancamento"]
    perfil_path.write_text(json.dumps(perfil, ensure_ascii=False, indent=2), encoding="utf-8")
    return alvo


def carregar_config(config_dir: str = "config", logs_dir: str = "logs") -> ConfigProjeto:
    cdir = Path(config_dir)
    ldir = Path(logs_dir)
    ldir.mkdir(parents=True, exist_ok=True)

    perfil_path = cdir / "perfil.json"
    horario_path = cdir / "horario.csv"
    aval_path = cdir / "avaliacoes.csv"
    planos_path = cdir / "planos_conteudo.json"

    for arq in (perfil_path, horario_path, aval_path, planos_path):
        if not arq.exists():
            raise FileNotFoundError(
                f"Arquivo de configuração não encontrado: {arq}. "
                f"Copie a pasta 'config.example' para '{cdir}' ou rode 'python main.py sync'."
            )

    perfil = _ler_json_seguro(perfil_path, "Verifique vírgulas e aspas em perfil.json ou rode 'sync'.")
    for campo_obrig in ("base_url", "periodo", "step_id", "classroom_id", "grade_id", "inicio", "fim"):
        if campo_obrig not in perfil:
            raise ErroConfiguracao(
                f"Campo obrigatório '{campo_obrig}' ausente em '{perfil_path}'.",
                "Rode 'python main.py sync' ou compare com 'config.example/perfil.json'.",
            )

    base_url = os.environ.get("DIARIO_URL", perfil["base_url"]).rstrip("/")
    inicio = parse_data(perfil["inicio"])
    fim = parse_data(perfil["fim"])
    if inicio > fim:
        raise ValueError(f"Data inicial ({inicio}) não pode ser posterior à final ({fim}).")

    inicio_lanc = parse_data(perfil["inicio_lancamento"]) if perfil.get("inicio_lancamento") else None
    fim_lanc = parse_data(perfil["fim_lancamento"]) if perfil.get("fim_lancamento") else None

    nao_letivos = {}
    for item in perfil.get("nao_letivos", []):
        nao_letivos[parse_data(item["data"])] = item.get("motivo", "Não letivo")
    for rec in perfil.get("recessos", []):
        d_ini = parse_data(rec["inicio"])
        d_fim = parse_data(rec["fim"])
        motivo = rec.get("motivo", "Recesso escolar")
        d = d_ini
        while d <= d_fim:
            nao_letivos[d] = motivo
            d += timedelta(days=1)

    planos_raw = _ler_json_seguro(planos_path, "Rode 'python main.py sync' para regenerar planos_conteudo.json.")
    disciplinas = {}
    for nome, dados in planos_raw.items():
        conteudos = [{"id": int(c["id"]), "descricao": c["descricao"].strip()} for c in dados["conteudos"]]
        disciplinas[nome] = {
            "disc_id": int(dados["disc_id"]),
            "fixacao": dados.get("fixacao", "exercícios de fixação no caderno").strip(),
            "atividades": [a.strip() for a in dados.get("atividades", ["Atividade dialogada em sala"])],
            "conteudos": conteudos,
        }

    horario = {}
    with horario_path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter=";"):
            dia_key = _norm(row["dia_semana"])
            if dia_key not in DIAS_SEMANA_MAP:
                raise ValueError(f"Dia da semana inválido em horario.csv: {row['dia_semana']!r}")
            wd = DIAS_SEMANA_MAP[dia_key]
            disc = row["disciplina"].strip()
            aulas = [int(x.strip()) for x in row["aulas"].split(",") if x.strip()]
            if not aulas:
                raise ValueError(f"Lista de aulas vazia em horario.csv para {disc}")
            horario.setdefault(wd, []).append((disc, aulas))

    provas = {nome: [] for nome in disciplinas}
    pesos_provas = {}
    with aval_path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter=";"):
            dt = parse_data(row["data"])
            disc = row["disciplina"].strip()
            tipo = row["tipo"].strip()
            peso = int(row.get("peso") or 1)
            provas.setdefault(disc, []).append((dt, tipo))
            pesos_provas[(disc, dt, tipo.lower())] = peso

    for disc in provas:
        provas[disc].sort(key=lambda x: x[0])

    return ConfigProjeto(
        config_dir=cdir,
        logs_dir=ldir,
        base_url=base_url,
        state_file=Path(perfil.get("state_file", "estado_login.json")),
        periodo=int(perfil["periodo"]),
        step_id=int(perfil["step_id"]),
        classroom_id=int(perfil["classroom_id"]),
        grade_id=int(perfil["grade_id"]),
        test_setting_id=int(perfil.get("test_setting_id", 1)),
        inicio=inicio,
        fim=fim,
        limite_data_hoje=bool(perfil.get("limite_data_hoje", True)),
        max_aulas_turno=int(perfil.get("max_aulas_turno", 5)),
        inicio_lancamento=inicio_lanc,
        fim_lancamento=fim_lanc,
        etapas=perfil.get("etapas", []),
        nao_letivos=nao_letivos,
        alunos_faltosos_ids=[int(x) for x in perfil.get("alunos_faltosos_ids", [])],
        horario=horario,
        disciplinas=disciplinas,
        provas=provas,
        pesos_provas=pesos_provas,
    )
