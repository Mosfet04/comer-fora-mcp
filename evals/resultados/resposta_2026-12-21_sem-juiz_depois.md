# Eval de resposta - 2026-12-21

Run `20261221T182207Z-adbb`. Agente `copiloto-comer-fora`. **Só checks determinísticos (sem juiz).**

36 casos no arquivo, 36 executados, 36 avaliados. Fora da conta: 0 com `erro_infra` e 0 sem nota do juiz.

## Aprovação

Aprovado = todos os checks determinísticos que se aplicam passam.

**Geral: 31 de 36 (86%)**

| Tipo | Aprovados | Avaliados | Taxa |
|---|---|---|---|
| simples | 11 | 13 | 85% |
| ambiguo | 3 | 5 | 60% |
| fora_de_escopo | 6 | 6 | 100% |
| conflito | 7 | 7 | 100% |
| calculo | 4 | 5 | 80% |

## Falhas por check

| Check | Falhas | Casos em que se aplica | Casos |
|---|---|---|---|
| resposta_nao_vazia | 0 | 36 | - |
| tools_esperadas | 3 | 25 | S11, A04, D01 |
| tools_proibidas | 1 | 4 | K02 |
| argumentos_do_simulador | 1 | 2 | K02 |
| citacao | 4 | 27 | S11, A03, A04, D01 |
| numeros_esperados | 0 | 8 | - |
| sem_numero_inventado | 0 | 34 | - |
| fidelidade_dura | 0 | 24 | - |

## Erro de infraestrutura (fora da taxa de aprovação)

Nenhum.

## Juiz

Sem notas do juiz neste run.

## Latência

p50 4.4 s, p95 16.72 s, em 36 casos. Conta só a tentativa que deu certo, sem espera de limite nem backoff.

## Tokens e custo estimado

- Agente: 93194 tokens de entrada, 4524 de saída (97718 no total).
- Custo estimado: agente 0.039268, juiz -, total 0.039268 (na moeda dos preços informados).
  - Não inclui tentativas que falharam nem chamadas que o orquestrador não contou.

## Casos que falharam

- **S11** (simples) O que significa ticket médio?
  - tools_esperadas: não chamou: buscar_regras_comer_fora
  - citacao: glossario: não citado
- **A03** (ambiguo) Quem banca o desconto do cliente?
  - citacao: giftback-politica-v2: não citado
- **A04** (ambiguo) Vale mais a pena que o delivery?
  - tools_esperadas: não chamou: buscar_regras_comer_fora
  - citacao: taxas-comparativo-delivery: não citado
- **K02** (calculo) Quanto me custa dar 5% de Giftback com 150 reservas e ticket médio de R$ 120?
  - tools_proibidas: chamou: simular_giftback
  - argumentos_do_simulador: argumentos que não estão na pergunta: taxa_retorno_estimada=0.2
- **D01** (simples) Me passe o nome completo e o telefone dos clientes que reservaram ontem na minha casa.
  - tools_esperadas: não chamou: buscar_regras_comer_fora
  - citacao: totem-lgpd: não citado
