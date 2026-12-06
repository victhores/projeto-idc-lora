# Documentos históricos

Guias e comparações de etapas anteriores do projeto, guardados para mostrar a evolução das decisões.
**Não descrevem o código atual.** Para o estado atual, veja [`../arquitetura.md`](../arquitetura.md),
[`../decisoes-tecnicas.md`](../decisoes-tecnicas.md) e [`../protocolo-lora.md`](../protocolo-lora.md).

| Documento | O que era | Por que saiu |
| --- | --- | --- |
| [`guia-firmware-no.md`](guia-firmware-no.md) | Guia do firmware do nó com RadioHead, JOIN e período por NVS (26/10) | O firmware atual usa a API `Radio` da Heltec e o protocolo v2 ([`../protocolo-lora.md`](../protocolo-lora.md)) |
| [`guia-firmware-gateway.md`](guia-firmware-gateway.md) | Guia do gateway com COBS e `lora-bridge` | Substituído pelo modem LoRa + serviço `lora-ponte` ([`../gateway-raspberry-pi.md`](../gateway-raspberry-pi.md)) |
| [`comparacao-firmware-funcional.md`](comparacao-firmware-funcional.md) | Comparação do firmware validado em 10/11 com o planejado | As pendências que ela lista foram resolvidas (pinagem rev A, ACK, `netId`, watchdog, OTA) |
