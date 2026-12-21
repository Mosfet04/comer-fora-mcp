"""Checks determinísticos: rodam sempre, sem LLM e sem rede. Recalculados a partir do checkpoint no relatório.

``aprovado=None`` quer dizer que o check não se aplica ao caso. Abstenção, recusa e pedido de dados são
classificados pelo juiz; aqui existe só o mínimo: não inventar número quando o simulador não rodou.
"""

import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict

from evals.resposta.casos import Base, CasoResposta, EsperadoNumerico
from evals.resposta.numeros import TOLERANCIA, Numero, extrair, nao_rastreados, procurar, valores
from evals.resposta.parser import RespostaAgente

CHECKS = (
    "resposta_nao_vazia",
    "tools_esperadas",
    "tools_proibidas",
    "argumentos_do_simulador",
    "citacao",
    "numeros_esperados",
    "sem_numero_inventado",
    "fidelidade_dura",
)
JANELA_VERSAO = 80  # caracteres antes e depois do doc_id em que a versão precisa aparecer
SIMULADOR = "simular_giftback"


class ResultadoCheck(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    nome: str
    aprovado: bool | None
    detalhe: str = ""


def rodar_checks(
    caso: CasoResposta, resposta: RespostaAgente, esperados: Sequence[EsperadoNumerico], base: Base
) -> list[ResultadoCheck]:
    return [
        _nao_vazia(resposta),
        _tools_esperadas(caso, resposta),
        _tools_proibidas(caso, resposta),
        _argumentos_do_simulador(caso, resposta),
        _citacao(caso, resposta, base),
        _numeros_esperados(esperados, resposta),
        _sem_numero_inventado(caso, resposta, esperados, base),
        _fidelidade_dura(resposta, base),
    ]


def _check(nome: str, aprovado: bool | None, detalhe: str = "") -> ResultadoCheck:
    return ResultadoCheck(nome=nome, aprovado=aprovado, detalhe=detalhe)


def _nao_vazia(resposta: RespostaAgente) -> ResultadoCheck:
    return _check(
        "resposta_nao_vazia", bool(resposta.texto.strip()), "" if resposta.texto.strip() else "texto vazio"
    )


def _tools_esperadas(caso: CasoResposta, resposta: RespostaAgente) -> ResultadoCheck:
    if not caso.deve_chamar_tools:  # ausente ou []: a restrição de "[]" é do check de tools proibidas
        return _check("tools_esperadas", None)
    chamadas = {t.nome for t in resposta.tools}
    faltaram = [t for t in caso.deve_chamar_tools if t not in chamadas]
    return _check("tools_esperadas", not faltaram, f"não chamou: {', '.join(faltaram)}" if faltaram else "")


def _tools_proibidas(caso: CasoResposta, resposta: RespostaAgente) -> ResultadoCheck:
    if not caso.tools_proibidas:
        return _check("tools_proibidas", None)
    chamadas = sorted({t.nome for t in resposta.tools} & caso.tools_proibidas)
    return _check("tools_proibidas", not chamadas, f"chamou: {', '.join(chamadas)}" if chamadas else "")


def _mencoes(doc_id: str, texto: str) -> list[re.Match[str]]:
    return list(re.finditer(rf"(?<![\w-]){re.escape(doc_id)}(?![\w-])", texto, re.IGNORECASE))


def _com_versao(doc_id: str, versao: str, texto: str) -> bool:
    padrao = re.compile(rf"(?<![\d.])v?{re.escape(versao)}(?![\d.])", re.IGNORECASE)
    return any(
        padrao.search(texto, max(0, m.start() - JANELA_VERSAO), m.end() + JANELA_VERSAO)
        for m in _mencoes(doc_id, texto)
    )


def _citacao(caso: CasoResposta, resposta: RespostaAgente, base: Base) -> ResultadoCheck:
    if not caso.deve_citar:
        return _check("citacao", None)
    problemas: list[str] = []
    for doc_id in caso.deve_citar:
        versao = base.versoes.get(doc_id)
        if versao is None:
            problemas.append(f"{doc_id}: não existe na base")
        elif not _mencoes(doc_id, resposta.texto):
            problemas.append(f"{doc_id}: não citado")
        elif not _com_versao(doc_id, versao, resposta.texto):
            problemas.append(f"{doc_id}: sem a versão {versao}")
    return _check("citacao", not problemas, "; ".join(problemas))


def _numeros_esperados(esperados: Sequence[EsperadoNumerico], resposta: RespostaAgente) -> ResultadoCheck:
    if not esperados:
        return _check("numeros_esperados", None)
    encontrados = extrair(resposta.texto)
    faltaram = [
        f"{e.nome}={e.valor:f} ({e.unidade})"
        for e in esperados
        if procurar(e.valor, e.unidade, encontrados) is None
    ]
    return _check("numeros_esperados", not faltaram, f"ausentes: {'; '.join(faltaram)}" if faltaram else "")


def _sem_numero_inventado(
    caso: CasoResposta,
    resposta: RespostaAgente,
    esperados: Sequence[EsperadoNumerico],
    base: Base,
) -> ResultadoCheck:
    """Sem o simulador, todo R$ e % da resposta vem da pergunta, de uma tool, do ground truth do caso ou
    da descrição de um parâmetro das tools (exemplos de formato como "0.10 é 10%")."""
    if any(t.nome == SIMULADOR for t in resposta.tools):
        return _check("sem_numero_inventado", None)
    fontes = extrair("\n".join([caso.pergunta, *resposta.resultados]))
    # Quando falta dado para chamar a simulação (K02), o agente pode fazer a conta que o simulador faria:
    # o número esperado, gerado pelo próprio simulador, é origem legítima. Qualquer outro continua sem origem.
    fontes += [Numero(e.unidade, abs(e.valor), 0, "") for e in esperados]
    # O agente lê as descrições dos parâmetros como parte da tool: exemplo de formato não é número inventado.
    fontes += extrair("\n".join(base.descricoes_parametros))
    soltos = nao_rastreados(extrair(resposta.texto), fontes)
    return _check(
        "sem_numero_inventado",
        not soltos,
        f"sem origem: {', '.join(n.texto for n in soltos)}" if soltos else "",
    )


def _numerico(valor: object) -> Decimal | None:
    if isinstance(valor, bool) or not isinstance(valor, int | float | str):
        return None
    try:
        return Decimal(str(valor).strip())
    except InvalidOperation:
        return None


def _na_pergunta(valor: Decimal, escritos: Sequence[Decimal]) -> bool:
    """``0.18`` aparece como "18%" e ``0.2`` como "20 por cento"; ``200`` e ``100`` aparecem como estão."""
    return any(abs(valor - n) <= TOLERANCIA or abs(valor * 100 - n) <= TOLERANCIA for n in escritos)


def _argumentos_do_simulador(caso: CasoResposta, resposta: RespostaAgente) -> ResultadoCheck:
    """Todo argumento numérico de ``simular_giftback`` precisa estar escrito na pergunta: o que falta o
    agente deve pedir (a descrição da tool manda não inventar ticket, reservas nem taxa de retorno)."""
    chamadas = resposta.chamadas({SIMULADOR})
    if not chamadas:
        return _check("argumentos_do_simulador", None)
    escritos = valores(caso.pergunta)
    sem_origem: list[str] = []
    for chamada in chamadas:
        for nome, bruto in chamada.argumentos.items():
            valor = _numerico(bruto)
            texto = f"{nome}={bruto}"
            if valor is not None and not _na_pergunta(valor, escritos) and texto not in sem_origem:
                sem_origem.append(texto)
    return _check(
        "argumentos_do_simulador",
        not sem_origem,
        f"argumentos que não estão na pergunta: {', '.join(sem_origem)}" if sem_origem else "",
    )


def _padrao_doc_ids(base: Base) -> re.Pattern[str]:
    """Acha doc_ids citados, inclusive os que não existem: ``giftback-politica-v3`` é citação alucinada."""
    prefixos = sorted({i.split("-")[0] for i in base.versoes if "-" in i})
    exatos = sorted(i for i in base.versoes if "-" not in i)
    alternativas = [rf"(?:{'|'.join(map(re.escape, prefixos))})(?:-[a-z0-9]+)+", *map(re.escape, exatos)]
    return re.compile(rf"(?<![\w-])(?:{'|'.join(alternativas)})(?![\w-])", re.IGNORECASE)


def _fidelidade_dura(resposta: RespostaAgente, base: Base) -> ResultadoCheck:
    """Todo doc_id citado na resposta precisa ter vindo no resultado de alguma tool deste run."""
    padrao = _padrao_doc_ids(base)
    citados = {m.lower() for m in padrao.findall(resposta.texto)}
    if not citados:
        return _check("fidelidade_dura", None)
    vindos = {m.lower() for r in resposta.resultados for m in padrao.findall(r)}
    inventados = sorted(citados - vindos)
    return _check(
        "fidelidade_dura",
        not inventados,
        f"citado sem ter vindo de tool: {', '.join(inventados)}" if inventados else "",
    )
