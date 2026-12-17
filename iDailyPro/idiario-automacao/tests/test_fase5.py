import tempfile
import unittest
from datetime import date
from pathlib import Path

import openpyxl

from src.core.config_loader import carregar_config
from src.modules.planilha import (
    exportar_planilha_notas_faltas,
    ler_faltas_reais_xlsx,
    ler_notas_reais_xlsx,
)
from src.modules.pre_plano import extrair_pre_plano_texto
from src.modules.status import coletar_status_offline


class TestFase5(unittest.TestCase):
    def setUp(self):
        self.cfg = carregar_config("config", "logs")

    def test_status_offline(self):
        st = coletar_status_offline(self.cfg)
        self.assertEqual(len(st), 4)
        self.assertEqual(st[0]["planejado"], 24)

    def test_planilha_notas_e_faltas_reais(self):
        with tempfile.TemporaryDirectory() as tmp:
            arq = exportar_planilha_notas_faltas(self.cfg, Path(tmp) / "diario.xlsx")
            self.assertTrue(arq.exists())

            # Preenche 1 nota real e 1 falta real na planilha gerada
            wb = openpyxl.load_workbook(str(arq))
            ws_n = wb["Notas_Reais"]
            ws_n.cell(row=2, column=3, value=9)
            ws_f = wb["Faltas_Reais"]
            ws_f.cell(row=2, column=3, value="F")
            wb.save(str(arq))

            notas = ler_notas_reais_xlsx(arq)
            self.assertTrue(any("9" in v.values() for v in notas.values()))

            faltas = ler_faltas_reais_xlsx(arq)
            self.assertEqual(sum(len(s) for s in faltas.values()), 1)

    def test_extrator_pre_plano(self):
        texto = """
        Unidade Temática: Grandezas e Medidas
        Conteúdos:
        - Frações simples
        - Números decimais
        Objetivos:
        1. Reconhecer frações no cotidiano
        Metodologia:
        • Aulas dialogadas
        Avaliação:
        • Avaliação contínua
        Referências:
        BRASIL. BNCC, 2018.
        """
        pre = extrair_pre_plano_texto(texto, disciplina="Matemática", periodo=4)
        self.assertEqual(pre["unidade_tematica"], "Grandezas e Medidas")
        self.assertEqual(pre["conteudos"], ["Frações simples", "Números decimais"])
        self.assertEqual(pre["objetivos"], ["Reconhecer frações no cotidiano"])
        self.assertEqual(pre["metodologia"], ["Aulas dialogadas"])
        self.assertEqual(pre["avaliacao"], ["Avaliação contínua"])
        self.assertEqual(pre["referencias"], ["BRASIL. BNCC, 2018."])


if __name__ == "__main__":
    unittest.main()
