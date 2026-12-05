"""Firmwares para OTA dos nós: a pasta de imagens e o servidor HTTP de onde o nó baixa.

Fluxo (detalhes em ``docs/ota.md``):

1. Alguém copia o ``firmware.bin`` do nó para ``OTA_DIR`` no Pi (ex.: ``no-1.2.0.bin``).
2. Publica ``idc/<gw>/node/<id>/ota`` com ``{"arquivo": "no-1.2.0.bin"}``.
3. A ponte confere o arquivo (cabeçalho de imagem do ESP32-S3), calcula o SHA-256 e o
   *libera* no servidor HTTP em ``/fw/<sha256>.bin``. Só imagens liberadas são servidas:
   não dá para baixar qualquer arquivo da pasta, nem pedir um nome qualquer.
4. A rede LoRa (rede.py) manda ao nó o tamanho e o SHA-256; o nó baixa por Wi-Fi, confere
   o SHA-256 e reinicia na imagem nova.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional

log = logging.getLogger(__name__)

NOME_VALIDO = re.compile(r"^[A-Za-z0-9._-]{1,80}\.bin$")
CAMINHO_FW = re.compile(r"^/fw/([0-9a-f]{64})\.bin$")

# Cabeçalho de imagem de aplicativo do ESP-IDF (esp_image_header_t)
ESP_IMAGEM_MAGICO = 0xE9
ESP_CHIP_ESP32S3 = 9            # chip_id nos bytes 12..13 (little-endian)
TAM_MIN = 1024
TAM_MAX = 8 * 1024 * 1024


class ErroFirmware(ValueError):
    pass


@dataclass(frozen=True)
class Imagem:
    arquivo: str
    caminho: str
    tamanho: int
    sha256: bytes

    @property
    def sha_hex(self) -> str:
        return self.sha256.hex()


def conferir_imagem(dados: bytes) -> None:
    """Recusa o que não é um app do ESP32-S3 (ex.: o .elf, ou o bootloader, por engano)."""
    if len(dados) < 24 or dados[0] != ESP_IMAGEM_MAGICO:
        raise ErroFirmware("não é uma imagem de app do ESP32 (use o firmware.bin do .pio/build)")
    chip = dados[12] | dados[13] << 8
    if chip != ESP_CHIP_ESP32S3:
        raise ErroFirmware(f"imagem para outro chip (chip_id {chip}, esperado ESP32-S3)")


class RepositorioFirmware:
    def __init__(self, pasta: str) -> None:
        self.pasta = pasta
        self._liberadas: Dict[str, Imagem] = {}
        self._trava = threading.Lock()

    def listar(self) -> List[dict]:
        try:
            nomes = sorted(n for n in os.listdir(self.pasta) if NOME_VALIDO.match(n))
        except OSError:
            return []
        saida = []
        for n in nomes:
            try:
                saida.append({"arquivo": n,
                              "tamanho": os.path.getsize(os.path.join(self.pasta, n))})
            except OSError:
                pass
        return saida

    def preparar(self, arquivo: object) -> Imagem:
        """Confere ``arquivo`` (só o nome, dentro de OTA_DIR) e calcula o SHA-256."""
        if not isinstance(arquivo, str) or not NOME_VALIDO.match(arquivo):
            raise ErroFirmware("nome de arquivo inválido (esperado algo como no-1.2.0.bin)")
        caminho = os.path.join(self.pasta, arquivo)
        try:
            with open(caminho, "rb") as f:
                dados = f.read(TAM_MAX + 1)
        except FileNotFoundError:
            raise ErroFirmware(f"{arquivo} não existe em {self.pasta}")
        except OSError as e:
            raise ErroFirmware(f"não consegui ler {arquivo}: {e.strerror}")
        if not TAM_MIN <= len(dados) <= TAM_MAX:
            raise ErroFirmware(f"tamanho {len(dados)} fora do esperado")
        conferir_imagem(dados)
        return Imagem(arquivo, caminho, len(dados), hashlib.sha256(dados).digest())

    def salvar(self, arquivo: object, dados: bytes) -> Imagem:
        """Grava em OTA_DIR um firmware recebido pelo painel (MQTT gateway/ota/enviar/<arquivo>).

        Confere nome, tamanho e cabeçalho antes de gravar, e não troca um arquivo que já existe
        com outro conteúdo (o nome diz a versão; para uma versão nova, use outro nome). Mandar o
        mesmo arquivo de novo não é erro. Grava num temporário e renomeia: quem estiver lendo a
        pasta nunca vê um arquivo pela metade.
        """
        if not isinstance(arquivo, str) or not NOME_VALIDO.match(arquivo):
            raise ErroFirmware("nome de arquivo inválido (esperado algo como no-1.2.0.bin)")
        if not TAM_MIN <= len(dados) <= TAM_MAX:
            raise ErroFirmware(f"tamanho {len(dados)} fora do esperado")
        conferir_imagem(dados)
        caminho = os.path.join(self.pasta, arquivo)
        with self._trava:
            try:
                with open(caminho, "rb") as f:
                    if f.read(TAM_MAX + 1) != dados:
                        raise ErroFirmware(f"já existe um {arquivo} diferente na pasta; "
                                           "use outro nome (ex.: suba a versão)")
            except FileNotFoundError:
                temporario = caminho + ".parcial"
                try:
                    with open(temporario, "wb") as f:
                        f.write(dados)
                    os.replace(temporario, caminho)
                except OSError as e:
                    raise ErroFirmware(f"não consegui gravar {arquivo}: {e.strerror}")
        return Imagem(arquivo, caminho, len(dados), hashlib.sha256(dados).digest())

    def apagar(self, arquivo: object) -> None:
        """Apaga um firmware de OTA_DIR (pedido pelo painel: gateway/ota/apagar/<arquivo>).

        Só aceita um nome de firmware válido, dentro da pasta. Deixa de servir a imagem na hora.
        """
        if not isinstance(arquivo, str) or not NOME_VALIDO.match(arquivo):
            raise ErroFirmware("nome de arquivo inválido")
        with self._trava:
            try:
                os.remove(os.path.join(self.pasta, arquivo))
            except FileNotFoundError:
                raise ErroFirmware(f"{arquivo} não existe em {self.pasta}")
            except OSError as e:
                raise ErroFirmware(f"não consegui apagar {arquivo}: {e.strerror}")
            for sha, img in list(self._liberadas.items()):
                if img.arquivo == arquivo:
                    del self._liberadas[sha]

    def liberar(self, img: Imagem) -> None:
        with self._trava:
            self._liberadas[img.sha_hex] = img

    def liberada(self, sha_hex: str) -> Optional[Imagem]:
        with self._trava:
            return self._liberadas.get(sha_hex)


class _Handler(BaseHTTPRequestHandler):
    repositorio: RepositorioFirmware      # definido em ServidorFirmware
    server_version = "lora-ponte-ota"

    def do_GET(self) -> None:  # noqa: N802 (nome exigido pelo http.server)
        m = CAMINHO_FW.match(self.path)
        img = self.repositorio.liberada(m.group(1)) if m else None
        if img is None:
            self.send_error(404)
            return
        try:
            with open(img.caminho, "rb") as f:
                dados = f.read()
        except OSError:
            self.send_error(404)
            return
        # O arquivo pode ter sido trocado depois de liberado: só entrega se ainda for o mesmo.
        if hashlib.sha256(dados).digest() != img.sha256:
            log.warning("OTA: %s mudou depois de liberado; não será servido", img.arquivo)
            self.send_error(409, "arquivo mudou")
            return
        log.info("OTA: %s baixando %s (%d bytes)", self.client_address[0], img.arquivo,
                 len(dados))
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def log_message(self, fmt: str, *args) -> None:
        log.debug("http %s: " + fmt, self.client_address[0], *args)


class ServidorFirmware:
    """HTTP numa thread própria. ``porta=0`` sorteia uma porta livre (testes)."""

    def __init__(self, repositorio: RepositorioFirmware, host: str = "0.0.0.0",
                 porta: int = 8070) -> None:
        handler = type("Handler", (_Handler,), {"repositorio": repositorio})
        self._srv = ThreadingHTTPServer((host, porta), handler)
        self._srv.daemon_threads = True
        self._thread = threading.Thread(target=self._srv.serve_forever, name="ota-http",
                                        daemon=True)

    @property
    def porta(self) -> int:
        return self._srv.server_address[1]

    def iniciar(self) -> None:
        self._thread.start()
        log.info("OTA: servidor de firmware em http://0.0.0.0:%d/fw/", self.porta)

    def parar(self) -> None:
        self._srv.shutdown()
        self._srv.server_close()
