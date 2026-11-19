#pragma once
// Exemplo de configuração de rede. NÃO coloque senhas reais aqui.
// Copie este arquivo para include/wifi_segredos.h (que fica fora do git) e preencha.
//
// Quem usa:
//  - o modem do gateway no ambiente gateway_wifi (canal UDP até o Pi);
//  - o nó, na atualização remota (OTA): conecta neste Wi-Fi só para baixar o firmware novo.
//    Sem este arquivo o nó funciona normalmente, mas responde "sem_config" a uma OTA.
#define WIFI_SSID  "nome-da-rede"
#define WIFI_SENHA "senha-da-rede"
#define PI_IP      "192.168.0.10"   // IP do Raspberry Pi. Fixe esse IP no roteador (reserva DHCP)
#define PI_PORTA   1700             // a mesma de LORA_CANAIS=udp:0.0.0.0:1700 no serviço do Pi

// ---- Atualização remota do nó (opcional) ----
// Porta do servidor de firmware no Pi (OTA_PORTA em /etc/lora-ponte.env). Padrão 8070.
// #define OTA_PORTA 8070
// Ou o endereço inteiro, se o servidor não estiver no Pi (sem barra no final):
// #define OTA_URL_BASE "http://192.168.0.10:8070"
