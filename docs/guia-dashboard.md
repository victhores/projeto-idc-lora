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
- **Cinco páginas em três abas do editor:** *Banco – exemplo (Lucas)* (Visão geral, Nó e Aprovação de
  nós, lendo o PostgreSQL), *Ao vivo (MQTT)* (página Ao vivo, lendo direto do Mosquitto) e
  *Firmware (OTA)* (página Firmware (OTA), pelo MQTT e pela rota `POST /ota/enviar`). Na ordem do menu:

| Página | O que mostra | Requisito |
| --- | --- | --- |
| Ao vivo | saúde do gateway (serviço lora-ponte, enlace com o modem, canais, modem); um cartão por nó com sinótico (entradas, o nó com barras de sinal e analógicas, saídas a relé), botões das saídas no próprio cartão com confirmação, online/offline, RSSI, SNR, perda e situação de aprovação; gráfico de RSSI de 30 min; comandos recentes; avisos de queda, de nó aguardando aprovação e de nó que não chegou ao banco | RF13, RF14, RF17, RNF01 |
| Firmware (OTA) | versão de cada nó; atualizar o firmware de um nó; enviar um `.bin` novo para o Pi; *Firmwares no servidor* (listar e apagar); andamento ao vivo. Ver [`ota.md`](ota.md) | desafio OTA, V12 |
| Visão geral | aviso de nós aguardando aprovação; estado de cada nó (online, último contato, RSSI) e diagnóstico de 24 h | RF13, RF17 |
| Nó | escolha do nó; valores atuais de cada canal com nome e unidade; gráfico das analógicas na última hora (leitura sem valor não é desenhada como 0 V) | RF11, RF16 |
| Aprovação de nós | nós novos detectados (primeiro e último contato, RSSI) com *Aprovar* / *Rejeitar*; nós já decididos com *Voltar para aguardando* | RNF10, RNF11 |

As telas do banco, menos a de aprovação, mostram **só nós aprovados**. A *Ao vivo* mostra todo nó que
o lora-ponte ouvir, com a situação de aprovação no cartão, mas só deixa comandar nós aprovados. Não há tela para editar nomes,
unidades ou escalas: isso não fica na mão de quem usa o dashboard (ver
[Aprovação de nós](banco-de-dados.md#aprovação-de-nós)).

O exemplo é ponto de partida: pode mudar layout, textos, cores e reorganizar à vontade.

## Como rodar

```bash
cd gateway
cp .env.example .env                 # só na primeira vez; preencher as senhas
# só na primeira vez: criar mosquitto/passwd com bridge, nodered e dbwriter (gateway/mosquitto/README.md)
docker compose up -d                 # Mosquitto, Node-RED, PostgreSQL, db-writer
```

| Endereço | O que é |
| --- | --- |
| http://localhost:1880 | editor do Node-RED (no Pi: usuário `admin`) |
| http://localhost:1880/dashboard | o dashboard (no Pi: usuário `equipe`) |
| https://raspberrypi.tail2cfa7b.ts.net/dashboard/ | o dashboard do Pi pela internet (Tailscale Funnel) |

No Pi, o editor e o dashboard têm senha (hash no `settings.js` do volume do Node-RED, fora do git); a
rota `POST /ota/enviar` usa o mesmo login do dashboard. Como ligar e trocar:
[`gateway-raspberry-pi.md`, seção 9](gateway-raspberry-pi.md#9-acesso-pela-internet).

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

**Senha do MQTT (uma vez só):** no editor, abra o nó de configuração *Mosquitto do gateway* (aba
*Ao vivo (MQTT)*, em qualquer nó `mqtt`), preencha usuário `nodered` e a senha criada no `passwd` do
Mosquitto e faça *Deploy*. Ela fica em `cloud/node-red/flows_cred.json`, que não vai para o git. Sem
isso a página *Ao vivo* fica vazia e o nó `mqtt` mostra "desconectado".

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
| Nós e situação (o flow separa pendentes e decididos) | `SELECT id, situacao, criado_em, visto_em, ultimo_rssi, decidido_em FROM no ORDER BY id` |
| Aprovar / rejeitar / voltar para aguardando | `UPDATE no SET situacao = $3, decidido_em = now() WHERE gateway_id = $1 AND id = $2 AND situacao <> $3 RETURNING id` (sem linha devolvida = "já estava") |
| Estado de cada nó | `SELECT * FROM v_estado_no` |
| Canais de um nó (nome, unidade, valor atual) | `SELECT * FROM v_estado_canal WHERE no_id = $1` |
| Histórico de um nó | `SELECT ts, nome, valor, unidade FROM v_leitura WHERE no_id = $1 AND ts > now() - interval '1 hour'` |
| Saídas que podem ser comandadas (referência; a Ao vivo comanda DO1/DO2 pelo MQTT) | `SELECT canal, nome FROM canal WHERE no_id = $1 AND escrita` (`do1` → tópico `cmd/do/1`) |
| Últimos comandos e confirmações (referência; a Ao vivo lê `cmd/ack` do MQTT) | `SELECT ts, cmd_id, resultado, tentativas FROM comando_ack WHERE no_id = $1 ORDER BY ts DESC LIMIT 10` |
| Diagnóstico | `SELECT * FROM v_diagnostico_no` |

Precisa de algo que não está aqui? Peça ao Lucas uma view nova em vez de escrever um SQL grande no
flow: fica testada no banco e documentada.

## Banco ou MQTT?

| Use o banco para | Use o MQTT para |
| --- | --- |
| histórico, gráficos de tendência | valor que acabou de mudar (RNF01: até 2 s) |
| cadastro: nomes, unidades, escalas | enviar comando (`cmd`) e receber a confirmação (`cmd/ack`) |
| diagnóstico de períodos (24 h) | alarme instantâneo de nó offline (`status` retido) |

As telas do banco atualizam em intervalos de 5 s (estado, canais, aprovação), 15 s (gráfico) e 30 s
(diagnóstico e lista de nós). A página *Ao vivo* assina `idc/#` e atualiza na hora; o
Node-RED **não grava nada** no banco por ela (quem grava continua sendo o db-writer). Como funciona:

- A function *estado ao vivo* guarda o último estado de cada nó e do gateway (os tópicos de estado são
  retidos, então tudo aparece logo ao abrir) e redesenha a cada 2 s.
- A situação de aprovação vem da mesma consulta da página *Aprovação de nós*. Se um nó chega pelo MQTT
  e em 20 s não aparece no banco, o cartão mostra "fora do banco" e sai um aviso: o db-writer não está
  gravando (`docker compose logs db-writer`).
- Cada cartão tem um **sinótico**: DI1–DI4 à esquerda (lâmpada verde = ligada), o nó no meio com
  barras de sinal pelo RSSI e as analógicas AI1/AI2 em barra de 0 a 10 V, e DO1/DO2 à direita como
  contato de relé (fechado e azul = ligado).
- Os botões **Ligar/Desligar** ficam no cartão do nó. O clique publica `{"do": [1, null], "id": N}` em
  `idc/<gw>/node/<id>/cmd`, mas o sinótico e o botão só mudam quando o STATUS do nó mostrar a saída
  mudada; até lá o botão mostra "aguardando nó…" e a lâmpada pisca. Se o `cmd/ack` vier com falha, ou
  passar 60 s sem confirmação, sai um aviso. Os botões ficam bloqueados em nó não aprovado ou offline.
  O resultado de cada comando aparece em *Comandos das saídas*.

## O que falta (parte do Bruno)

| Requisito | Situação | Próximo passo |
| --- | --- | --- |
| RF11 painel por nó gerado pelo cadastro | exemplo pronto (página Nó) | ajustar visual; ex.: indicadores em vez de tabela |
| RF12 editar nome, descrição e unidade | **retirado do dashboard** (decisão 15 de [`decisoes-tecnicas.md`](decisoes-tecnicas.md): cadastro não fica na mão do usuário) | só por SQL do administrador; nós novos entram por aprovação |
| RF13 estado, RSSI e último contato | pronto: Visão geral (banco) e Ao vivo (MQTT, offline em vermelho) | ajustar visual |
| RF14 escrever saídas com confirmação | pronto (página Ao vivo): botões no cartão do nó, só mudam com o STATUS do nó + `cmd/ack` | conferir na bancada com o nó real |
| RF16 gráfico de tendência | exemplo pronto (página Nó, 1 h) | escolher período (1 h, 24 h) e canais |
| RF17 diagnósticos | pronto: 24 h pelo banco; enlace com o modem e perda por nó ao vivo; AI sem leitura aparece como "—" | falta o motivo do reset do nó (o firmware ainda não manda) |
| Desafio OTA / V12 | pronto: página Firmware (OTA), demonstrada na placa | registrar a evidência em `docs/evidencias/` |
| Acesso remoto | pronto: Tailscale Funnel com senha no editor e no dashboard | — |
| RNF01 / V07 latência até 2 s | página Ao vivo atualiza na chegada da mensagem | medir na bancada |

## Regras combinadas

- **O banco é do Lucas; as telas são do Bruno.** O Node-RED só lê o banco e aprova/rejeita nós; quem
  grava telemetria e status é o db-writer.
- **Nada de senha no flow.** Banco por variáveis de ambiente; MQTT pelo `flows_cred.json` (fora do git).
- **Mudança de view ou tabela** que as telas usam é combinada entre os dois antes.
- **Commit do `flows.json`** a cada tela que funcionar, com print em `docs/evidencias/`.
