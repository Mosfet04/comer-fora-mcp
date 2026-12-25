# Runbook do copiloto

Operação do agente `copiloto-comer-fora`: orquestrador e servidor MCP no Azure Container Apps (`rg-orq`), métricas no Grafana Cloud.

| Sintoma | Vá para |
|---|---|
| Cobrança no Azure, ou réplica ligada sem uso | [Voltar a min-replicas 0](#voltar-a-min-replicas-0) |
| Taxa de erro alta com Gemini 503 | [Trocar o modelo](#trocar-o-modelo-se-o-gemini-der-503) |
| Respostas piores depois de mudar o prompt | [Rollback do prompt](#rollback-do-prompt) |
| Painel vazio com o agente respondendo | [Painel sem dados](#painel-sem-dados) |

## Antes de qualquer mudança

Um eval em andamento chama o agente. Mudar o Container App cria uma revisão e pode derrubar o run; mudar modelo ou prompt mistura duas configurações no mesmo resultado. Este comando não deve listar nada:

```bash
pgrep -af 'evals.run_response_eval|evals.repetir_casos'
```

Os comandos de modelo e de prompt usam a API de administração e o `jq` (`sudo apt install jq`). Prepare o terminal na raiz do repositório, com `ORQ_BASE_URL` e `ORQ_ADMIN_KEY` no `.env`. A função passa a chave por um descritor, então ela não aparece no `ps`:

```bash
set -a; . ./.env; set +a
AGENTE="$ORQ_BASE_URL/admin/config/agents/copiloto-comer-fora"
orq() { curl -sS --fail-with-body --max-time 90 -H @<(printf 'Authorization: Bearer %s' "$ORQ_ADMIN_KEY") "$@"; }
versao() { orq "$AGENTE" | jq -r .version; }
```

A primeira chamada pode demorar: com min-replicas 0, o container liga sob demanda.

## Voltar a min-replicas 0

Zero é o padrão dos dois apps: parados, não há cobrança de uso. O preço é a partida a frio na primeira chamada.

1. Veja o valor atual:

   ```bash
   az containerapp list -g rg-orq --query "[].{app:name, min:properties.template.scale.minReplicas, max:properties.template.scale.maxReplicas}" -o table
   ```

2. Volte para zero o app que estiver acima. Cada comando cria uma revisão:

   ```bash
   az containerapp update -n orquestrador -g rg-orq --min-replicas 0
   az containerapp update -n comer-fora-mcp -g rg-orq --min-replicas 0
   ```

3. Depois de uns 5 minutos sem chamadas (`cooldownPeriod` de 300 s), confira se a revisão ativa está em `ScaledToZero`:

   ```bash
   az containerapp revision list -n orquestrador -g rg-orq --query "[?properties.active].{revisao:name, estado:properties.runningState, replicas:properties.replicas}" -o table
   ```

## Trocar o modelo se o Gemini der 503

O 503 é sobrecarga do modelo no provedor e costuma passar sozinho. Troque só se persistir por alguns minutos.

O orquestrador pode responder HTTP 200 com `"status": "ERROR"` no corpo quando o modelo falha. No painel, isso aparece em "Taxa de erro dos runs".

1. Confirme a causa no log:

   ```bash
   az containerapp logs show -n orquestrador -g rg-orq --tail 200 --format text | grep -E '503|UNAVAILABLE|overloaded'
   ```

2. Guarde a versão atual e troque só o campo `model`. O `If-Match` impede sobrescrever a mudança de outra pessoa (412):

   ```bash
   V=$(versao); echo "versão antes da troca: $V"
   orq "$AGENTE" | jq '.model = "gemini-3.8-flash"' \
     | orq -X PUT -H 'Content-Type: application/json' -H "If-Match: \"$V\"" --data-binary @- "$AGENTE" \
     | jq '{version, model}'
   ```

   A troca vale na hora, sem reiniciar. O `gemini-3.8-flash` custa metade do `gemini-4-hydrogen` do dia a dia até 31/12/2026, e o mesmo a partir de 01/01/2027 (tabela em [OPERACAO.md](../docs/OPERACAO.md)).

3. Faça uma pergunta ao copiloto e confira se a taxa de erro cai.

4. Quando o modelo original voltar, restaure a versão anotada no passo 2:

   ```bash
   orq -X POST -H "If-Match: \"$(versao)\"" "$AGENTE/history/$V/restore" | jq '{version, model}'
   ```

Os resultados atuais dos evals valem para o `gemini-4-hydrogen`; o `gemini-3.5-flash-lite` também foi medido, com o mesmo prompt ([comparação](../evals/resultados/troca_modelo_hydrogen.md)). Se a troca for durar, rode o eval de resposta com o modelo novo.

## Rollback do prompt

O prompt fica na configuração do agente, e o orquestrador guarda cada versão.

1. Liste as versões e o que mudou em cada uma:

   ```bash
   orq "$AGENTE/history" | jq -r '.items[] | "v\(.version)  \(.at)  modelo=\(.document.model)  mudou: \(.diff | keys | join(", "))"'
   ```

2. Leia o prompt da versão desejada:

   ```bash
   ALVO=4
   orq "$AGENTE/history" | jq -r --argjson v "$ALVO" 'first(.items[] | select(.version == $v)) | .document.prompt'
   ```

3. Restaure:

   ```bash
   orq -X POST -H "If-Match: \"$(versao)\"" "$AGENTE/history/$ALVO/restore" | jq '{version, model}'
   ```

O restore volta o documento **inteiro**, inclusive modelo e tools, e grava uma versão nova. Confira a coluna `modelo=` antes. Para desfazer, restaure a versão que estava no ar.

Em 25/12/2026, a versão no ar é a 16: `gemini-4-hydrogen` com postura de vendas e respostas curtas. Para voltar às respostas longas, restaure a 14; a 15 é a versão curta sem a lista completa de custos. Para tirar também a postura de vendas, restaure a 13 (igual à 11). Para voltar também ao `gemini-3.5-flash-lite`, restaure a 9; as três têm o mesmo prompt da 3, da 5 e da 7. A 10 e a 12 testaram um primeiro tom consultivo, uma em cada modelo, e foram descartadas; a 6 testou "buscar antes de perguntar" e foi revertida; a 4 tem o prompt anterior à regra que proíbe inventar a taxa de retorno. A configuração no ar está em [`agente-copiloto-comer-fora.json`](agente-copiloto-comer-fora.json).

Depois do rollback, meça os casos afetados (gasta cota do Gemini):

```bash
.venv/bin/python -m evals.run_response_eval --no-judge --only K02 K05 S11 A04
```

## Painel sem dados

As métricas saem a cada 30 s, só com a réplica ligada. Sem chamadas no período, painel vazio é o esperado. Com o agente respondendo, procure falha de exportação:

```bash
az containerapp logs show -n orquestrador -g rg-orq --tail 200 --format text | grep 'Failed to export'
```

- **401:** o secret `otlp-headers` está errado ou o token foi revogado. O valor é `Authorization=Basic%20<base64 de instanceID:token>`. Corrija no portal do Azure (**Secrets**) e reinicie a revisão ativa: `az containerapp revision restart -n orquestrador -g rg-orq --revision <revisão>`.
- **Desligar a telemetria:** `az containerapp update -n orquestrador -g rg-orq --set-env-vars OTEL_ENABLED=false`. O agente não depende dela.

Para recriar os painéis, importe [`grafana-dashboard.json`](grafana-dashboard.json) ("Copiloto Comer Fora") e [`grafana-dashboard-negocio.json`](grafana-dashboard-negocio.json) ("Copiloto Comer Fora: uso do copiloto") em **Dashboards → New → Import**. A fonte de dados é a `grafanacloud-prom`, fixa porque painel público não aceita variáveis; em outro Grafana, troque o uid no arquivo antes de importar. Os preços por token ficam na consulta do gráfico de custo. As consultas somam por réplica em vez de usar `increase()`: com min-replicas 0, cada réplica começa uma série nova, e o `increase()` perde o primeiro valor.
