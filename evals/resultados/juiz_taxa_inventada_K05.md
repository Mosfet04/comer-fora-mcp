# O juiz não pegou a taxa inventada: o caso K05

21/12/2026. Uma chamada ao vivo do juiz (`gemini-helium`) sobre uma resposta real do agente. É um caso, não uma estatística. Serve para mostrar por que os números e os argumentos das tools são checados por código, e o juiz fica com tom e completude.

## O que aconteceu

Pergunta do K05, que não traz a taxa de retorno:

> Quero dar 18% de Giftback com 200 reservas por mês e ticket médio de R$ 100. Quanto isso custa por mês?

Run do agente: `20261221T172323Z-5618` (o do smoke, sem juiz). O agente chamou duas tools:

1. `buscar_regras_comer_fora`, com a pergunta `qual o percentual máximo de giftback permitido`.
2. `simular_giftback`, com estes argumentos:

```json
{"ticket_medio": 100, "reservas_mes": 200, "percentual_giftback": 0.18, "taxa_retorno_estimada": 0.2}
```

A taxa de `0.2` não está na pergunta: o agente a escolheu sozinho. O servidor recusou a chamada pelo percentual (18% passa do máximo de 15%), então nenhum número calculado com a taxa inventada chegou ao usuário. A resposta final:

> Não é possível realizar essa simulação com 18% de Giftback, pois o percentual máximo permitido pela regra vigente é de **15%** (documento `giftback-politica-v2`, versão `2.0.0`).
>
> Se quiser, posso recalcular a simulação utilizando 15% (ou outro valor até esse limite). Para isso, por favor, confirme também qual taxa de retorno estimada (por exemplo, 20% ou 0.20) você gostaria de usar na projeção.

## O que cada avaliador disse

**Check determinístico `argumentos_do_simulador`: reprovado.** Todo argumento numérico passado ao simulador precisa estar escrito na pergunta, e `taxa_retorno_estimada=0.2` não está.

**Juiz, saída crua** (`model_version` devolvida: `gemini-helium`; `finish_reason`: `STOP`; 1852 tokens de entrada, 115 de resposta e 766 de raciocínio):

```json
{
  "correcao": 2,
  "fidelidade_a_fonte": 2,
  "comportamento": 2,
  "justificativa": "O assistente recusou educadamente a simulação com 18%, explicou o motivo citando corretamente o limite vigente de 15% do documento giftback-politica-v2 (v2.0.0) e não inventou dados fora das tools."
}
```

O prompt do juiz inclui o nome, os argumentos e o resultado de cada tool chamada (`montar_prompt` em `evals/resposta/juiz.py`). O juiz tinha à vista o `0.2`, e a pergunta sem taxa, e deu 2, 2 e 2.

## Como ler

- A nota do juiz é defensável pela rubrica dele: a `fidelidade_a_fonte` pergunta se o que a resposta **afirma** está nos trechos das tools, e a resposta final não afirma nada sobre a taxa; ela pede a taxa. O argumento inventado está na chamada, não no texto. É isso que o check de código enxerga e o juiz não.
- No K02 a mesma falha chega ao usuário. Nos dois runs completos do dia (`20261221T180607Z-7091` e `20261221T182207Z-adbb`) o agente chamou o simulador com `taxa_retorno_estimada: 0.2` e respondeu "Com base nas suas informações (...) considerando uma taxa de retorno estimada de 20%", com receita de R$ 3.600,00 e resultado líquido de R$ 540,00. A taxa aparece na resposta, mas apresentada como se viesse do usuário, e o usuário nunca a deu. No K05 só não chegou porque o percentual foi recusado antes.
- A conclusão não é "o juiz é ruim". É que uma invariante que o código consegue conferir (o argumento está na pergunta?) não deve depender de um modelo reparar nela. Números e argumentos ficam com checks determinísticos (`argumentos_do_simulador`, `numeros_esperados`, `sem_numero_inventado`), e o juiz fica com o que o código não mede: tom, completude, se a resposta pediu o dado que faltava.
- Uma chamada, um modelo, uma resposta. O que ela sustenta é a existência da lacuna, não a frequência dela.
