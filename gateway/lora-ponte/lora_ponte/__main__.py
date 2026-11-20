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
from .assinatura import CHAVE_DEMO, Assinatura, chave_do_texto
from .ota_servidor import iniciar_em_thread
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

    if cfg.chave:
        chave = chave_do_texto(cfg.chave)
    else:
        chave = CHAVE_DEMO
        log.warning("LORA_CHAVE vazia: usando a chave de demonstração, que está no GitHub. "
                    "Defina a sua em /etc/lora-ponte.env e no include/chave_lora.h dos nós.")

    canais = [criar_canal(c, cfg.baud) for c in cfg.canais]
    ponte = Ponte(canais, publicar=lambda *a: None, reset_cmd=cfg.reset_cmd,
                  reset_apos_s=cfg.reset_apos_s, assinatura=Assinatura(chave))
    mqtt = ClienteMqtt(cfg.mqtt_host, cfg.mqtt_porta, cfg.mqtt_usuario, cfg.mqtt_senha,
                       cfg.prefixo, ponte.fila)
    ponte.ligar_mqtt(mqtt.publicar)

    if cfg.ota_porta:
        iniciar_em_thread(cfg.ota_pasta, cfg.ota_porta)   # firmwares do nó (OTA)

    parar = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: parar.set())   # systemctl stop
    signal.signal(signal.SIGINT, lambda *_: parar.set())    # Ctrl+C
    mqtt.iniciar()
    try:
        ponte.rodar(parar)
    finally:
        mqtt.parar()
        log.info("encerrado")


if __name__ == "__main__":
    main()
