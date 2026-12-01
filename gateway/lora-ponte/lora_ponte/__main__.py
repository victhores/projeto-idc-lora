"""python -m lora_ponte [--env arquivo.env]"""

from __future__ import annotations

import argparse
import logging
import signal
import threading

from . import __version__
from .canais import criar_canal
from .config import Config, ler_arquivo_env
from .mqtt import ClienteMqtt
from .ota import RepositorioFirmware, ServidorFirmware
from .ponte import Ponte


def main() -> None:
    ap = argparse.ArgumentParser(prog="lora_ponte", description=__doc__)
    ap.add_argument("--env", help="arquivo KEY=valor (senão, usa as variáveis de ambiente)")
    args = ap.parse_args()

    cfg = Config.do_ambiente(ler_arquivo_env(args.env) if args.env else None)
    logging.basicConfig(level=getattr(logging, cfg.log_level, logging.INFO),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("lora_ponte")
    log.info("lora-ponte %s | gateway %s | canais %s | MQTT %s:%d", __version__,
             cfg.gateway_id, ", ".join(cfg.canais), cfg.mqtt_host, cfg.mqtt_porta)

    canais = [criar_canal(c, cfg.baud) for c in cfg.canais]
    firmwares = servidor = None
    if cfg.ota_porta:
        firmwares = RepositorioFirmware(cfg.ota_dir)
        try:
            servidor = ServidorFirmware(firmwares, porta=cfg.ota_porta)
        except OSError as e:
            log.error("OTA desligada: não abri a porta %d (%s)", cfg.ota_porta, e)
            firmwares = None
    ponte = Ponte(canais, publicar=lambda *a: None, reset_cmd=cfg.reset_cmd,
                  reset_apos_s=cfg.reset_apos_s, firmwares=firmwares)
    mqtt = ClienteMqtt(cfg.mqtt_host, cfg.mqtt_porta, cfg.mqtt_usuario, cfg.mqtt_senha,
                       cfg.prefixo, ponte.fila)
    ponte.ligar_mqtt(mqtt.publicar)

    parar = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: parar.set())   # systemctl stop
    signal.signal(signal.SIGINT, lambda *_: parar.set())    # Ctrl+C
    mqtt.iniciar()
    if servidor:
        servidor.iniciar()
    try:
        ponte.rodar(parar)
    finally:
        if servidor:
            servidor.parar()
        mqtt.parar()
        log.info("encerrado")


if __name__ == "__main__":
    main()
