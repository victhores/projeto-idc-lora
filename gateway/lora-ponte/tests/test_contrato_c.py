"""Compila protocolo.h e quadro.h do firmware com g++ e confere que o C++ e o Python
geram exatamente os mesmos bytes. Pula se não houver g++ (ex.: no Windows)."""

import os
import shutil
import subprocess

import pytest

from lora_ponte import protocolo as p
from lora_ponte import quadro

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
LIB = os.path.join(RAIZ, "firmware", "no-gateway", "lib")

PROGRAMA = r"""
#include <stdio.h>
#include "protocolo/protocolo.h"
#include "enlace/quadro.h"

static void hex(const void *d, size_t n) {
  char s[600]; quadroParaHex((const uint8_t *)d, n, s); printf("%s\n", s);
}

int main() {
  PacoteStatus st = {};
  st.cab.netId = NET_ID; st.cab.versao = PROTO_VERSAO; st.cab.tipo = MSG_STATUS;
  st.cab.nodeId = 0x1A2B; st.cab.seq = 513; st.motivo = MOT_MUDANCA_DI;
  st.di = 5; st.dout = 2; st.ai_mv[0] = 4950; st.ai_mv[1] = AI_ERRO;
  selarPacote(st); hex(&st, sizeof st);

  PacoteComando c = {};
  c.cab.netId = NET_ID; c.cab.versao = PROTO_VERSAO; c.cab.tipo = MSG_COMANDO;
  c.cab.nodeId = 0x1234; c.cab.seq = 9; c.mascara = 3; c.valor = 1;
  selarPacote(c); hex(&c, sizeof c);

  PacoteAck a = {};
  a.cab.netId = NET_ID; a.cab.versao = PROTO_VERSAO; a.cab.tipo = MSG_ACK;
  a.cab.nodeId = 0x1234; a.cab.seq = 77;
  selarPacote(a); hex(&a, sizeof a);

  PacoteOta o = {};
  o.cab.netId = NET_ID; o.cab.versao = PROTO_VERSAO; o.cab.tipo = MSG_OTA;
  o.cab.nodeId = 0x1A2B; o.cab.seq = 300; o.acao = OTA_ATUALIZAR;
  o.versao[0] = 1; o.versao[1] = 2; o.versao[2] = 30; o.flags = OTA_FLAG_FORCAR;
  selarPacote(o); hex(&o, sizeof o);

  PacoteInfo in = {};
  in.cab.netId = NET_ID; in.cab.versao = PROTO_VERSAO; in.cab.tipo = MSG_INFO;
  in.cab.nodeId = 0x1A2B; in.cab.seq = 4; in.evento = OTA_FALHOU;
  in.fw[0] = 1; in.fw[1] = 0; in.fw[2] = 0; in.erro = -105;
  selarPacote(in); hex(&in, sizeof in);

  char linha[700];
  quadroMontar(linha, sizeof linha, "RX,12,-61,9,42AB");
  printf("%s", linha);

  char entrada[] = "$TX,7,42AB*0000";
  char *campos[QUADRO_MAX_CAMPOS];
  printf("%u\n", quadroAbrir(entrada, campos));     // CRC errado -> 0
  return 0;
}
"""


@pytest.mark.skipif(shutil.which("g++") is None, reason="sem g++")
def test_c_e_python_iguais(tmp_path):
    fonte = tmp_path / "contrato.cpp"
    fonte.write_text(PROGRAMA)
    exe = tmp_path / "contrato"
    subprocess.run(["g++", "-std=c++11", "-Wall", "-Werror", "-I", LIB, str(fonte), "-o", str(exe)],
                   check=True)
    saida = subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout
    linhas = saida.splitlines()

    st = p.montar_status(p.Status(0x1A2B, 513, p.MOT_MUDANCA_DI, 5, 2, [4950, None]))
    assert linhas[0] == st.hex().upper()
    assert linhas[1] == p.montar_comando(0x1234, 9, 3, 1).hex().upper()
    assert linhas[2] == p.montar_ack(0x1234, 77).hex().upper()
    assert linhas[3] == p.montar_ota(0x1A2B, 300, p.OTA_ATUALIZAR, "1.2.30",
                                     p.OTA_FLAG_FORCAR).hex().upper()
    assert linhas[4] == p.montar_info(p.Info(0x1A2B, 4, p.OTA_FALHOU, "1.0.0", -105)).hex().upper()
    assert linhas[5] + "\n" == quadro.montar("RX", 12, -61, 9, "42AB").decode()
    assert linhas[6] == "0"


PROGRAMA_ASSINATURA = r"""
#include <stdio.h>
#include "protocolo/assinatura.h"
#include "enlace/quadro.h"

static void hex(const void *d, size_t n) {
  char s[600]; quadroParaHex((const uint8_t *)d, n, s); printf("%s\n", s);
}

int main() {
  const uint8_t demo[TAM_CHAVE] = CHAVE_LORA_DEMO;
  uint8_t outra[TAM_CHAVE];
  for (int i = 0; i < TAM_CHAVE; i++) outra[i] = (uint8_t)(0x10 + i);
  uint8_t q[64];

  PacoteStatus st = {};
  st.cab.netId = NET_ID; st.cab.versao = PROTO_VERSAO; st.cab.tipo = MSG_STATUS;
  st.cab.nodeId = 0x1A2B; st.cab.seq = 513; st.motivo = MOT_MUDANCA_DI;
  st.di = 5; st.dout = 2; st.ai_mv[0] = 4950; st.ai_mv[1] = AI_ERRO;
  selarPacote(st);
  size_t n = quadroFechar(st, demo, q); hex(q, n);

  PacoteComando c = {};
  c.cab.netId = NET_ID; c.cab.versao = PROTO_VERSAO; c.cab.tipo = MSG_COMANDO;
  c.cab.nodeId = 0x1234; c.cab.seq = 9; c.mascara = 3; c.valor = 1;
  n = quadroFechar(c, outra, q); hex(q, n);

  // Abre o quadro do Python (vem pela entrada padrão em hex), devolve a struct de sempre
  char linha[200]; uint8_t b[64]; size_t nb = 0;
  if (!fgets(linha, sizeof linha, stdin)) return 1;
  for (char *p = linha; p[0] && p[1] && p[0] != '\n'; p += 2) { unsigned v; sscanf(p, "%2x", &v); b[nb++] = v; }
  PacoteAck a = {};
  printf("%d\n", quadroAbrirAssinado(b, nb, demo, a) ? 1 : 0);
  hex(&a, sizeof a);
  printf("%d\n", quadroAbrirAssinado(b, nb, outra, a) ? 1 : 0);   // chave errada -> 0
  b[4] ^= 1;                                                       // muda um bit do nodeId
  printf("%d\n", quadroAbrirAssinado(b, nb, demo, a) ? 1 : 0);     // -> 0 (CRC)

  // SHA-256 com mais de um bloco de 64 bytes
  uint8_t longo[150], tag[TAM_ASSINATURA];
  for (int i = 0; i < 150; i++) longo[i] = (uint8_t)i;
  assinaturaCalcular(demo, longo, sizeof longo, tag); hex(tag, sizeof tag);
  return 0;
}
"""


@pytest.mark.skipif(shutil.which("g++") is None, reason="sem g++")
def test_assinatura_c_e_python_iguais(tmp_path):
    from lora_ponte.assinatura import CHAVE_DEMO, Assinatura, calcular

    fonte = tmp_path / "assinatura.cpp"
    fonte.write_text(PROGRAMA_ASSINATURA)
    exe = tmp_path / "assinatura"
    subprocess.run(["g++", "-std=c++11", "-Wall", "-Werror", "-I", LIB, str(fonte), "-o", str(exe)],
                   check=True)
    outra = bytes(range(0x10, 0x20))
    ack = p.montar_ack(0x1A2B, 77)
    entrada = Assinatura().fechar(ack).hex().upper() + "\n"
    saida = subprocess.run([str(exe)], input=entrada, check=True, capture_output=True,
                           text=True).stdout
    linhas = saida.splitlines()

    st = p.montar_status(p.Status(0x1A2B, 513, p.MOT_MUDANCA_DI, 5, 2, [4950, None]))
    assert linhas[0] == Assinatura().fechar(st).hex().upper()
    assert linhas[1] == Assinatura(outra).fechar(p.montar_comando(0x1234, 9, 3, 1)).hex().upper()
    assert linhas[2] == "1"                       # C abre o que o Python assinou
    assert linhas[3] == ack.hex().upper()         # e devolve o pacote de sempre
    assert linhas[4] == "0"
    assert linhas[5] == "0"
    assert linhas[6] == calcular(CHAVE_DEMO, bytes(range(150))).hex().upper()
