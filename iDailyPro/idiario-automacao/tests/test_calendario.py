import unittest
from datetime import date

from src.core.calendario import (
    data_limite_segura,
    datas_de_aula,
    eh_erro_data_futura,
    eh_erro_dia_nao_letivo,
    fmt,
    parse_data,
)


class TestCalendario(unittest.TestCase):
    def test_parse_data_br_e_iso(self):
        self.assertEqual(parse_data("29/10/2026"), date(2026, 10, 29))
        self.assertEqual(parse_data("2026-10-29"), date(2026, 10, 29))
        self.assertEqual(fmt(date(2026, 10, 29)), "29/10/2026")
        with self.assertRaises(ValueError):
            parse_data("2026/10/29")

    def test_deteccao_erros_servidor(self):
        self.assertTrue(eh_erro_dia_nao_letivo("Data * deve ser um dia letivo"))
        self.assertFalse(eh_erro_dia_nao_letivo("Campo obrigatório"))
        self.assertTrue(eh_erro_data_futura("Data * deve ser igual ou antes de 16/12/2026"))

    def test_data_limite_segura(self):
        fim = date(2027, 1, 12)
        self.assertEqual(data_limite_segura("2026-12-01", fim, True), date(2026, 12, 1))
        self.assertEqual(data_limite_segura(None, fim, False), fim)
        self.assertLessEqual(data_limite_segura(None, fim, True), fim)

    def test_datas_de_aula_pula_nao_letivos(self):
        horario = {0: [("Matemática", [1, 2])]}
        nao_letivos = {date(2026, 11, 2): "Finados"}
        aulas = datas_de_aula("Matemática", date(2026, 11, 1), date(2026, 11, 10), horario, nao_letivos)
        self.assertEqual(aulas, [date(2026, 11, 9)])


if __name__ == "__main__":
    unittest.main()
