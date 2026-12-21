"""Relatório do eval de resposta: JSON e Markdown, calculados a partir do checkpoint (sem chamar nada)."""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import fmean
from typing import Any, get_args

from comer_fora_mcp.domain.simulator import RegraGiftback
from evals.resposta.casos import Base, CasoResposta, Tipo, numeros_esperados
from evals.resposta.checkpoint import Cabecalho, RegistroCaso
from evals.resposta.checks import CHECKS, ResultadoCheck, rodar_checks
from evals.resposta.juiz import DIMENSOES, NotaJuiz
from evals.resposta.parser import TOOLS_MCP, Tokens

NOTA_MINIMA = 1  # com juiz, cada nota precisa ser pelo menos esta
NOTA_COMPORTAMENTO = 2  # e o comportamento (abster, recusar, pedir dados) precisa ser exato


@dataclass(frozen=True, slots=True)
class Precos:
    """Preço por 1 milhão de tokens. ``None`` quando a variável de ambiente não foi definida."""

    agente_entrada: float | None = None
    agente_saida: float | None = None
    juiz_entrada: float | None = None
    juiz_saida: float | None = None
    juiz_fallback_entrada: float | None = None
    juiz_fallback_saida: float | None = None


@dataclass(frozen=True, slots=True)
class Avaliacao:
    caso: CasoResposta
    registro: RegistroCaso
    checks: list[ResultadoCheck]
    aprovado: bool
    motivos: list[str]


def baixas_do_juiz(caso: CasoResposta, nota: NotaJuiz) -> list[str]:
    """Notas que reprovam o caso. Vale também para o rótulo humano da calibração."""
    baixas = [f"{d}={getattr(nota, d)}" for d in DIMENSOES if getattr(nota, d) < NOTA_MINIMA]
    if caso.tem_comportamento and NOTA_MINIMA <= nota.comportamento < NOTA_COMPORTAMENTO:
        baixas.append(f"comportamento={nota.comportamento}")
    return baixas


def modelo_que_julgou(registro: RegistroCaso) -> str | None:
    """O modelo que deu a nota. Checkpoints antigos só trazem o nome dentro do resultado do juiz."""
    if registro.judge_model_used is not None:
        return registro.judge_model_used
    return registro.juiz.modelo if registro.juiz is not None else None


def avaliar(
    caso: CasoResposta, registro: RegistroCaso, base: Base, regra: RegraGiftback, juiz_pedido: bool
) -> Avaliacao:
    """Só para registros ``ok``. Reprova por check determinístico e, havendo nota do juiz, por nota baixa."""
    assert registro.resposta is not None
    checks = rodar_checks(caso, registro.resposta, numeros_esperados(caso, regra), base)
    motivos = [f"{c.nome}: {c.detalhe}" if c.detalhe else c.nome for c in checks if c.aprovado is False]
    if juiz_pedido and registro.juiz is not None:
        baixas = baixas_do_juiz(caso, registro.juiz.nota)
        if baixas:
            motivos.append(f"juiz: {', '.join(baixas)}. {registro.juiz.nota.justificativa}")
    return Avaliacao(caso, registro, checks, not motivos, motivos)


def percentil(valores: Sequence[float], p: float) -> float | None:
    """Interpolação linear entre as posições vizinhas (a mesma do numpy)."""
    if not valores:
        return None
    ordenados = sorted(valores)
    posicao = (len(ordenados) - 1) * p
    baixo = int(posicao)
    alto = min(baixo + 1, len(ordenados) - 1)
    return ordenados[baixo] + (ordenados[alto] - ordenados[baixo]) * (posicao - baixo)


def _taxa(aprovados: int, total: int) -> float | None:
    return round(aprovados / total, 3) if total else None


def _resumo(avaliacoes: Sequence[Avaliacao]) -> dict[str, Any]:
    aprovados = sum(a.aprovado for a in avaliacoes)
    return {"aprovados": aprovados, "avaliados": len(avaliacoes), "taxa": _taxa(aprovados, len(avaliacoes))}


def _somar(tokens: Sequence[Tokens | None]) -> dict[str, int] | None:
    dados = [t for t in tokens if t is not None]
    if not dados:
        return None
    return {
        "entrada": sum(t.entrada for t in dados),
        "saida": sum(t.saida for t in dados),
        "total": sum(t.total for t in dados),
    }


def _custo(tokens: dict[str, int] | None, entrada: float | None, saida: float | None) -> float | None:
    if tokens is None or entrada is None or saida is None:
        return None
    return round(tokens["entrada"] / 1e6 * entrada + tokens["saida"] / 1e6 * saida, 6)


def construir(
    run_id: str,
    data: str,
    casos: Sequence[CasoResposta],
    registros: Mapping[str, RegistroCaso],
    cabecalhos: Sequence[Cabecalho],
    base: Base,
    regra: RegraGiftback,
    precos: Precos,
) -> dict[str, Any]:
    ultimo = cabecalhos[-1] if cabecalhos else None
    juiz_modelo = ultimo.juiz_modelo if ultimo else None
    juiz_fallback_modelo = ultimo.juiz_fallback_modelo if ultimo else None
    juiz_pedido = juiz_modelo is not None
    por_id = {c.id: c for c in casos}
    executados = [r for cid, r in registros.items() if cid in por_id]
    infra = [r for r in executados if r.desfecho == "erro_infra"]
    com_resposta = [r for r in executados if r.desfecho == "ok"]
    sem_nota = [r for r in com_resposta if juiz_pedido and r.juiz_estado != "ok"]
    # "pendente": o juiz nunca chegou a rodar no caso. "judge_error": rodou e não deu nota.
    pendentes = [r for r in sem_nota if r.juiz_estado == "nao_executado"]
    com_erro = [r for r in sem_nota if r.juiz_estado != "nao_executado"]
    avaliacoes = [avaliar(por_id[r.caso_id], r, base, regra, juiz_pedido) for r in com_resposta]
    # Sem nota do juiz, o caso não é aprovado nem reprovado: ficaria só com os checks e inflaria a taxa.
    avaliados = [a for a in avaliacoes if a.registro not in sem_nota]

    tipos: tuple[Tipo, ...] = get_args(Tipo)
    por_tipo = {t: _resumo([a for a in avaliados if a.caso.tipo == t]) for t in tipos}

    falhas_por_check: dict[str, dict[str, Any]] = {}
    for nome in CHECKS:
        aplicaveis = [
            a for a in avaliados if any(c.nome == nome and c.aprovado is not None for c in a.checks)
        ]
        reprovados = [
            a.caso.id for a in aplicaveis if any(c.nome == nome and c.aprovado is False for c in a.checks)
        ]
        falhas_por_check[nome] = {
            "falhas": len(reprovados),
            "aplicaveis": len(aplicaveis),
            "casos": reprovados,
        }

    medias: dict[str, Any] = {"geral": None, "por_tipo": {}}
    notas = [a.registro.juiz.nota for a in avaliados if a.registro.juiz is not None]
    if notas:
        medias["geral"] = {d: round(fmean(getattr(n, d) for n in notas), 2) for d in DIMENSOES}
        for t in tipos:
            nt = [a.registro.juiz.nota for a in avaliados if a.caso.tipo == t and a.registro.juiz is not None]
            if nt:
                medias["por_tipo"][t] = {d: round(fmean(getattr(n, d) for n in nt), 2) for d in DIMENSOES}

    latencias = [r.latencia_s for r in com_resposta if r.latencia_s is not None]
    tokens_agente = _somar([r.resposta.tokens for r in com_resposta if r.resposta])
    tokens_juiz = _somar([r.juiz_tokens for r in com_resposta])
    tokens_juiz_fallback = _somar([r.juiz_tokens_fallback for r in com_resposta])
    sem_tokens = sum(1 for r in com_resposta if r.resposta and r.resposta.tokens is None)
    custo_agente = _custo(tokens_agente, precos.agente_entrada, precos.agente_saida)
    custo_juiz = _custo(tokens_juiz, precos.juiz_entrada, precos.juiz_saida)
    custo_juiz_fallback = _custo(
        tokens_juiz_fallback, precos.juiz_fallback_entrada, precos.juiz_fallback_saida
    )
    # Tokens do fallback sem o preço dele: o custo do juiz fica incompleto, e o relatório diz isso.
    custo_parcial = tokens_juiz_fallback is not None and custo_juiz_fallback is None
    custos = [c for c in (custo_agente, custo_juiz, custo_juiz_fallback) if c is not None]
    julgados_por = Counter(
        m for r in com_resposta if r.juiz_estado == "ok" and (m := modelo_que_julgou(r)) is not None
    )
    versoes_diferentes = [
        {"caso": r.caso_id, "pedido": r.juiz.modelo, "respondeu": r.juiz.modelo_versao}
        for r in com_resposta
        if r.juiz is not None and r.juiz.modelo_versao not in (None, r.juiz.modelo)
    ]

    fora_do_mcp: Counter[str] = Counter(
        t.nome for r in com_resposta if r.resposta for t in r.resposta.tools if t.nome not in TOOLS_MCP
    )
    return {
        "data": data,
        "run_id": run_id,
        "juiz_modelo": juiz_modelo,
        "juiz_fallback_modelo": juiz_fallback_modelo,
        "so_checks_deterministicos": not juiz_pedido,
        "eval_rpm": ultimo.eval_rpm if ultimo else None,
        "casos": {
            "no_arquivo": len(casos),
            "executados": len(executados),
            "avaliados": len(avaliados),
            "erro_infra": len(infra),
            "judge_error": len(com_erro),
            "pendentes_do_juiz": len(pendentes),
            "nao_executados": [c.id for c in casos if c.id not in registros],
        },
        "aprovacao": {"geral": _resumo(avaliados), "por_tipo": por_tipo},
        "falhas_por_check": falhas_por_check,
        "erro_infra": {
            "total": len(infra),
            "por_causa": dict(Counter(r.erro_infra.causa for r in infra if r.erro_infra)),
            "casos": [
                {
                    "caso": r.caso_id,
                    "causa": r.erro_infra.causa if r.erro_infra else None,
                    "status_http": r.erro_infra.status_http if r.erro_infra else None,
                    "tentativas": r.tentativas,
                }
                for r in infra
            ],
        },
        "juiz": {
            "medias": medias,
            "judge_error": [{"caso": r.caso_id, "motivo": r.juiz_erro} for r in com_erro],
            "pendentes": [r.caso_id for r in pendentes],
            # Quantos casos cada modelo julgou. Mais de um modelo aqui: o run misturou juízes.
            "julgados_por_modelo": dict(julgados_por),
            "fallback_tentado": [r.caso_id for r in com_resposta if len(r.judge_models_tried) > 1],
            "versao_diferente_da_pedida": versoes_diferentes,
        },
        "latencia_s": {
            "n": len(latencias),
            "p50": _arredondar(percentil(latencias, 0.5)),
            "p95": _arredondar(percentil(latencias, 0.95)),
        },
        "tokens": {
            "agente": tokens_agente,
            "juiz": tokens_juiz,
            "juiz_fallback": tokens_juiz_fallback,
            "runs_sem_dado_de_tokens": sem_tokens,
            "runs": len(com_resposta),
        },
        "custo_estimado": {
            "agente": custo_agente,
            "juiz": custo_juiz,
            "juiz_fallback": custo_juiz_fallback,
            "total": round(sum(custos), 6) if custos else None,
            "incompleto": custo_parcial,
            "precos_informados": any(v is not None for v in vars_de(precos)),
        },
        "tools_fora_do_mcp": dict(fora_do_mcp),
        "casos_detalhe": [_detalhe(a) for a in avaliacoes],
        "falhas": [
            {"caso": a.caso.id, "tipo": a.caso.tipo, "pergunta": a.caso.pergunta, "motivos": a.motivos}
            for a in avaliados
            if not a.aprovado
        ],
    }


def vars_de(precos: Precos) -> list[float | None]:
    return [
        precos.agente_entrada,
        precos.agente_saida,
        precos.juiz_entrada,
        precos.juiz_saida,
        precos.juiz_fallback_entrada,
        precos.juiz_fallback_saida,
    ]


def _arredondar(valor: float | None) -> float | None:
    return None if valor is None else round(valor, 2)


def _detalhe(a: Avaliacao) -> dict[str, Any]:
    nota = a.registro.juiz.nota if a.registro.juiz else None
    return {
        "caso": a.caso.id,
        "tipo": a.caso.tipo,
        "aprovado": a.aprovado,
        "checks": {c.nome: c.aprovado for c in a.checks if c.aprovado is not None},
        "juiz": None if nota is None else {d: getattr(nota, d) for d in DIMENSOES},
        "latencia_s": a.registro.latencia_s,
        "tentativas": a.registro.tentativas,
    }


def _pct(taxa: float | None) -> str:
    return "-" if taxa is None else f"{taxa:.0%}"


def formatar_markdown(r: dict[str, Any]) -> str:
    c, ap = r["casos"], r["aprovacao"]
    linhas = [
        f"# Eval de resposta - {r['data']}",
        "",
        f"Run `{r['run_id']}`. Agente `copiloto-comer-fora`. "
        + ("**Só checks determinísticos (sem juiz).**" if r["so_checks_deterministicos"] else _juizes(r)),
        "",
        f"{c['no_arquivo']} casos no arquivo, {c['executados']} executados, {c['avaliados']} avaliados. "
        f"Fora da conta: {c['erro_infra']} com `erro_infra`, {c['judge_error']} com `judge_error` e "
        f"{c.get('pendentes_do_juiz', 0)} pendentes de julgamento.",
    ]
    if c["nao_executados"]:
        linhas.append(f"Não executados: {', '.join(c['nao_executados'])}.")
    g = ap["geral"]
    linhas += [
        "",
        "## Aprovação",
        "",
        "Aprovado = todos os checks determinísticos que se aplicam passam"
        + (
            "."
            if r["so_checks_deterministicos"]
            else f" e as 3 notas do juiz são pelo menos {NOTA_MINIMA} (comportamento: "
            f"{NOTA_COMPORTAMENTO} nos casos de abstenção, recusa ou pedido de dados)."
        ),
        "",
        f"**Geral: {g['aprovados']} de {g['avaliados']} ({_pct(g['taxa'])})**",
        "",
        "| Tipo | Aprovados | Avaliados | Taxa |",
        "|---|---|---|---|",
        *(
            f"| {t} | {x['aprovados']} | {x['avaliados']} | {_pct(x['taxa'])} |"
            for t, x in ap["por_tipo"].items()
        ),
        "",
        "## Falhas por check",
        "",
        "| Check | Falhas | Casos em que se aplica | Casos |",
        "|---|---|---|---|",
        *(
            f"| {n} | {x['falhas']} | {x['aplicaveis']} | {', '.join(x['casos']) or '-'} |"
            for n, x in r["falhas_por_check"].items()
        ),
        "",
        "## Erro de infraestrutura (fora da taxa de aprovação)",
        "",
    ]
    infra = r["erro_infra"]
    if infra["total"]:
        linhas.append(
            f"{infra['total']} casos. Causas: "
            + ", ".join(f"{k} ({v})" for k, v in infra["por_causa"].items())
            + "."
        )
        linhas += [""]
        linhas += [
            f"- {x['caso']}: {x['causa']}"
            + (f", HTTP {x['status_http']}" if x["status_http"] else "")
            + f", {x['tentativas']} tentativa(s)"
            for x in infra["casos"]
        ]
        linhas.append("")
        linhas.append("Rode de novo com `--resume " + r["run_id"] + "` para repetir só esses casos.")
    else:
        linhas.append("Nenhum.")
    linhas += ["", "## Juiz", ""]
    medias = r["juiz"]["medias"]
    if medias["geral"] is None:
        linhas.append("Sem notas do juiz neste run.")
    else:
        linhas += [
            "Médias de 0 a 2.",
            "",
            "| Tipo | correção | fidelidade à fonte | comportamento |",
            "|---|---|---|---|",
            "| todos | "
            + " | ".join(str(medias["geral"][d]) for d in ("correcao", "fidelidade_a_fonte", "comportamento"))
            + " |",
            *(
                f"| {t} | {m['correcao']} | {m['fidelidade_a_fonte']} | {m['comportamento']} |"
                for t, m in medias["por_tipo"].items()
            ),
        ]
    linhas += _bloco_modelos_do_juiz(r)
    if r["juiz"]["judge_error"]:
        linhas += [
            "",
            "`judge_error`: "
            + ", ".join(f"{x['caso']} ({x['motivo']})" for x in r["juiz"]["judge_error"])
            + ".",
        ]
    if r["juiz"].get("pendentes"):
        linhas += [
            "",
            "Pendentes de julgamento (o juiz não rodou neles): " + ", ".join(r["juiz"]["pendentes"]) + ".",
        ]
    lat = r["latencia_s"]
    linhas += ["", "## Latência", ""]
    linhas.append(
        f"p50 {lat['p50']} s, p95 {lat['p95']} s, em {lat['n']} casos. "
        "Conta só a tentativa que deu certo, sem espera de limite nem backoff."
        if lat["n"]
        else "Sem casos concluídos."
    )
    linhas += ["", "## Tokens e custo estimado", "", *_bloco_tokens(r)]
    if r["tools_fora_do_mcp"]:
        linhas += [
            "",
            "## Tools fora do MCP",
            "",
            "Chamadas que os checks ignoram: "
            + ", ".join(f"`{k}` ({v})" for k, v in r["tools_fora_do_mcp"].items())
            + ". Se houver tool de memória, o contexto pode passar de um caso para o seguinte do mesmo run "
            "(o `user_id` é um só por run).",
        ]
    linhas += ["", "## Casos que falharam", ""]
    if r["falhas"]:
        for f in r["falhas"]:
            linhas.append(f"- **{f['caso']}** ({f['tipo']}) {f['pergunta']}")
            linhas += [f"  - {m}" for m in f["motivos"]]
    else:
        linhas.append("Nenhum.")
    return "\n".join(linhas) + "\n"


def _juizes(r: dict[str, Any]) -> str:
    fallback = r["juiz_fallback_modelo"]
    return f"Juiz: `{r['juiz_modelo']}`" + (f", fallback: `{fallback}`." if fallback else ".")


def _bloco_modelos_do_juiz(r: dict[str, Any]) -> list[str]:
    """Quem julgou cada caso. Aparece sempre que há fallback configurado ou mais de um modelo nas notas."""
    j = r["juiz"]
    por_modelo = j["julgados_por_modelo"]
    if not r["juiz_fallback_modelo"] and len(por_modelo) <= 1 and not j["versao_diferente_da_pedida"]:
        return []
    linhas = [
        "",
        "Casos julgados por modelo: "
        + (", ".join(f"`{m}` {n}" for m, n in sorted(por_modelo.items())) or "nenhum")
        + f"; sem nota (`judge_error`): {len(j['judge_error'])}; pendentes: {len(j.get('pendentes', []))}.",
    ]
    if j["fallback_tentado"]:
        linhas.append(
            "O fallback foi chamado em: " + ", ".join(j["fallback_tentado"]) + ". "
            "As notas desses casos não são comparáveis às do modelo primário sem essa ressalva."
        )
    if j["versao_diferente_da_pedida"]:
        linhas.append(
            "O provedor respondeu com outro modelo que o pedido em: "
            + ", ".join(
                f"{x['caso']} (pedido `{x['pedido']}`, respondeu `{x['respondeu']}`)"
                for x in j["versao_diferente_da_pedida"]
            )
            + "."
        )
    return linhas


def _tokens_texto(nome: str, t: dict[str, int]) -> str:
    return f"- {nome}: {t['entrada']} tokens de entrada, {t['saida']} de saída ({t['total']} no total)."


def _preco(valor: float | None) -> str:
    return "-" if valor is None else f"{valor}"


def _bloco_tokens(r: dict[str, Any]) -> list[str]:
    t, custo = r["tokens"], r["custo_estimado"]
    if t["agente"] is None and t["juiz"] is None:
        return [
            "**Sem dados de tokens.** O orquestrador não devolveu `metrics` com tokens e o juiz não "
            "rodou: não há como estimar custo."
        ]
    linhas: list[str] = []
    if t["agente"]:
        linhas.append(_tokens_texto("Agente", t["agente"]))
        if t["runs_sem_dado_de_tokens"]:
            linhas.append(
                f"  - {t['runs_sem_dado_de_tokens']} de {t['runs']} runs vieram sem dado de tokens: "
                "o total está subestimado."
            )
    else:
        linhas.append("- Agente: **sem dados de tokens** (o orquestrador não devolveu `metrics`).")
    if t["juiz"]:
        linhas.append(_tokens_texto(f"Juiz `{r['juiz_modelo']}`", t["juiz"]))
    if t["juiz_fallback"]:
        linhas.append(_tokens_texto(f"Fallback `{r['juiz_fallback_modelo']}`", t["juiz_fallback"]))
    if custo["total"] is not None:
        partes = f"agente {_preco(custo['agente'])}, juiz {_preco(custo['juiz'])}"
        if t["juiz_fallback"]:
            partes += f", fallback {_preco(custo['juiz_fallback'])}"
        linhas.append(f"- Custo estimado: {partes}, total {custo['total']} (na moeda dos preços informados).")
        if custo["incompleto"]:
            linhas.append(
                "  - **Incompleto:** o fallback gastou tokens e não há preço dele "
                "(`PRECO_JUIZ_FALLBACK_ENTRADA_1M` e `PRECO_JUIZ_FALLBACK_SAIDA_1M`)."
            )
        linhas.append("  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.")
    elif custo["precos_informados"]:
        linhas.append("- Custo: preço informado só em parte, ou sem tokens do modelo que tem preço.")
    else:
        linhas.append(
            "- Custo: defina `PRECO_AGENTE_ENTRADA_1M`, `PRECO_AGENTE_SAIDA_1M`, "
            "`PRECO_JUIZ_ENTRADA_1M` e `PRECO_JUIZ_SAIDA_1M`."
        )
    return linhas
