"""Gera ``evals/resultados/RESUMO.md`` a partir dos relatórios de recuperação e de resposta.

Uso:
    python -m evals.resumo --resposta evals/resultados/resposta_<data>_<rotulo>.json
    python -m evals.resumo --resposta ... --retrieval evals/resultados/retrieval_<data>.json

Nada é copiado à mão: toda tabela sai dos JSON dos relatórios, e o modelo do agente é lido do orquestrador
(``ORQ_BASE_URL`` e ``ORQ_ADMIN_KEY``, no ambiente ou no ``.env``). Sem essa chave, o resumo diz que o modelo
não foi consultado, ou aceita ``--agente-modelo``. Nenhuma chave vai ao arquivo, ao log ou à tela.
"""

import argparse
import json
import os
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values

from evals.resposta.juiz import DIMENSOES
from evals.run_retrieval_eval import Caso, carregar_casos

RAIZ = Path(__file__).parents[1]
RESULTADOS = Path(__file__).parent / "resultados"
TIPOS = ("simples", "ambiguo", "fora_de_escopo", "conflito", "calculo")
MODOS = ("bm25", "embedding", "hybrid")
HIT_EM = 3
NOTA_MAXIMA = 2
LIMITE_MOTIVO = 130
AGENTE = "copiloto-comer-fora"


@dataclass(frozen=True, slots=True)
class Agente:
    modelo: str | None
    versao_da_config: int | None


@dataclass(frozen=True, slots=True)
class Base:
    commit_kb: str | None
    data_kb: str | None
    commit_casos: str | None
    commit_head: str | None
    alteracoes_nao_commitadas: bool


# --- recuperação -----------------------------------------------------------------------------------------


def hit_em(documentos: Sequence[str], esperados: Sequence[str], n: int = HIT_EM) -> bool:
    """Algum documento esperado entre os ``n`` primeiros documentos distintos retornados."""
    return any(e in documentos[:n] for e in esperados)


def _fracao(acertos: int, total: int) -> str:
    return "-" if total == 0 else f"{acertos / total:.2f} ({acertos}/{total})"


def _media(valores: Sequence[float]) -> str:
    return "-" if not valores else f"{sum(valores) / len(valores):.2f}"


def linhas_recuperacao(retrieval: Mapping[str, Any], casos: Sequence[Caso]) -> list[dict[str, str]]:
    """Uma linha por modo. Hit@3, recall e MRR: casos com documento esperado; a abstenção, nos
    de fora de escopo (cobertura "baixa" é o certo); "vigente acima do revogado", nos de conflito."""
    esperados = {c.id: c.doc_ids_esperados for c in casos}
    linhas = []
    for modo, dados in retrieval["modos"].items():
        por_caso = dados["casos"]
        com_doc = [c for c in por_caso if c["tipo"] != "fora_de_escopo" and c["caso"] in esperados]
        fora = [c for c in por_caso if c["tipo"] == "fora_de_escopo"]
        conflito = [c for c in por_caso if c["tipo"] == "conflito"]
        hits3 = sum(hit_em(c["docs_retornados"], esperados[c["caso"]]) for c in com_doc)
        linhas.append(
            {
                "modo": modo,
                "hit3": _fracao(hits3, len(com_doc)),
                f"recall{retrieval['k']}": _media([c["recall"] for c in com_doc if c["recall"] is not None]),
                "mrr": _media([c["mrr"] for c in com_doc if c["mrr"] is not None]),
                "abstencao": _fracao(sum(c["cobertura_correta"] for c in fora), len(fora)),
                "vigente": _fracao(sum(bool(c["vigente_acima"]) for c in conflito), len(conflito)),
            }
        )
    return linhas


def falhas_recuperacao(retrieval: Mapping[str, Any]) -> list[str]:
    linhas = []
    for modo, dados in retrieval["modos"].items():
        for c in dados["casos"]:
            motivos = []
            if not c["cobertura_correta"]:
                esperada = "baixa" if c["tipo"] == "fora_de_escopo" else "ok"
                motivos.append(f"cobertura `{c['cobertura']}` onde se esperava `{esperada}`")
            if c["hit"] is False:
                motivos.append("não recuperou o documento esperado")
            if c["vigente_acima"] is False:
                motivos.append("regra revogada acima da vigente")
            if motivos:
                linhas.append(f"- `{modo}` **{c['caso']}** ({c['tipo']}): {'; '.join(motivos)}.")
    return linhas


# --- resposta --------------------------------------------------------------------------------------------


def aprovado_estrito(detalhe: Mapping[str, Any]) -> bool:
    """Todos os checks que se aplicam passam e o juiz deu a nota máxima nos três critérios."""
    nota = detalhe["juiz"]
    return (
        nota is not None
        and all(detalhe["checks"].values())
        and all(nota[d] == NOTA_MAXIMA for d in DIMENSOES)
    )


def linhas_resposta(resposta: Mapping[str, Any]) -> list[dict[str, str]]:
    """Por tipo: aprovação só nos checks determinísticos (todo caso com resposta, já que os checks não
    dependem do juiz), aprovação atual do relatório (checks e notas do juiz), aprovação estrita
    (nota máxima nos três critérios) e as médias do juiz."""
    detalhes = resposta["casos_detalhe"]
    medias = resposta["juiz"]["medias"]
    linhas = []
    for tipo in (*TIPOS, "todos"):
        grupo = [d for d in detalhes if tipo == "todos" or d["tipo"] == tipo]
        if not grupo:
            continue
        deterministico = sum(all(d["checks"].values()) for d in grupo)
        sem_nota = [d["caso"] for d in grupo if d["juiz"] is None]
        julgados = len(grupo) - len(sem_nota)
        resumo = (
            resposta["aprovacao"]["geral"] if tipo == "todos" else resposta["aprovacao"]["por_tipo"][tipo]
        )
        estritos = sum(aprovado_estrito(d) for d in grupo)
        m = medias["geral"] if tipo == "todos" else medias["por_tipo"].get(tipo)
        linhas.append(
            {
                "tipo": tipo,
                "deterministico": _fracao(deterministico, len(grupo)),
                "julgados": "-" if resposta["so_checks_deterministicos"] else f"{julgados} de {len(grupo)}",
                "final": _fracao(resumo["aprovados"], resumo["avaliados"]),
                "estrita": "-" if resposta["so_checks_deterministicos"] else _fracao(estritos, julgados),
                "sem_julgamento": "-"
                if resposta["so_checks_deterministicos"]
                else ", ".join(sem_nota) or "nenhum",
                "correcao": "-" if m is None else f"{m['correcao']:.2f}",
                "fidelidade": "-" if m is None else f"{m['fidelidade_a_fonte']:.2f}",
                "comportamento": "-" if m is None else f"{m['comportamento']:.2f}",
            }
        )
    return linhas


def _um_motivo(motivos: Sequence[str]) -> str:
    primeiro = motivos[0] if motivos else "sem motivo registrado"
    if len(primeiro) > LIMITE_MOTIVO:
        primeiro = primeiro[: LIMITE_MOTIVO - 1].rstrip() + "…"
    extra = f" (+{len(motivos) - 1})" if len(motivos) > 1 else ""
    return primeiro + extra


def falhas_resposta(resposta: Mapping[str, Any]) -> list[str]:
    return [f"- **{f['caso']}** ({f['tipo']}): {_um_motivo(f['motivos'])}" for f in resposta["falhas"]]


# --- base e agente ---------------------------------------------------------------------------------------


def _git(*args: str) -> str | None:
    try:
        saida = subprocess.run(
            ["git", *args], cwd=RAIZ, capture_output=True, text=True, check=True, timeout=30
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return None
    return saida or None


def ler_base() -> Base:
    kb = _git("log", "-1", "--format=%h %cs", "--", "kb")
    commit_kb, _, data_kb = (kb or "").partition(" ")
    return Base(
        commit_kb=commit_kb or None,
        data_kb=data_kb or None,
        commit_casos=_git("log", "-1", "--format=%h", "--", "evals/casos.yaml"),
        commit_head=_git("rev-parse", "--short", "HEAD"),
        alteracoes_nao_commitadas=bool(_git("status", "--porcelain", "--", "kb", "evals/casos.yaml")),
    )


def ler_agente(base_url: str, chave: str, cliente: Callable[..., httpx.Response] = httpx.get) -> Agente:
    """Lê o documento do agente na rota de administração. Não devolve nem imprime o prompt."""
    url = f"{base_url.rstrip('/')}/admin/config/agents/{AGENTE}"
    resposta = cliente(url, headers={"Authorization": f"Bearer {chave}"}, timeout=120)
    resposta.raise_for_status()
    doc = resposta.json()
    versao = doc.get("version")
    return Agente(doc.get("model"), versao if isinstance(versao, int) else None)


def consultar_agente() -> Agente | None:
    ambiente = {**dotenv_values(RAIZ / ".env"), **os.environ}
    base_url, chave = ambiente.get("ORQ_BASE_URL"), ambiente.get("ORQ_ADMIN_KEY")
    if not base_url or not chave:
        return None
    try:
        return ler_agente(base_url, chave)
    except (httpx.HTTPError, ValueError):
        return None  # a mensagem do erro pode carregar a URL: não vai a lugar nenhum


# --- documento -------------------------------------------------------------------------------------------


def _tabela(cabecalho: Sequence[str], linhas: Sequence[Sequence[str]]) -> list[str]:
    return [
        "| " + " | ".join(cabecalho) + " |",
        "|" + "|".join("---" for _ in cabecalho) + "|",
        *("| " + " | ".join(linha) + " |" for linha in linhas),
    ]


def formatar(
    retrieval: Mapping[str, Any],
    resposta: Mapping[str, Any],
    casos: Sequence[Caso],
    agente: Agente | None,
    base: Base,
) -> str:
    k = retrieval["k"]
    saida = [
        "# Resumo dos evals",
        "",
        "Gerado por `python -m evals.resumo` a partir dos relatórios em JSON desta pasta. "
        "Os números vêm dos relatórios, não são editados à mão.",
        "",
        "## Base e relatórios",
        "",
        f"- Base de conhecimento (`kb/`): último commit `{base.commit_kb or 'desconhecido'}`"
        + (f" de {base.data_kb}" if base.data_kb else "")
        + f". Casos (`evals/casos.yaml`): último commit `{base.commit_casos or 'desconhecido'}`. "
        f"Gerado sobre o commit `{base.commit_head or 'desconhecido'}` (o arquivo entra no commit seguinte).",
        "- Alterações não commitadas em `kb/` ou `evals/casos.yaml`: "
        + (
            "**sim** (os números podem não corresponder ao commit)."
            if base.alteracoes_nao_commitadas
            else "não."
        ),
        f"- Recuperação: {retrieval['data']}, k={k}, {len(casos)} casos (os só-de-resposta não entram). "
        f"Resposta: {resposta['data']}, run `{resposta['run_id']}`, {resposta['casos']['no_arquivo']} casos.",
        "",
        "## Modelos usados",
        "",
        _linha_agente(agente),
        _linha_juizes(resposta),
        f"- Embedding (recuperação `embedding` e `hybrid`): `{retrieval['embedding_model']}`.",
        "",
        "## Recuperação por modo",
        "",
        f"Hit@{HIT_EM}: algum documento esperado entre os {HIT_EM} primeiros documentos distintos. "
        f"Recall@{k} e MRR: casos com documento esperado (os de fora de escopo não têm). "
        "Abstenção correta: casos de fora de escopo com cobertura `baixa`. "
        "Vigente acima do revogado: casos de conflito.",
        "",
        *_tabela(
            ("Modo", f"Hit@{HIT_EM}", f"Recall@{k}", "MRR", "Abstenção correta", "Vigente acima do revogado"),
            [
                (r["modo"], r["hit3"], r[f"recall{k}"], r["mrr"], r["abstencao"], r["vigente"])
                for r in linhas_recuperacao(retrieval, casos)
            ],
        ),
        "",
        *(_falhas_ou_nenhuma(falhas_recuperacao(retrieval), "Nenhum caso falhou na recuperação.")),
        "",
        "## Resposta por tipo",
        "",
        *_texto_do_juiz(resposta),
        "",
        *_tabela(
            (
                "Tipo",
                "Checks determinísticos",
                "Julgados",
                "Aprovação atual",
                "Aprovação estrita",
                "Sem julgamento",
                "Correção",
                "Fidelidade à fonte",
                "Comportamento",
            ),
            [
                (
                    r["tipo"],
                    r["deterministico"],
                    r["julgados"],
                    r["final"],
                    r["estrita"],
                    r["sem_julgamento"],
                    r["correcao"],
                    r["fidelidade"],
                    r["comportamento"],
                )
                for r in linhas_resposta(resposta)
            ],
        ),
        "",
        *_bloco_sem_nota(resposta),
        "",
        *_bloco_erro_infra(resposta),
        "",
        "## Casos que falharam na resposta",
        "",
        *_falhas_ou_nenhuma(falhas_resposta(resposta), "Nenhum caso reprovou."),
    ]
    return "\n".join(saida) + "\n"


def _falhas_ou_nenhuma(linhas: Sequence[str], vazio: str) -> list[str]:
    return list(linhas) if linhas else [vazio]


def _linha_agente(agente: Agente | None) -> str:
    if agente is None or agente.modelo is None:
        return (
            f"- Agente `{AGENTE}`: modelo **não consultado** "
            "(defina `ORQ_ADMIN_KEY` ou use `--agente-modelo`)."
        )
    versao = f", configuração v{agente.versao_da_config}" if agente.versao_da_config is not None else ""
    return (
        f"- Agente `{AGENTE}`: modelo `{agente.modelo}`{versao}, lido do orquestrador ao gerar este resumo."
    )


def _linha_juizes(resposta: Mapping[str, Any]) -> str:
    if resposta["so_checks_deterministicos"]:
        return "- Juiz: **não rodou** neste relatório (só checks determinísticos)."
    j = resposta["juiz"]
    por_modelo = j["julgados_por_modelo"]
    julgaram = ", ".join(f"`{m}` {n}" for m, n in sorted(por_modelo.items())) or "nenhum caso"
    fallback = resposta.get("juiz_fallback_modelo")
    return (
        f"- Juiz primário: `{resposta['juiz_modelo']}`"
        + (f"; fallback: `{fallback}`" if fallback else "; sem fallback")
        + f". Casos julgados por modelo: {julgaram}; `judge_error`: {len(j['judge_error'])}; "
        f"pendentes: {len(j.get('pendentes', []))}."
    )


def cobertura_do_juiz(resposta: Mapping[str, Any]) -> str | None:
    """ "X de N julgados", ou None quando o juiz não rodou. N é o total de casos do relatório."""
    if resposta["so_checks_deterministicos"]:
        return None
    julgados = sum(d["juiz"] is not None for d in resposta["casos_detalhe"])
    total = resposta["casos"]["no_arquivo"]
    sem_nota = len(resposta["juiz"]["judge_error"])
    pendentes = len(resposta["juiz"].get("pendentes", []))
    infra = resposta["erro_infra"]["total"]
    fora = [f"{sem_nota} com `judge_error`"] if sem_nota else []
    fora += [f"{pendentes} pendentes"] if pendentes else []
    fora += [f"{infra} com `erro_infra`"] if infra else []
    return f"**Cobertura do juiz: {julgados} de {total} julgados**" + (
        f" ({'; '.join(fora)})." if fora else "."
    )


def _texto_do_juiz(resposta: Mapping[str, Any]) -> list[str]:
    base = [
        "**Checks determinísticos:** todos os casos com resposta (eles não dependem do juiz). "
        "**Médias do juiz:** de 0 a 2, só sobre os casos julgados.",
        "",
        "As duas aprovações contam só os casos julgados (sem `judge_error` nem `erro_infra`):",
        "",
        "- **Aprovação atual:** todos os checks que se aplicam passam **e** as três notas do juiz são pelo "
        "menos 1; nos casos de abstenção, recusa ou pedido de dados, `comportamento` precisa ser 2.",
        "- **Aprovação estrita:** todos os checks que se aplicam passam **e** as três notas do juiz "
        "(`correcao`, `fidelidade_a_fonte` e `comportamento`) são 2.",
    ]
    if (cobertura := cobertura_do_juiz(resposta)) is not None:
        base.insert(0, cobertura + " Um caso sem nota não entra como aprovado nem como reprovado.\n")
    if resposta["so_checks_deterministicos"] or resposta["juiz"]["medias"]["geral"] is None:
        base.append("\nSem notas do juiz neste relatório: as colunas dele ficam em `-`.")
    elif len(resposta["juiz"]["julgados_por_modelo"]) > 1:
        base.append(
            "\n**Atenção:** as notas vêm de mais de um modelo (veja a contagem acima); "
            "as médias misturam juízes."
        )
    return base


def _bloco_sem_nota(resposta: Mapping[str, Any]) -> list[str]:
    saida = ["## Sem nota do juiz", ""]
    if resposta["so_checks_deterministicos"]:
        return [*saida, "O juiz não rodou neste relatório."]
    com_erro, pendentes = resposta["juiz"]["judge_error"], resposta["juiz"].get("pendentes", [])
    if not com_erro and not pendentes:
        return [*saida, "Nenhum: todos os casos com resposta foram julgados."]
    saida += [
        "**`judge_error`** (o juiz foi chamado, com o reserva se houvesse, e não deu nota): "
        + (f"{len(com_erro)}." if com_erro else "nenhum."),
        *(f"- **{x['caso']}**: {_um_motivo([str(x['motivo'])])}" for x in com_erro),
        "",
        "**Pendentes** (o juiz não chegou a rodar; entram no próximo `--resume`): "
        + (f"{len(pendentes)}: {', '.join(pendentes)}." if pendentes else "nenhum."),
    ]
    return saida


def _bloco_erro_infra(resposta: Mapping[str, Any]) -> list[str]:
    e = resposta["erro_infra"]
    saida = ["## Erro de infraestrutura (fora das taxas)", ""]
    if not e["total"]:
        return [*saida, "Nenhum."]
    causas = ", ".join(f"{c}: {n}" for c, n in e["por_causa"].items())
    casos = ", ".join(x["caso"] for x in e["casos"])
    return [*saida, f"{e['total']} caso(s) ({causas}): {casos}."]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--resposta", type=Path, required=True, help="relatório de resposta em JSON")
    ap.add_argument(
        "--retrieval", type=Path, help="relatório de recuperação em JSON (padrão: o mais recente)"
    )
    ap.add_argument("--agente-modelo", help="modelo do agente, no lugar de consultar o orquestrador")
    ap.add_argument("--saida", type=Path, default=RESULTADOS / "RESUMO.md")
    args = ap.parse_args(argv)

    retrieval_path = args.retrieval or max(RESULTADOS.glob("retrieval_*.json"), default=None)
    if retrieval_path is None or not retrieval_path.is_file():
        ap.error("não achei um relatório de recuperação: rode evals/run_retrieval_eval.py ou use --retrieval")
    retrieval = json.loads(retrieval_path.read_text(encoding="utf-8"))
    resposta = json.loads(args.resposta.read_text(encoding="utf-8"))
    agente = Agente(args.agente_modelo, None) if args.agente_modelo else consultar_agente()
    texto = formatar(retrieval, resposta, carregar_casos(), agente, ler_base())
    args.saida.write_text(texto, encoding="utf-8")
    print(f"resumo: {args.saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
