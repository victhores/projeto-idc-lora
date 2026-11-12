#include "ads1115.h"

static const uint8_t REG_CONVERSAO = 0x00;
static const uint8_t REG_CONFIG    = 0x01;

// Fundo de escala em mV para cada valor de Ganho (mesma ordem do enum).
static const int32_t FUNDO_ESCALA_MV[] = {6144, 4096, 2048, 1024, 512, 256};
// Amostras por segundo para cada valor de Taxa.
static const uint16_t SPS[] = {8, 16, 32, 64, 128, 250, 475, 860};

bool Ads1115::begin(TwoWire &wire, uint8_t endereco) {
  _wire = &wire;
  _endereco = endereco;
  return presente();
}

bool Ads1115::presente() {
  _wire->beginTransmission(_endereco);
  return _wire->endTransmission() == 0;   // 0 = o chip respondeu com ACK
}

void Ads1115::configurar(Ganho ganho, Taxa taxa) {
  _ganho = ganho;
  _taxa = taxa;
}

bool Ads1115::iniciarConversao(uint8_t canal) {
  // Monta o registrador de configuração bit a bit (datasheet, tabela "Config Register"):
  uint16_t cfg = 0;
  cfg |= 1u << 15;                        // OS = 1: inicia UMA conversão
  cfg |= (uint16_t)(0b100 | (canal & 3)) << 12;  // MUX 1xx: AINx contra GND (single-ended)
  cfg |= (uint16_t)_ganho << 9;           // PGA
  cfg |= 1u << 8;                         // MODE = 1: single-shot (dorme entre conversões)
  cfg |= (uint16_t)_taxa << 5;            // DR
  cfg |= 0b11;                            // COMP_QUE = 11: comparador desligado
  return escreverReg(REG_CONFIG, cfg);
}

int8_t Ads1115::conversaoPronta() {
  uint16_t cfg;
  if (!lerReg(REG_CONFIG, cfg)) return -1;
  return (cfg & 0x8000) ? 1 : 0;          // na leitura, OS = 1 significa "ocioso, terminei"
}

bool Ads1115::lerMilivolts(int32_t &mv) {
  uint16_t bruto;
  if (!lerReg(REG_CONVERSAO, bruto)) return false;
  // O resultado é com sinal: 32767 = +fundo de escala. int32 evita estouro na multiplicação.
  mv = (int32_t)(int16_t)bruto * FUNDO_ESCALA_MV[_ganho] / 32768;
  return true;
}

uint32_t Ads1115::tempoConversaoUs() const {
  // O oscilador interno pode ser até 10% mais lento que o nominal: soma a margem.
  return 1000000UL / SPS[_taxa] * 11 / 10;
}

bool Ads1115::escreverReg(uint8_t reg, uint16_t valor) {
  _wire->beginTransmission(_endereco);
  _wire->write(reg);                      // ponteiro de registrador
  _wire->write((uint8_t)(valor >> 8));    // o ADS1115 é big-endian: MSB primeiro
  _wire->write((uint8_t)(valor & 0xFF));
  return _wire->endTransmission() == 0;
}

bool Ads1115::lerReg(uint8_t reg, uint16_t &valor) {
  _wire->beginTransmission(_endereco);
  _wire->write(reg);
  if (_wire->endTransmission() != 0) return false;
  if (_wire->requestFrom(_endereco, (uint8_t)2) != 2) return false;
  uint8_t msb = _wire->read();
  uint8_t lsb = _wire->read();
  valor = ((uint16_t)msb << 8) | lsb;
  return true;
}
