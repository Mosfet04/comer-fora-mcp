import pytest

from evals.resposta.cota import Backoff, FalhaRetentavelError, Limitador, com_retry


class Relogio:
    """Tempo falso: ``dormir`` avança o relógio, então nenhum teste espera de verdade."""

    def __init__(self) -> None:
        self.agora = 100.0
        self.dormidos: list[float] = []

    def __call__(self) -> float:
        return self.agora

    def dormir(self, segundos: float) -> None:
        self.dormidos.append(segundos)
        self.agora += segundos


def test_limitador_espaca_o_inicio_das_requisicoes() -> None:
    relogio = Relogio()
    limitador = Limitador(rpm=5, relogio=relogio, dormir=relogio.dormir)  # 12 s entre inícios

    assert limitador.aguardar() == 0.0
    relogio.agora += 4  # a requisição levou 4 s
    assert limitador.aguardar() == pytest.approx(8.0)
    assert limitador.aguardar() == pytest.approx(12.0)
    relogio.agora += 30  # já passou o intervalo: não espera
    assert limitador.aguardar() == 0.0
    assert relogio.dormidos == pytest.approx([8.0, 12.0])


@pytest.mark.parametrize("rpm", [0, -1])
def test_limitador_recusa_rpm_invalido(rpm: float) -> None:
    with pytest.raises(ValueError, match="positivo"):
        Limitador(rpm)


def test_backoff_dobra_a_cada_falha_e_para_no_teto() -> None:
    backoff = Backoff(base_s=10, teto_s=60, sorteio=lambda: 0.5)  # 0,5 dá fator de jitter 1,0
    assert [backoff.espera(n) for n in (1, 2, 3, 4, 5)] == [10, 20, 40, 60, 60]


def test_jitter_varia_a_espera_em_mais_ou_menos_25_por_cento() -> None:
    assert Backoff(base_s=10, sorteio=lambda: 0.0).espera(1) == pytest.approx(7.5)
    assert Backoff(base_s=10, sorteio=lambda: 1.0).espera(1) == pytest.approx(12.5)


def test_backoff_respeita_a_espera_sugerida_pelo_servidor_ate_o_teto_global() -> None:
    backoff = Backoff(base_s=10, sorteio=lambda: 0.5)
    assert backoff.espera(1, sugerida_s=45) == 45
    assert backoff.espera(1, sugerida_s=5000) == 120


def falhando(vezes: int, causa: str = "sobrecarga") -> object:
    chamadas = {"n": 0}

    def chamar() -> str:
        chamadas["n"] += 1
        if chamadas["n"] <= vezes:
            raise FalhaRetentavelError(causa)
        return "ok"

    chamar.chamadas = chamadas  # type: ignore[attr-defined]
    return chamar


def test_retry_tenta_de_novo_ate_dar_certo_dormindo_entre_as_tentativas() -> None:
    relogio = Relogio()
    chamar = falhando(2)

    resultado = com_retry(chamar, Backoff(10, 60, lambda: 0.5), relogio.dormir)  # type: ignore[arg-type]

    assert (resultado.ok, resultado.valor, resultado.tentativas) == (True, "ok", 3)
    assert relogio.dormidos == [10, 20]


def test_retry_desiste_na_quarta_tentativa_sem_dormir_depois_da_ultima() -> None:
    relogio = Relogio()
    chamar = falhando(99, "timeout")

    resultado = com_retry(chamar, Backoff(10, 60, lambda: 0.5), relogio.dormir)  # type: ignore[arg-type]

    assert not resultado.ok
    assert resultado.valor is None
    assert resultado.tentativas == 4
    assert resultado.ultima_falha is not None
    assert resultado.ultima_falha.causa == "timeout"
    assert relogio.dormidos == [10, 20, 40]  # 4 tentativas, 3 esperas


def test_retry_nao_repete_outras_excecoes() -> None:
    relogio = Relogio()
    chamadas = {"n": 0}

    def chamar() -> str:
        chamadas["n"] += 1
        raise KeyError("bug")

    with pytest.raises(KeyError):
        com_retry(chamar, Backoff(), relogio.dormir)
    assert chamadas["n"] == 1
    assert relogio.dormidos == []
