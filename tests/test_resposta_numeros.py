from decimal import Decimal

import pytest

from evals.resposta.numeros import Numero, confere, extrair, nao_rastreados, normalizar, procurar


@pytest.mark.parametrize(
    ("token", "esperado"),
    [
        ("1.234,56", "1234.56"),
        ("1.234.567,89", "1234567.89"),
        ("2.400", "2400"),
        ("2.400,00", "2400.00"),
        ("80", "80"),
        ("6,5", "6.5"),
        ("0.25", "0.25"),
        ("12.5", "12.5"),
        ("0,25", "0.25"),
    ],
)
def test_normaliza_o_formato_brasileiro(token: str, esperado: str) -> None:
    assert normalizar(token) == Decimal(esperado)


@pytest.mark.parametrize(
    ("texto", "unidade", "valor"),
    [
        ("custa R$ 1.234,56 por mês", "brl", "1234.56"),
        ("custa R$1.234,56", "brl", "1234.56"),
        ("custa R$ 2.400", "brl", "2400"),
        ("custa R$ 80", "brl", "80"),
        ("um prejuízo de -R$ 480,00", "brl", "480.00"),
        ("resultado de R$ -480,00", "brl", "480.00"),
        ("resultado de R$ −480,00", "brl", "480.00"),
        ("são 2.400,00 reais", "brl", "2400.00"),
        ("máximo de 15%", "percent", "15"),
        ("máximo de 15 %", "percent", "15"),
        ("máximo de 6,5%", "percent", "6.5"),
        ("máximo de 15 por cento", "percent", "15"),
        ("vale por 30 dias", "dias", "30"),
        ("vale por 1 dia", "dias", "1"),
    ],
)
def test_extrai_o_numero_e_a_unidade(texto: str, unidade: str, valor: str) -> None:
    achados = extrair(texto)
    assert [(n.unidade, n.valor) for n in achados] == [(unidade, Decimal(valor))]


@pytest.mark.parametrize(
    "texto",
    [
        "versão 2.0.0 da política",
        "vigente desde 2026-03-01",
        "score 0.6275",
        "pelo menos 10 Mbps",
        "aviso de 24 horas",
        "até 2 metros",
        "R$ sem número",
    ],
)
def test_nao_confunde_versao_data_nem_outras_unidades_com_dinheiro_ou_percentual(texto: str) -> None:
    assert extrair(texto) == []


def test_extrai_varios_numeros_de_uma_resposta_real() -> None:
    texto = (
        "Custo de R$ 2.400,00, receita de R$ 4.800,00 e prejuízo de R$ 480,00, "
        "com margem de 40% e crédito de 30 dias."
    )
    achados = [(n.unidade, str(n.valor)) for n in extrair(texto)]
    assert achados == [
        ("brl", "2400.00"),
        ("brl", "4800.00"),
        ("brl", "480.00"),
        ("percent", "40"),
        ("dias", "30"),
    ]


def numero(texto: str) -> Numero:
    (achado,) = extrair(texto)
    return achado


def test_confere_dentro_da_tolerancia_de_um_centavo_e_ignora_o_sinal() -> None:
    assert confere(Decimal("-480.00"), numero("R$ 480,00"))
    assert confere(Decimal("2400.00"), numero("R$ 2.400,004"))
    assert not confere(Decimal("2400.00"), numero("R$ 2.400,02"))
    assert not confere(Decimal("2400.00"), numero("R$ 240,00"))


def test_sinal_e_tolerancia_valem_juntos_mesmo_com_mais_casas_que_o_esperado() -> None:
    assert confere(Decimal("-480.00"), numero("R$ 480,004"))
    assert not confere(Decimal("-480.00"), numero("R$ 480,021"))


def test_confere_aceita_arredondamento_nas_casas_que_o_texto_mostra() -> None:
    assert confere(Decimal("33.3333"), numero("33,3%"))
    assert confere(Decimal("33.3333"), numero("33%"))
    assert not confere(Decimal("33.3333"), numero("34%"))


def test_procurar_respeita_a_unidade() -> None:
    encontrados = extrair("margem de 25% e custo de R$ 25,00")
    assert procurar(Decimal(25), "percent", encontrados) is not None
    assert procurar(Decimal(25), "brl", encontrados) is not None
    assert procurar(Decimal(25), "dias", encontrados) is None


def test_nao_rastreados_aponta_so_o_que_nao_veio_de_nenhuma_fonte() -> None:
    fontes = extrair("Giftback de 10% e ticket de R$ 80. O totem custa R$ 89,00 por mês.")
    resposta = extrair(
        "Com 10% de Giftback e R$ 89,00 de totem, você gasta R$ 267,00 em 3 meses, ou 33% a mais. 30 dias."
    )

    assert [n.texto for n in nao_rastreados(resposta, fontes)] == ["R$ 267,00", "33%"]
