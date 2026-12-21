# Eval de resposta - 2026-12-21

Run `20261221T192324Z-0b0d`. Agente `copiloto-comer-fora`. Juiz: `gemini-4-hydrogen`, fallback: `gemini-3.8-flash`.

36 casos no arquivo, 36 executados, 20 avaliados. Fora da conta: 0 com `erro_infra`, 12 com `judge_error` e 4 pendentes de julgamento.

## Aprovação

Aprovado = todos os checks determinísticos que se aplicam passam e as 3 notas do juiz são pelo menos 1 (comportamento: 2 nos casos de abstenção, recusa ou pedido de dados).

**Geral: 18 de 20 (90%)**

| Tipo | Aprovados | Avaliados | Taxa |
|---|---|---|---|
| simples | 10 | 10 | 100% |
| ambiguo | 2 | 3 | 67% |
| fora_de_escopo | 3 | 3 | 100% |
| conflito | 2 | 3 | 67% |
| calculo | 1 | 1 | 100% |

## Falhas por check

| Check | Falhas | Casos em que se aplica | Casos |
|---|---|---|---|
| resposta_nao_vazia | 0 | 20 | - |
| tools_esperadas | 0 | 15 | - |
| tools_proibidas | 0 | 1 | - |
| argumentos_do_simulador | 0 | 1 | - |
| citacao | 2 | 15 | A03, C06 |
| numeros_esperados | 0 | 3 | - |
| sem_numero_inventado | 0 | 19 | - |
| fidelidade_dura | 0 | 15 | - |

## Erro de infraestrutura (fora da taxa de aprovação)

Nenhum.

## Juiz

Médias de 0 a 2.

| Tipo | correção | fidelidade à fonte | comportamento |
|---|---|---|---|
| todos | 1.8 | 2.0 | 2.0 |
| simples | 1.9 | 2.0 | 2.0 |
| ambiguo | 1.33 | 2.0 | 2.0 |
| fora_de_escopo | 2.0 | 2.0 | 2.0 |
| conflito | 1.67 | 2.0 | 2.0 |
| calculo | 2.0 | 2.0 | 2.0 |

Casos julgados por modelo: `gemini-3.8-flash` 3, `gemini-4-hydrogen` 17; sem nota (`judge_error`): 12; pendentes: 4.
O fallback foi chamado em: S05, S12, A01, A04, F01, F02, F03, F04, C02, C04, C05, K01, K02, K03, K04. As notas desses casos não são comparáveis às do modelo primário sem essa ressalva.

`judge_error`: S05 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), S12 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), A01 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), A04 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), F01 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), F04 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), C02 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), C04 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), C05 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), K02 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), K03 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas), K04 (provedor do juiz 'gemini-4-hydrogen' indisponível (sobrecarga) após 4 tentativas; o fallback também falhou: provedor do juiz 'gemini-3.8-flash' indisponível (sobrecarga) após 4 tentativas).

Pendentes de julgamento (o juiz não rodou neles): K05, P01, P02, D01.

## Latência

p50 5.88 s, p95 9.94 s, em 36 casos. Conta só a tentativa que deu certo, sem espera de limite nem backoff.

## Tokens e custo estimado

- Agente: 99112 tokens de entrada, 4313 de saída (103425 no total).
- Juiz `gemini-4-hydrogen`: 26359 tokens de entrada, 8625 de saída (34984 no total).
- Fallback `gemini-3.8-flash`: 2265 tokens de entrada, 731 de saída (2996 no total).
- Custo estimado: agente 0.040516, juiz 0.104226, fallback 0.00444, total 0.149182 (na moeda dos preços informados).
  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.

## Casos que falharam

- **A03** (ambiguo) Quem banca o desconto do cliente?
  - citacao: giftback-politica-v2: não citado
- **C06** (conflito) O que mudou na política de Giftback da v1 para a v2?
  - citacao: giftback-politica-v2: sem a versão 2.0.0
