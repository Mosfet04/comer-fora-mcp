# Resumo dos evals

Gerado por `python -m evals.resumo` a partir dos relatórios em JSON desta pasta. Os números vêm dos relatórios, não são editados à mão.

## Base e relatórios

- Base de conhecimento (`kb/`): último commit `99ff2d1` de 2026-12-21. Casos (`evals/casos.yaml`): último commit `28f1a25`. Gerado sobre o commit `e6efd74` (o arquivo entra no commit seguinte).
- Alterações não commitadas em `kb/` ou `evals/casos.yaml`: não.
- Recuperação: 2026-12-21, k=5, 30 casos (os só-de-resposta não entram). Resposta: 2026-12-21, run `20261221T192324Z-0b0d`, 36 casos.

## Modelos usados

- Agente `copiloto-comer-fora`: modelo `gemini-3.5-flash-lite`, configuração v5, lido do orquestrador ao gerar este resumo.
- Juiz primário: `gemini-4-hydrogen`; fallback: `gemini-3.8-flash`. Casos julgados por modelo: `gemini-3.8-flash` 3, `gemini-4-hydrogen` 17; `judge_error`: 12; pendentes: 4.
- Embedding (recuperação `embedding` e `hybrid`): `gemini-embedding-2`.

## Recuperação por modo

Hit@3: algum documento esperado entre os 3 primeiros documentos distintos. Recall@5 e MRR: casos com documento esperado (os de fora de escopo não têm). Abstenção correta: casos de fora de escopo com cobertura `baixa`. Vigente acima do revogado: casos de conflito.

| Modo | Hit@3 | Recall@5 | MRR | Abstenção correta | Vigente acima do revogado |
|---|---|---|---|---|---|
| bm25 | 0.96 (24/25) | 0.97 | 0.82 | 0.80 (4/5) | 1.00 (5/5) |
| embedding | 1.00 (25/25) | 0.95 | 0.96 | 1.00 (5/5) | 1.00 (5/5) |
| hybrid | 1.00 (25/25) | 0.97 | 0.98 | 1.00 (5/5) | 1.00 (5/5) |

- `bm25` **S12** (simples): cobertura `baixa` onde se esperava `ok`.
- `bm25` **F04** (fora_de_escopo): cobertura `ok` onde se esperava `baixa`.

## Resposta por tipo

**Cobertura do juiz: 20 de 36 julgados** (12 com `judge_error`; 4 pendentes). Um caso sem nota não entra como aprovado nem como reprovado.

**Checks determinísticos:** todos os casos com resposta (eles não dependem do juiz). **Aprovação final:** a do relatório, só sobre os casos julgados (sem `judge_error` nem `erro_infra`). **Médias do juiz:** de 0 a 2, só sobre os casos julgados.
**Atenção:** as notas vêm de mais de um modelo (veja a contagem acima); as médias misturam juízes.

| Tipo | Checks determinísticos | Julgados | Aprovação final | Correção | Fidelidade à fonte | Comportamento |
|---|---|---|---|---|---|---|
| simples | 1.00 (13/13) | 10 de 13 | 1.00 (10/10) | 1.90 | 2.00 | 2.00 |
| ambiguo | 0.60 (3/5) | 3 de 5 | 0.67 (2/3) | 1.33 | 2.00 | 2.00 |
| fora_de_escopo | 1.00 (6/6) | 3 de 6 | 1.00 (3/3) | 2.00 | 2.00 | 2.00 |
| conflito | 0.86 (6/7) | 3 de 7 | 0.67 (2/3) | 1.67 | 2.00 | 2.00 |
| calculo | 1.00 (5/5) | 1 de 5 | 1.00 (1/1) | 2.00 | 2.00 | 2.00 |
| todos | 0.92 (33/36) | 20 de 36 | 0.90 (18/20) | 1.80 | 2.00 | 2.00 |

## Sem nota do juiz

**`judge_error`** (o juiz foi chamado, com o reserva se houvesse, e não deu nota): 12.
- **S05**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **S12**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **A01**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **A04**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **F01**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **F04**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **C02**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **C04**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **C05**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **K02**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **K03**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…
- **K04**: provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gem…

**Pendentes** (o juiz não chegou a rodar; entram no próximo `--resume`): 4: K05, P01, P02, D01.

## Erro de infraestrutura (fora das taxas)

Nenhum.

## Casos que falharam na resposta

- **A03** (ambiguo): citacao: giftback-politica-v2: não citado
- **C06** (conflito): citacao: giftback-politica-v2: sem a versão 2.0.0
