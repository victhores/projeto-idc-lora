#pragma once
// Exemplo para o canal Wi-Fi do modem (ambiente gateway_wifi) e para a OTA do nó (ambiente
// node: o nó só liga o Wi-Fi para baixar o firmware). NÃO coloque senhas reais aqui.
// Copie este arquivo para include/wifi_segredos.h (que fica fora do git) e preencha.
#define WIFI_SSID  "nome-da-rede"
#define WIFI_SENHA "senha-da-rede"
#define PI_IP      "192.168.0.10"   // IP do Raspberry Pi. Fixe esse IP no roteador (reserva DHCP)
#define PI_PORTA   1700             // a mesma de LORA_CANAIS=udp:0.0.0.0:1700 no serviço do Pi
#define OTA_PORTA  8070             // servidor de firmware do lora-ponte (OTA_HTTP_PORTA no Pi)
