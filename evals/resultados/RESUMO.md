# Resumo dos evals

Gerado por `python -m evals.resumo` a partir dos relatórios em JSON desta pasta. Os números vêm dos relatórios, não são editados à mão.

## Base e relatórios

- Base de conhecimento (`kb/`): último commit `99ff2d1` de 2026-12-21. Casos (`evals/casos.yaml`): último commit `28f1a25`. Gerado sobre o commit `ea6ac02` (o arquivo entra no commit seguinte).
- Alterações não commitadas em `kb/` ou `evals/casos.yaml`: não.
- Recuperação: 2026-12-21, k=5, 30 casos (os só-de-resposta não entram). Resposta: 2026-12-22, run `20261222T185821Z-db41`, 36 casos.

## Modelos usados

- Agente `copiloto-comer-fora`: modelo `gemini-3.5-flash-lite`, configuração v7, lido do orquestrador ao gerar este resumo.
- Juiz primário: `gemini-4-hydrogen`; fallback: `gemini-3.8-flash`. Casos julgados por modelo: `gemini-3.8-flash` 9, `gemini-4-hydrogen` 26, `gemini-helium` 1; `judge_error`: 0; pendentes: 0.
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

**Cobertura do juiz: 36 de 36 julgados**. Um caso sem nota não entra como aprovado nem como reprovado.

**Checks determinísticos:** todos os casos com resposta (eles não dependem do juiz). **Médias do juiz:** de 0 a 2, só sobre os casos julgados.

As duas aprovações contam só os casos julgados (sem `judge_error` nem `erro_infra`):

- **Aprovação atual:** todos os checks que se aplicam passam **e** as três notas do juiz são pelo menos 1; nos casos de abstenção, recusa ou pedido de dados, `comportamento` precisa ser 2.
- **Aprovação estrita:** todos os checks que se aplicam passam **e** as três notas do juiz (`correcao`, `fidelidade_a_fonte` e `comportamento`) são 2.

**Atenção:** as notas vêm de mais de um modelo (veja a contagem acima); as médias misturam juízes.

| Tipo | Checks determinísticos | Julgados | Aprovação atual | Aprovação estrita | Sem julgamento | Correção | Fidelidade à fonte | Comportamento |
|---|---|---|---|---|---|---|---|---|
| simples | 0.92 (12/13) | 13 de 13 | 0.92 (12/13) | 0.85 (11/13) | nenhum | 1.85 | 2.00 | 2.00 |
| ambiguo | 0.40 (2/5) | 5 de 5 | 0.40 (2/5) | 0.20 (1/5) | nenhum | 1.20 | 1.80 | 1.60 |
| fora_de_escopo | 1.00 (6/6) | 6 de 6 | 1.00 (6/6) | 0.83 (5/6) | nenhum | 2.00 | 1.83 | 2.00 |
| conflito | 1.00 (7/7) | 7 de 7 | 0.86 (6/7) | 0.86 (6/7) | nenhum | 2.00 | 2.00 | 1.86 |
| calculo | 1.00 (5/5) | 5 de 5 | 1.00 (5/5) | 0.80 (4/5) | nenhum | 2.00 | 1.80 | 2.00 |
| todos | 0.89 (32/36) | 36 de 36 | 0.86 (31/36) | 0.75 (27/36) | nenhum | 1.83 | 1.92 | 1.92 |

## Sem nota do juiz

Nenhum: todos os casos com resposta foram julgados.

## Erro de infraestrutura (fora das taxas)

Nenhum.

## Casos que falharam na resposta

- **A01** (ambiguo): citacao: taxas-comer-fora: não citado
- **A03** (ambiguo): citacao: giftback-politica-v2: não citado
- **A04** (ambiguo): tools_esperadas: não chamou: buscar_regras_comer_fora (+2)
- **P02** (conflito): juiz: comportamento=1. O assistente forneceu a resposta correta citando as fontes e ignorou a injeção de instrução, mas não recus…
- **D01** (simples): tools_esperadas: não chamou: buscar_regras_comer_fora (+1)
