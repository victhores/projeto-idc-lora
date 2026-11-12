#pragma once
// Driver mínimo e NÃO bloqueante do ADS1115 (ADC 16 bits, 4 canais, I2C).
//
// Uso em três passos, sem esperar parado:
//   ads.iniciarConversao(canal);           // escreve o registrador de configuração
//   ... volta para o loop() por ~tempoConversaoUs() ...
//   if (ads.conversaoPronta() == 1) ads.lerMilivolts(mv);
//
// Só dois registradores do chip importam aqui:
//   0x00 Conversion: resultado de 16 bits com sinal (complemento de dois)
//   0x01 Config:     canal (MUX), ganho (PGA), taxa (DR), modo, e o bit OS
//                    (escrever 1 = "converta agora"; ler 1 = "terminei").

#include <Arduino.h>
#include <Wire.h>

class Ads1115 {
public:
  // Fundo de escala do PGA. ATENÇÃO: nenhuma entrada pode passar de VDD + 0,3 V,
  // seja qual for o ganho. Com o ADS em 3,3 V, FS_4096 cobre 0..3,3 V com 0,125 mV/bit.
  enum Ganho : uint8_t { FS_6144 = 0, FS_4096, FS_2048, FS_1024, FS_0512, FS_0256 };
  enum Taxa  : uint8_t { SPS_8 = 0, SPS_16, SPS_32, SPS_64, SPS_128, SPS_250, SPS_475, SPS_860 };

  bool begin(TwoWire &wire, uint8_t endereco = 0x48);  // true se o chip respondeu
  bool presente();                                     // "ping" I2C no endereço
  void configurar(Ganho ganho, Taxa taxa);

  bool     iniciarConversao(uint8_t canal);  // canal 0..3 contra GND; false = erro de I2C
  int8_t   conversaoPronta();                // 1 = pronta, 0 = ainda não, -1 = erro de I2C
  bool     lerMilivolts(int32_t &mv);        // pode dar levemente negativo perto de 0 V
  uint32_t tempoConversaoUs() const;         // tempo mínimo antes de valer a pena perguntar

private:
  bool escreverReg(uint8_t reg, uint16_t valor);
  bool lerReg(uint8_t reg, uint16_t &valor);

  TwoWire *_wire = nullptr;
  uint8_t  _endereco = 0x48;
  Ganho    _ganho = FS_4096;
  Taxa     _taxa = SPS_128;
};
