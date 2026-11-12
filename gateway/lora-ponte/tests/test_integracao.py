"""Ponta a ponta sem placas: simulador do modem numa serial virtual (pty) <-> CanalSerial
real (pyserial) <-> Ponte. Só o MQTT é trocado por uma lista. Linux/macOS."""

import json
import os
import select
import sys
import threading
import time

import pytest

from lora_ponte.canais import CanalSerial
from lora_ponte.ponte import Ponte
from lora_ponte.simulador import ModemVirtual

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="precisa de pty")


def test_simulador_serial_ponte():
    pytest.importorskip("serial")
    import tty

    mestre, escravo = os.openpty()
    tty.setraw(escravo)
    modem = ModemVirtual(lambda b: os.write(mestre, b), n_nos=2, semente=1, periodo_di_s=1.5)
    parar = threading.Event()

    def rodar_modem():
        while not parar.is_set():
            r, _, _ = select.select([mestre], [], [], 0.02)
            if r:
                modem.bytes_do_pi(os.read(mestre, 4096))
            modem.passo()

    publicados = []
    ponte = Ponte([CanalSerial(os.ttyname(escravo))],
                  lambda s, d, r: publicados.append((s, d)))
    t_modem = threading.Thread(target=rodar_modem, daemon=True)
    t_ponte = threading.Thread(target=ponte.rodar, args=(parar,), daemon=True)
    t_modem.start()
    t_ponte.start()
    try:
        alvo = modem.nos[0]
        topico = f"node/{alvo.id:04X}"
        prazo = time.monotonic() + 8
        while time.monotonic() < prazo and not any(s == topico + "/telemetry" for s, _ in publicados):
            time.sleep(0.05)
        assert any(s == topico + "/telemetry" for s, _ in publicados), publicados

        # Comando pelo "MQTT": a ponte manda ao rádio, o nó virtual aplica e responde.
        ponte.fila.put(("mqtt", topico + "/cmd", json.dumps({"do": [1, 1], "id": "t1"}).encode(),
                        False))
        prazo = time.monotonic() + 5
        while time.monotonic() < prazo and not any(s == topico + "/cmd/ack" for s, _ in publicados):
            time.sleep(0.05)
        acks = [d for s, d in publicados if s == topico + "/cmd/ack"]
        assert acks and acks[0]["resultado"] == "ok" and acks[0]["id"] == "t1"
        assert alvo.dout == 0b11

        # Mudanças de DI foram confirmadas: os nós não ficam repetindo.
        time.sleep(1.0)
        motivos = [d["motivo"] for s, d in publicados if s.endswith("/telemetry")]
        assert "mudanca_di" in motivos
        enlace = [d for s, d in publicados if s == "gateway/enlace"][-1]
        assert enlace["ok"] is True and enlace["modem"]["uptime_s"] >= 0
    finally:
        parar.set()
        t_ponte.join(3)
        t_modem.join(3)
        os.close(mestre)
        os.close(escravo)
