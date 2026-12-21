"""Laço do eval: roda caso a caso, grava cada um no checkpoint e retoma de onde parou.

Um caso concluído (``ok``) nunca é repetido. ``erro_infra`` é repetido na retomada: o provedor pode ter
voltado. Se o juiz falhou, só o juiz roda de novo, sem gastar outra chamada do agente.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from evals.resposta.agente import SaidaAgente
from evals.resposta.casos import CasoResposta
from evals.resposta.checkpoint import Checkpoint, RegistroCaso, agora, hash_pergunta
from evals.resposta.juiz import Juiz

SEGUIDOS_ATE_PARAR = 3  # erro_infra em sequência: o provedor está fora, e insistir só gasta cota


class Executor(Protocol):
    def executar(self, pergunta: str) -> SaidaAgente: ...


@dataclass(frozen=True, slots=True)
class ResultadoRun:
    executados: int
    pulados: int
    erro_infra: int
    parou_por: Literal["infra_em_sequencia"] | None


def executar(
    casos: Sequence[CasoResposta],
    checkpoint: Checkpoint,
    agente: Executor,
    juiz: Juiz | None,
    avisar: Callable[[str], None] = print,
    seguidos_ate_parar: int = SEGUIDOS_ATE_PARAR,
) -> ResultadoRun:
    feitos = checkpoint.ler()[1]
    executados = pulados = infra = seguidos = 0
    for posicao, caso in enumerate(casos, 1):
        etiqueta = f"[{posicao}/{len(casos)}] {caso.id}"
        anterior = feitos.get(caso.id)
        atual = anterior is not None and anterior.pergunta_hash == hash_pergunta(caso.pergunta)
        if anterior is not None and atual and anterior.desfecho == "ok":
            pulados += 1
            if juiz is not None and anterior.juiz_estado != "ok":
                checkpoint.anexar(_julgar(caso, anterior, juiz))
                avisar(f"{etiqueta} só o juiz, de novo")
            else:
                avisar(f"{etiqueta} já feito")
            continue

        saida = agente.executar(caso.pergunta)
        executados += 1
        if saida.erro is not None:
            infra += 1
            seguidos += 1
            checkpoint.anexar(
                RegistroCaso(
                    caso_id=caso.id,
                    pergunta_hash=hash_pergunta(caso.pergunta),
                    desfecho="erro_infra",
                    tentativas=saida.tentativas,
                    erro_infra=saida.erro,
                    registrado_em=agora(),
                )
            )
            avisar(f"{etiqueta} erro_infra ({saida.erro.causa}) após {saida.tentativas} tentativa(s)")
            if seguidos >= seguidos_ate_parar:
                return ResultadoRun(executados, pulados, infra, "infra_em_sequencia")
            continue

        seguidos = 0
        registro = RegistroCaso(
            caso_id=caso.id,
            pergunta_hash=hash_pergunta(caso.pergunta),
            desfecho="ok",
            tentativas=saida.tentativas,
            latencia_s=None if saida.latencia_s is None else round(saida.latencia_s, 2),
            resposta=saida.resposta,
            registrado_em=agora(),
        )
        if juiz is not None:
            registro = _julgar(caso, registro, juiz)
        checkpoint.anexar(registro)
        avisar(f"{etiqueta} ok em {registro.latencia_s} s, juiz: {registro.juiz_estado}")
    return ResultadoRun(executados, pulados, infra, None)


def _julgar(caso: CasoResposta, registro: RegistroCaso, juiz: Juiz) -> RegistroCaso:
    assert registro.resposta is not None
    saida = juiz.avaliar(caso, registro.resposta)
    return registro.model_copy(
        update={
            "juiz_estado": "ok" if saida.resultado else "judge_error",
            "juiz": saida.resultado,
            "juiz_erro": saida.erro,
            "juiz_tokens": saida.tokens,
            "juiz_tokens_fallback": saida.tokens_fallback,
            "judge_model_used": saida.modelo_usado,
            "judge_models_tried": list(saida.modelos_tentados),
            "registrado_em": agora(),
        }
    )
