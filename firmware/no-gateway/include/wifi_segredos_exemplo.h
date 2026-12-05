#pragma once
// Exemplo para o canal Wi-Fi do modem (ambiente gateway_wifi) e para a OTA do nó (ambientes
// node e node_protoboard: o nó só liga o Wi-Fi para baixar o firmware). NÃO coloque senhas reais aqui.
// Copie este arquivo para include/wifi_segredos.h (que fica fora do git) e preencha.
#define WIFI_SSID  "nome-da-rede"
#define WIFI_SENHA "senha-da-rede"
#define PI_IP      "192.168.0.10"   // IP do Raspberry Pi. Fixe esse IP no roteador (reserva DHCP)
#define PI_PORTA   1700             // a mesma de LORA_CANAIS=udp:0.0.0.0:1700 no serviço do Pi
#define OTA_PORTA  8070             // servidor de firmware do lora-ponte (OTA_HTTP_PORTA no Pi)

// ---- OTA do nó pela internet (opcional; ver docs/ota.md) ----
// Com OTA_URL_BASE, o nó baixa pela internet: entra no WIFI_SSID (uma rede com internet, ex.:
// hotspot do celular) e busca <OTA_URL_BASE>/fw/<sha256>.bin, o endereço público do Pi
// (Tailscale Funnel publicando /fw do lora-ponte). Sem ele, baixa de http://PI_IP:OTA_PORTA.
// #define OTA_URL_BASE    "https://raspberrypi.exemplo.ts.net"
//
// Reserva pela rede local, tentada se a internet falhar: o hotspot do próprio Pi (IDC-OTA),
// onde ele é sempre 10.42.0.1 (use PI_IP "10.42.0.1").
// #define OTA_LOCAL_SSID  "IDC-OTA"
// #define OTA_LOCAL_SENHA "senha-do-hotspot-do-pi"
