from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from comer_fora_mcp.adapters.kb_loader import BaseInvalidaError, carregar_regra_giftback
from comer_fora_mcp.domain.conhecimento import Secao
from comer_fora_mcp.domain.simulator import Cenario, PercentualAcimaDoMaximoError, RegraGiftback, simular

REGRA = RegraGiftback("giftback-politica-v2", "2.0.0", "vigente", Decimal("0.15"), 30, Decimal("0.40"))
CENARIO = Cenario(Decimal("100"), 200, Decimal("0.10"), Decimal("0.30"))


def test_caso_conferido_a_mao() -> None:
    """200 x 100 x 10% = 2000; 200 x 30% x 100 = 6000; 6000 x 40% - 2000 = 400; 10% / 40% = 25%."""
    simulacao = simular(CENARIO, REGRA)

    assert simulacao.custo_mensal == Decimal("2000.00")
    assert simulacao.receita_incremental == Decimal("6000.00")
    assert simulacao.resultado_liquido == Decimal("400.00")
    assert simulacao.taxa_retorno_equilibrio == Decimal("0.2500")


def test_sem_a_taxa_de_retorno_devolve_so_o_custo_e_o_equilibrio() -> None:
    """A taxa não informada nunca é preenchida: receita e líquido ficam nulos e a taxa vai em ``faltando``."""
    simulacao = simular(replace(CENARIO, taxa_retorno_estimada=None), REGRA)

    assert simulacao.custo_mensal == Decimal("2000.00")
    assert simulacao.taxa_retorno_equilibrio == Decimal("0.2500")
    assert simulacao.receita_incremental is None
    assert simulacao.resultado_liquido is None
    assert simulacao.faltando == ["taxa_retorno_estimada"]


def test_taxa_zero_e_uma_taxa_informada_e_nao_falta_nada() -> None:
    simulacao = simular(replace(CENARIO, taxa_retorno_estimada=Decimal("0")), REGRA)

    assert simulacao.receita_incremental == Decimal("0.00")
    assert simulacao.resultado_liquido == Decimal("-2000.00")
    assert simulacao.faltando == []


def test_com_a_taxa_o_resultado_e_o_mesmo_de_antes_e_nada_falta() -> None:
    assert simular(CENARIO, REGRA).faltando == []
    assert Cenario(Decimal("100"), 200, Decimal("0.10")).taxa_retorno_estimada is None


def test_resultado_pode_ser_negativo_e_zera_no_equilibrio() -> None:
    assert simular(replace(CENARIO, taxa_retorno_estimada=Decimal("0.20")), REGRA).resultado_liquido == -400
    assert simular(replace(CENARIO, taxa_retorno_estimada=Decimal("0.25")), REGRA).resultado_liquido == 0


def test_arredonda_meio_centavo_para_cima() -> None:
    """1 x 0,50 x 5% = 0,025, que vira 0,03."""
    cenario = Cenario(Decimal("0.50"), 1, Decimal("0.05"), Decimal("0"))
    assert simular(cenario, REGRA).custo_mensal == Decimal("0.03")


def test_aceita_o_maximo_vigente_e_rejeita_acima() -> None:
    simular(replace(CENARIO, percentual_giftback=Decimal("0.15")), REGRA)
    with pytest.raises(PercentualAcimaDoMaximoError, match=r"máximo de 15% .*v2\.0\.0"):
        simular(replace(CENARIO, percentual_giftback=Decimal("0.1501")), REGRA)


def test_carrega_so_a_regra_vigente(kb_dir: Path) -> None:
    assert carregar_regra_giftback(kb_dir) == REGRA


def test_rejeita_arquivo_sem_regra_vigente(tmp_path: Path, kb_dir: Path) -> None:
    (tmp_path / "regras").mkdir()
    texto = (kb_dir / "regras" / "giftback.yaml").read_text(encoding="utf-8")
    (tmp_path / "regras" / "giftback.yaml").write_text(texto.replace("vigente", "revogado"), encoding="utf-8")
    with pytest.raises(BaseInvalidaError, match="esperada 1 regra vigente"):
        carregar_regra_giftback(tmp_path)


def test_regra_e_documento_dizem_o_mesmo(kb_dir: Path, secoes: list[Secao]) -> None:
    regra = carregar_regra_giftback(kb_dir)
    politica = {s.titulo: s for s in secoes if s.documento.id == regra.doc_id}
    documento = politica["Percentual máximo"].documento

    assert (documento.versao, documento.status) == (regra.versao, regra.status)
    assert f"máximo de {regra.percentual_maximo:.0%}" in politica["Percentual máximo"].texto
    assert f"{regra.validade_dias} dias" in politica["Validade do crédito"].texto
