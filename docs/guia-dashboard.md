# Guia do dashboard (Node-RED + FlowFuse Dashboard 2.0)

Para quem vai montar as telas (Bruno). O banco e a gravação já estão prontos; este guia mostra o que
já existe, como rodar e o que falta fazer em cada requisito. Detalhes do banco em
[`banco-de-dados.md`](banco-de-dados.md).

## O que já está pronto

- **Node-RED com tudo instalado.** O serviço `node-red` do compose usa uma imagem própria
  ([`cloud/node-red/Dockerfile`](../cloud/node-red/Dockerfile)) com `@flowfuse/node-red-dashboard` e
  `node-red-contrib-postgresql`. Nada para instalar na paleta.
- **Flows versionados.** O Node-RED usa [`cloud/node-red/flows.json`](../cloud/node-red/flows.json)
  como arquivo de flows. Cada *Deploy* grava direto no repositório; é só fazer commit.
- **Conexão com o banco sem senha no flow.** O nó de configuração *Banco do projeto (variáveis PG\*)*
  lê host, usuário e senha das variáveis de ambiente que o compose passa.
- **Telas de exemplo** na aba *Banco – exemplo (Lucas)*, todas lendo o PostgreSQL:

| Página | O que mostra | Requisito |
| --- | --- | --- |
| Visão geral | aviso de nós aguardando aprovação; estado de cada nó (online, último contato, RSSI) e diagnóstico de 24 h | RF13, RF17 |
| Nó | escolha do nó; valores atuais de cada canal com nome e unidade; gráfico das analógicas na última hora | RF11, RF16 |
| Aprovação de nós | nós novos detectados (primeiro e último contato, RSSI) com *Aprovar* / *Rejeitar*; nós já decididos com *Voltar para aguardando* | RNF10, RNF11 |

Todas as telas, menos a de aprovação, mostram **só nós aprovados**. Não há tela para editar nomes,
unidades ou escalas: isso não fica na mão de quem usa o dashboard (ver
[Aprovação de nós](banco-de-dados.md#aprovação-de-nós)).

O exemplo é ponto de partida: pode mudar layout, textos, cores e reorganizar à vontade.

## Como rodar

```bash
cd gateway
cp .env.example .env                 # só na primeira vez; preencher as senhas
docker compose up -d                 # Mosquitto, Node-RED, PostgreSQL, db-writer
```

| Endereço | O que é |
| --- | --- |
| http://localhost:1880 | editor do Node-RED |
| http://localhost:1880/dashboard | o dashboard |

Sem placas, use o simulador do `lora-ponte` (modem e nós virtuais `1111`, `1222`, `1333`), em dois
terminais:

```bash
cd gateway/lora-ponte
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt   # só na primeira vez

# terminal A: o serviço lora-ponte
GATEWAY_ID=gw1 MQTT_HOST=localhost MQTT_USER=bridge MQTT_PASSWORD=<senha do bridge> \
LORA_CANAIS=udp:127.0.0.1:1700 .venv/bin/python -m lora_ponte

# terminal B: o modem falso
.venv/bin/python -m lora_ponte.simulador --udp 127.0.0.1:1700 --nos 3
```

Os nós aparecem como **aguardando aprovação**: aprove-os na página *Aprovação de nós* para os dados
começarem a ser gravados. O `1111` já vem com nomes de exemplo ("Bancada 1"); os outros com nomes
padrão (DI1, AI1…).

> Se você também tiver o Node-RED instalado no computador (`node-red` pelo npm), feche-o antes:
> os dois usam a porta 1880 e o navegador pode abrir o errado.

## Como o exemplo funciona

Todas as telas que leem o banco seguem o mesmo padrão:

```
[inject a cada N s] → [function: parâmetros] → [postgresql: SELECT ... WHERE no_id = $1] → [function: formatar] → [ui-table / ui-chart]
```

- **Parâmetros:** a function coloca os valores em `msg.params` (`$1`, `$2`…). Nunca monte SQL juntando
  texto com o que o usuário digitou.
- **Resultado:** o nó `postgresql` devolve as linhas em `msg.payload` (lista de objetos, um por linha).
- **Tabela:** `ui-table` com *Action = replace* mostra a lista inteira a cada atualização.
- **Gráfico:** `ui-chart` recebe uma lista de pontos `{x: <ms>, y: <valor>, serie: <nome>}` com
  *Action = replace*; as propriedades x, y e série estão configuradas como *key*.
- **Nó escolhido:** o dropdown grava o nó em `flow.no_selecionado`; as outras consultas leem dali.
- **Horário:** o banco devolve UTC; a function de formatação converte com
  `toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })`.
- **Erros do banco** (permissão, consulta errada) caem no nó *catch* e aparecem como aviso no dashboard.
- **Cuidado com `msg.params`:** se a mensagem de uma consulta com `$1…` seguir para outra consulta
  sem parâmetros, o Postgres recusa ("bind message supplies N parameters"). Para encadear, mande uma
  mensagem nova (`return [aviso, {}]`), como faz a function *resultado da decisão*.

## O que consultar para cada tela

| Precisa de | Consulta |
| --- | --- |
| Lista de nós | `SELECT id, nome FROM no WHERE situacao = 'aprovado' ORDER BY id` |
| Nós aguardando aprovação | `SELECT id, criado_em, visto_em, ultimo_rssi FROM no WHERE situacao = 'pendente'` |
| Aprovar / rejeitar | `UPDATE no SET situacao = $3, decidido_em = now() WHERE gateway_id = $1 AND id = $2` |
| Estado de cada nó | `SELECT * FROM v_estado_no` |
| Canais de um nó (nome, unidade, valor atual) | `SELECT * FROM v_estado_canal WHERE no_id = $1` |
| Histórico de um nó | `SELECT ts, nome, valor, unidade FROM v_leitura WHERE no_id = $1 AND ts > now() - interval '1 hour'` |
| Saídas que podem ser comandadas | `SELECT canal, nome FROM canal WHERE no_id = $1 AND escrita` (`do1` → tópico `cmd/do/1`) |
| Últimos comandos e confirmações | `SELECT ts, cmd_id, resultado, tentativas FROM comando_ack WHERE no_id = $1 ORDER BY ts DESC LIMIT 10` |
| Diagnóstico | `SELECT * FROM v_diagnostico_no` |

Precisa de algo que não está aqui? Peça ao Lucas uma view nova em vez de escrever um SQL grande no
flow: fica testada no banco e documentada.

## Banco ou MQTT?

| Use o banco para | Use o MQTT para |
| --- | --- |
| histórico, gráficos de tendência | valor que acabou de mudar (RNF01: até 2 s) |
| cadastro: nomes, unidades, escalas | enviar comando (`cmd`) e receber a confirmação (`cmd/ack`) |
| diagnóstico de períodos (24 h) | alarme instantâneo de nó offline (`status` retido) |

As telas de exemplo atualizam a cada 5 s pelo banco. Se a meta de 2 s for medida (teste V07), ligue
também um `mqtt in` em `idc/+/node/+/telemetry` para atualizar os valores na hora. Usuário MQTT:
`nodered` (senha no `passwd` do Mosquitto; digite no nó de configuração do broker; ela fica em
`flows_cred.json`, que não vai para o git).

## O que falta (parte do Bruno)

| Requisito | Situação | Próximo passo |
| --- | --- | --- |
| RF11 painel por nó gerado pelo cadastro | exemplo pronto (página Nó) | ajustar visual; ex.: indicadores em vez de tabela |
| RF12 editar nome, descrição e unidade | **retirado do dashboard** (decisão de 19/11: cadastro não fica na mão do usuário) | só por SQL do administrador; nós novos entram por aprovação |
| RF13 estado, RSSI e último contato | exemplo pronto (Visão geral) | destacar offline (cor) e, se preciso, MQTT ao vivo |
| RF14 escrever saídas com confirmação | **a fazer** (o `lora-ponte` já aceita comandos) | `ui-switch` → `mqtt out` em `idc/gw1/node/<id>/cmd/do/1` com `true`/`false`, ou `cmd` com `{"do": [1, null], "id": 17}`; mostrar o `cmd/ack` (`ok` / `falhou`). O db-writer já grava cada confirmação em `comando_ack` |
| RF16 gráfico de tendência | exemplo pronto (página Nó, 1 h) | escolher período (1 h, 24 h) e canais |
| RF17 diagnósticos | exemplo pronto (24 h): perdidos, quedas, reinícios, comandos sem ACK | alarme do enlace com o modem (`gateway/enlace` ao vivo, histórico em `status_enlace`) |
| RNF01 / V07 latência até 2 s | a medir | se o banco não bastar, MQTT ao vivo |

## Regras combinadas

- **O banco é do Lucas; as telas são do Bruno.** O Node-RED só lê o banco e aprova/rejeita nós; quem
  grava telemetria e status é o db-writer.
- **Nada de senha no flow.** Banco por variáveis de ambiente; MQTT pelo `flows_cred.json` (fora do git).
- **Mudança de view ou tabela** que as telas usam é combinada entre os dois antes.
- **Commit do `flows.json`** a cada tela que funcionar, com print em `docs/evidencias/`.
