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
    assert linhas[3] + "\n" == quadro.montar("RX", 12, -61, 9, "42AB").decode()
    assert linhas[4] == "0"
