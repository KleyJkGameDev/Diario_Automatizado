import random
import tempfile
import unittest
from pathlib import Path

from src.core.config_loader import carregar_config
from src.modules.avaliacoes import montar_lista_avaliacoes
from src.modules.conteudos import montar_plano_conteudos
from src.modules.frequencia import gerar_agenda_frequencia, sortear_faltas_por_dia
from src.modules.planilha import exportar_modelo_xlsx, importar_planilha_xlsx


class TestPlanilhaEModulos(unittest.TestCase):
    def setUp(self):
        self.cfg = carregar_config("config", "logs")

    def test_plano_conteudos_e_frequencia_consistentes(self):
        plano, avisos = montar_plano_conteudos(self.cfg, self.cfg.fim)
        self.assertEqual(avisos, [])
        agenda = gerar_agenda_frequencia(self.cfg, self.cfg.fim)
        self.assertEqual(len(plano), len(agenda))
        self.assertEqual(len(plano), 117)

    def test_faltas_zero_e_cem(self):
        agenda = gerar_agenda_frequencia(self.cfg, self.cfg.fim)
        f0 = sortear_faltas_por_dia(self.cfg, agenda, 0, random.Random(42))
        self.assertTrue(all(len(v) == 0 for v in f0.values()))
        f100 = sortear_faltas_por_dia(self.cfg, agenda, 100, random.Random(42))
        self.assertTrue(all(len(v) == len(self.cfg.alunos_faltosos_ids) for v in f100.values()))

    def test_avaliacoes_24(self):
        avals = montar_lista_avaliacoes(self.cfg)
        self.assertEqual(len(avals), 24)

    def test_roundtrip_xlsx(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            xlsx = exportar_modelo_xlsx(self.cfg.config_dir, tdir / "modelo.xlsx")
            self.assertTrue(xlsx.exists())
            resumo = importar_planilha_xlsx(tdir / "cfg_novo", xlsx, dry_run=False)
            self.assertEqual(resumo["horario"], 14)
            self.assertEqual(resumo["avaliacoes"], 24)
            self.assertTrue((tdir / "cfg_novo" / "horario.csv").exists())
            self.assertTrue((tdir / "cfg_novo" / "avaliacoes.csv").exists())


if __name__ == "__main__":
    unittest.main()
