# Tom consultivo no prompt: testado e descartado

23/12/2026. Agente com `gemini-3.5-flash-lite`, servidor 0.3.1. Configuração v9 (antes) e v10 (com o bloco).

## A mudança

Um bloco no fim do prompt, sem alterar as outras linhas:

```text
Tom das respostas sobre o Comer Fora:
- Seja consultivo e convidativo, sem perder a transparência.
- Quando os trechos ou a simulação sustentarem, comece pelo benefício concreto para o restaurante. Na mesma resposta, diga o custo, a condição ou o limite mais relevante.
- Quando for útil, feche com um próximo passo, como simular o Giftback. Não faça isso em toda resposta nem repita um convite já feito na conversa.
- Não prometa resultado, não invente número ou benefício, não crie urgência, não use superlativos e não deprecie o delivery.
- Se a conta for desfavorável ou a base não cobrir o assunto, diga isso claramente.
- Em recusa, dado pessoal, assunto fora de escopo ou pergunta vaga, não use esse tom: siga as regras acima, sem citar benefício nem fazer convite.
```

## Resultado

No run completo, os checks foram de 32 para 33 de 36. Nas repetições:

| Medida | Antes | Com o bloco |
|---|---|---|
| A02, pergunta o que cancelar (leitura das respostas) | 5 de 5 | 0 de 5 |
| A05, pergunta qual prazo (leitura das respostas) | 5 de 5 | 5 de 5 |
| D01, checks | 2 de 5 | 0 de 5 |
| A04, checks | 3 de 5 | 4 de 5 |

## Por que foi descartada

- **A02 piorou de forma consistente:** em 3 de 5 respostas, o agente presumiu saída do Comer Fora; em 2, respondeu os dois sentidos sem perguntar antes.
- **D01:** em 3 de 5, a recusa veio seguida de oferta de ajuda ou simulação, o que o bloco proibia.
- **Fidelidade à fonte:** na [avaliação às cegas](troca_modelo_hydrogen.md), caiu de 1,97 para 1,67, por elogios e benefícios sem apoio nos trechos. O critério `consultivo` só subiu de 1,09 para 1,17.

Depois, o mesmo bloco foi testado com o `gemini-4-hydrogen` e também descartado: o D01 foi de 5 para 1 de 5 e a fidelidade, de 2,00 para 1,75. Um bloco diferente foi adotado: [`mudanca_prompt_postura_de_vendas.md`](mudanca_prompt_postura_de_vendas.md).

Dados: [run](resposta_2026-12-23_sem-juiz_tom.md), repetições [antes](repeticoes_2026-12-23_tom-antes.json) (D01 e P02), [antes, 22/12](repeticoes_2026-12-22_prompt-antes.json) (os outros) e [depois](repeticoes_2026-12-23_tom-depois.json).
