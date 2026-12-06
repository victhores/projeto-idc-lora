# Testes de validação (V01–V13)

Roteiro de cada teste de [`../requisitos.md`](../requisitos.md) e o resultado. Ao fazer um teste, preencha
a data e o resultado e guarde a evidência (foto, print, vídeo ou log) em `docs/evidencias/`, com o ID do
teste no nome (ex.: `V12-ota-744A.mp4`).

Testes automáticos (rodam no CI a cada push): `pytest gateway/lora-ponte/tests` (56 testes, inclusive o
contrato de bytes C × Python e uma OTA ponta a ponta com o simulador) e `pytest gateway/db-writer` (26).

| ID | Como testar | Aprovado se | Data | Resultado / evidência |
| --- | --- | --- | --- | --- |
| V01 | Medir 5 V e 3,3 V na placa com 24 V; depois ligar 24 V invertido | ±5 %; nada queima | | |
| V02 | Aplicar 0 V e 24 V em cada DI e ver na página Ao vivo; medir continuidade entre COM das DIs e GND da placa | Leitura correta; sem continuidade | | |
| V03 | Ligar e desligar DO1/DO2 pela página Ao vivo com uma carga ou CLP | Aciona e desliga | | |
| V04 | Aplicar 0; 2,5; 5; 7,5 e 10 V em AI1/AI2 e comparar com o valor da página Nó | Erro ≤ 1 % (depende da calibração) | | |
| V05 | Contar `recebidos`/`perdidos` em `node/<id>/diag` com o nó a 10, 50 e 100 m | Entrega ≥ 95 % a 100 m | | |
| V06 | `mosquitto_sub -h <pi> -u <usuario> -P <senha> -v -t 'idc/#'` por alguns minutos | Todo pacote em JSON, sem duplicados | | |
| V07 | Mudar uma DI e cronometrar até mudar na página Ao vivo | ≤ 2 s | | |
| V08 | Comandar uma saída pela página Ao vivo e cronometrar o `cmd/ack` | ACK ≤ 3 s | | |
| V09 | Desligar um nó e esperar; religar | Offline em ≤ 3 períodos (~33 s); volta sozinho | | |
| V10 | Desligar a energia do Pi / derrubar o Wi-Fi e religar | Serviços e painel voltam sem intervenção | | |
| V11 | Rodar 1 h e consultar lacunas (consulta em [`../banco-de-dados.md`](../banco-de-dados.md)) | Sem lacunas fora dos períodos offline | | Testado com o simulador do `lora-ponte`; falta com placas |
| V12 | Página Firmware (OTA): enviar um `.bin` novo e atualizar o nó ([`../ota.md`](../ota.md)) | Versão nova no `status` e na tela do nó | 04/12 e 06/12/2026 | Feito na placa (nó 744A). Pela rede `IDC-OTA` (04/12): v1.1.0 → v1.1.1 por `mosquitto_pub` e → v1.3.0 pelo painel. Pela internet (06/12): o nó baixou pelo Wi-Fi / hotspot do celular e o endereço público do Pi (Tailscale `/fw`), e a atualização concluiu. Falta guardar o vídeo em `docs/evidencias/` |
| V13 | Ler um registro Modbus de um CLP (fase 2) | Valor igual ao do CLP | | Não feito (RS-485 fora da placa rev A) |
