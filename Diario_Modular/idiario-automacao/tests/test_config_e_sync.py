import tempfile
import unittest
from datetime import date
from pathlib import Path

from src.core.config_loader import carregar_config
from src.modules.sync import (
    _criar_csvs_iniciais_se_ausentes,
    mesclar_perfil,
    mesclar_planos,
    normalizar_nome_disciplina,
    parsear_etapas_select2,
    parsear_metodologia_html,
)


class TestConfigESync(unittest.TestCase):
    def test_carregar_config_padrao(self):
        cfg = carregar_config("config", "logs")
        self.assertEqual(cfg.periodo, 4)
        self.assertEqual(cfg.classroom_id, 743)
        self.assertGreaterEqual(len(cfg.disciplinas), 8)
        self.assertIn(date(2026, 10, 30), cfg.nao_letivos)
        self.assertIn(date(2026, 12, 25), cfg.nao_letivos)

    def test_parsers_sync(self):
        self.assertEqual(normalizar_nome_disciplina("História (EJAI)"), "História")
        etapas = parsear_etapas_select2([
            {"id": "empty", "name": ""},
            {"id": 3664, "name": "4º Período (28/10/2026 a 12/01/2027)"},
        ])
        self.assertEqual(len(etapas), 1)
        self.assertEqual(etapas[0]["step_id"], 3664)
        self.assertEqual(etapas[0]["inicio"], date(2026, 10, 28))

    def test_merge_preserva_customizacoes(self):
        perf = mesclar_perfil(
            {"nao_letivos": [{"data": "2026-11-02", "motivo": "Finados"}], "alunos_faltosos_ids": [99]},
            {
                "base_url": "https://x.gov.br", "periodo": 4, "step_id": 3664,
                "classroom_id": 743, "grade_id": 4, "inicio": "2026-10-28", "fim": "2027-01-12",
            },
        )
        self.assertEqual(perf["alunos_faltosos_ids"], [99])
        self.assertEqual(len(perf["nao_letivos"]), 1)

        planos = mesclar_planos(
            {"Arte": {"disc_id": 18, "fixacao": "custom", "atividades": ["a1"], "conteudos": []}},
            [{"id": 18, "description": "Arte (EJAI)"}],
            {18: [{"id": 200389, "description": "Artes visuais"}]},
        )
        self.assertEqual(planos["Arte"]["fixacao"], "custom")
        self.assertEqual(planos["Arte"]["conteudos"][0]["id"], 200389)

    def test_criar_csvs_iniciais_alinhados(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            _criar_csvs_iniciais_se_ausentes(tdir, ["Arte", "Ciências"], date(2026, 10, 28))
            self.assertTrue((tdir / "horario.csv").exists())
            self.assertTrue((tdir / "avaliacoes.csv").exists())


    def test_parsear_metodologia_html(self):
        raw = (
            "&lt;p&gt;• Aulas dialogadas com a turma &lt;br&gt;"
            "• Atividades em grupo • Construção de gráficos &lt;br&gt;"
            "• Aulas dialogadas com a turma.&lt;/p&gt;"
        )
        ativs = parsear_metodologia_html(raw)
        self.assertEqual(
            ativs,
            ["Aulas dialogadas com a turma", "Atividades em grupo", "Construção de gráficos"],
        )

        planos = mesclar_planos(
            {},
            [{"id": 14, "description": "Matemática (EJAI)"}],
            {14: [{"id": 200362, "description": "Frações"}]},
            metodologias_por_disc={"Matemática": ativs},
        )
        self.assertEqual(planos["Matemática"]["atividades"], ativs)


if __name__ == "__main__":
    unittest.main()
