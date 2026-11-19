"""Servidor HTTP dos firmwares do nó, para a atualização remota (OTA).

O nó recebe o pedido por LoRa, liga o Wi-Fi e baixa daqui:

    GET /node-1.0.1.bin     firmware do nó (com o cabeçalho x-MD5, que o ESP32 confere)
    GET /gateway-1.1.0.bin  firmware do modem do gateway
    GET /                   lista em JSON das versões disponíveis (para conferir no navegador)

Só serve arquivos ``node-x.y.z.bin`` e ``gateway-x.y.z.bin`` da pasta configurada: nada de
listar diretórios nem sair da pasta. O lora-ponte sobe este servidor numa thread quando
``OTA_PORTA`` não é 0 (padrão 8070, pasta ``OTA_PASTA``). Também roda sozinho:

    python -m lora_ponte.ota_servidor --pasta ~/firmware --porta 8070

Guia: docs/ota-firmware.md
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional, Tuple

log = logging.getLogger(__name__)

NOME_VALIDO = re.compile(r"^(node|gateway)-(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.bin$")


class _CacheMd5:
    """MD5 de cada arquivo, recalculado só se o arquivo mudar (tamanho ou data)."""

    def __init__(self) -> None:
        self._dados: Dict[str, Tuple[float, int, str]] = {}
        self._trava = threading.Lock()

    def md5(self, caminho: str) -> str:
        st = os.stat(caminho)
        with self._trava:
            atual = self._dados.get(caminho)
            if atual and atual[0] == st.st_mtime and atual[1] == st.st_size:
                return atual[2]
        h = hashlib.md5()
        with open(caminho, "rb") as f:
            for bloco in iter(lambda: f.read(65536), b""):
                h.update(bloco)
        with self._trava:
            self._dados[caminho] = (st.st_mtime, st.st_size, h.hexdigest())
        return h.hexdigest()


def listar_versoes(pasta: str) -> list:
    versoes = []
    try:
        nomes = os.listdir(pasta)
    except FileNotFoundError:
        return versoes
    for nome in nomes:
        m = NOME_VALIDO.match(nome)
        if m and os.path.isfile(os.path.join(pasta, nome)):
            versoes.append({"alvo": m.group(1),
                            "versao": ".".join(str(int(x)) for x in m.groups()[1:]),
                            "arquivo": nome,
                            "bytes": os.path.getsize(os.path.join(pasta, nome))})
    versoes.sort(key=lambda v: (v["alvo"], tuple(int(x) for x in v["versao"].split("."))))
    return versoes


def criar_servidor(pasta: str, porta: int, host: str = "0.0.0.0") -> ThreadingHTTPServer:
    pasta = os.path.abspath(os.path.expanduser(pasta))
    cache = _CacheMd5()

    class Handler(BaseHTTPRequestHandler):
        server_version = "lora-ponte-ota/1"

        def log_message(self, fmt, *args):     # vai para o logging do serviço
            log.debug("%s %s", self.address_string(), fmt % args)

        def _enviar_json(self, codigo: int, doc) -> None:
            corpo = json.dumps(doc, ensure_ascii=False, indent=1).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(corpo)

        def _arquivo(self) -> Optional[str]:
            nome = self.path.split("?", 1)[0].lstrip("/")
            if not NOME_VALIDO.match(nome):
                return None
            caminho = os.path.join(pasta, nome)
            return caminho if os.path.isfile(caminho) else None

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if self.path.split("?", 1)[0] in ("/", ""):
                self._enviar_json(200, {"pasta": pasta, "versoes": listar_versoes(pasta)})
                return
            caminho = self._arquivo()
            mac = self.headers.get("x-ESP32-STA-MAC", "?")
            versao_no = self.headers.get("x-ESP32-version", "?")
            if caminho is None:
                log.warning("OTA: %s pediu %s, que não existe em %s (nó %s, versão %s)",
                            self.address_string(), self.path, pasta, mac, versao_no)
                self._enviar_json(404, {"erro": "firmware não encontrado", "pasta": pasta})
                return
            tamanho = os.path.getsize(caminho)
            md5 = cache.md5(caminho)
            log.info("OTA: enviando %s (%d bytes, md5 %s) para %s (nó %s, rodando %s)",
                     os.path.basename(caminho), tamanho, md5, self.address_string(), mac,
                     versao_no)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(tamanho))
            self.send_header("x-MD5", md5)          # a HTTPUpdate do ESP32 confere este valor
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                with open(caminho, "rb") as f:
                    for bloco in iter(lambda: f.read(4096), b""):
                        self.wfile.write(bloco)
            except (BrokenPipeError, ConnectionResetError):
                log.warning("OTA: %s desconectou no meio do download", self.address_string())

    srv = ThreadingHTTPServer((host, porta), Handler)
    srv.daemon_threads = True
    return srv


def iniciar_em_thread(pasta: str, porta: int) -> Optional[ThreadingHTTPServer]:
    """Sobe o servidor em segundo plano. Retorna None (e só avisa) se a porta estiver ocupada."""
    try:
        srv = criar_servidor(pasta, porta)
    except OSError as e:
        log.error("servidor de firmware não subiu na porta %d: %s", porta, e)
        return None
    threading.Thread(target=srv.serve_forever, name="ota-http", daemon=True).start()
    n = len(listar_versoes(pasta))
    log.info("servidor de firmware em http://0.0.0.0:%d/ (pasta %s, %d versão(ões))",
             porta, os.path.abspath(os.path.expanduser(pasta)), n)
    return srv


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pasta", default=".", help="pasta com os node-x.y.z.bin (padrão: atual)")
    ap.add_argument("--porta", type=int, default=8070)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    srv = criar_servidor(args.pasta, args.porta)
    log.info("servindo %s em http://0.0.0.0:%d/", os.path.abspath(args.pasta), args.porta)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
