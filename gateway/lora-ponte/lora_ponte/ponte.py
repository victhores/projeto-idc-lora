"""O serviço: liga os canais do modem, a lógica da rede (rede.py) e o MQTT.

Tudo roda numa única thread, consumindo uma fila de eventos (linhas dos canais, mensagens
MQTT). Os canais e o paho só produzem eventos.

Enlace com o modem
------------------
- O modem manda ``$HB`` a cada 1 s por todos os canais. Um canal está "ok" se recebeu um
  ``$HB`` válido há menos de ``HB_TIMEOUT_S``.
- A ponte manda ``$HB`` ao modem a cada 1 s por todos os canais abertos (ele mostra na tela).
- Para transmitir, a ponte usa o PRIMEIRO canal ok da lista ``LORA_CANAIS``. Se a UART cair
  e o Wi-Fi estiver ok, os comandos e ACKs passam a sair pelo Wi-Fi sozinhos.
- O mesmo ``$RX`` pode chegar por dois canais: o número ``n`` do quadro descarta a cópia.
- Estado publicado (retido) em ``idc/<gw>/gateway/enlace``. ``"ok": false`` é o alarme.
"""

from __future__ import annotations

import json
import logging
import queue
import subprocess
import threading
import time
from collections import OrderedDict
from typing import Callable, Dict, List, Optional, Sequence

from . import quadro
from .canais import Canal
from .ota import ErroFirmware, RepositorioFirmware
from .rede import Rede, agora_iso

log = logging.getLogger(__name__)

HB_PERIODO_S = 1.0
HB_TIMEOUT_S = 3.5
ENLACE_PUBLICAR_S = 10.0
DEDUP_TAMANHO = 256


class EstadoCanal:
    def __init__(self) -> None:
        self.ultimo_hb: Optional[float] = None
        self.linhas_ok = 0
        self.linhas_invalidas = 0


class Ponte:
    def __init__(self, canais: Sequence[Canal], publicar: Callable[[str, dict, bool], None],
                 relogio: Callable[[], float] = time.monotonic,
                 reset_cmd: str = "", reset_apos_s: float = 20.0,
                 fila: Optional[queue.Queue] = None,
                 firmwares: Optional[RepositorioFirmware] = None) -> None:
        self.canais: List[Canal] = list(canais)
        self.fila: queue.Queue = fila or queue.Queue()
        self._publicar = publicar
        self._relogio = relogio
        self.rede = Rede(self._pub, self.transmitir, relogio=relogio)
        self.estado: Dict[Canal, EstadoCanal] = {c: EstadoCanal() for c in self.canais}
        self.modem: dict = {}              # último $HB e $BOOT do modem
        self._vistos: "OrderedDict[int, None]" = OrderedDict()   # n dos $RX já tratados
        self._ref = 0
        self._tx_pendentes: Dict[int, float] = {}
        self.tx_sem_canal = 0
        self._ultimo_hb_enviado = 0.0
        self._ultimo_enlace_pub = -1e9
        self._enlace_ok_publicado: Optional[bool] = None
        self._canal_ativo_publicado: Optional[str] = None
        self._sem_enlace_desde: Optional[float] = relogio()
        self._reset_cmd = reset_cmd
        self._reset_apos_s = reset_apos_s
        self._ultimo_reset = -1e9
        self.firmwares = firmwares          # None = OTA desligada

    def ligar_mqtt(self, publicar: Callable[[str, dict, bool], None]) -> None:
        """Troca a função de publicação (a ponte é criada antes do cliente MQTT)."""
        self._publicar = publicar

    def _pub(self, sub: str, payload: dict, retido: bool) -> None:
        self._publicar(sub, payload, retido)

    # ------------------------------------------------------------------ ciclo
    def iniciar(self) -> None:
        for c in self.canais:
            c.iniciar(self.fila)

    def parar(self) -> None:
        for c in self.canais:
            c.parar()

    def rodar(self, parar: threading.Event) -> None:
        self.iniciar()
        try:
            while not parar.is_set():
                self.passo(timeout=0.05)
        finally:
            self.parar()

    def passo(self, timeout: float = 0.0) -> None:
        """Trata os eventos pendentes e as tarefas de tempo. Os testes chamam direto."""
        try:
            ev = self.fila.get(timeout=timeout) if timeout else self.fila.get_nowait()
            self.tratar_evento(ev)
            while True:
                self.tratar_evento(self.fila.get_nowait())
        except queue.Empty:
            pass
        self.rede.tick()
        self._tarefas_periodicas()

    def tratar_evento(self, ev: tuple) -> None:
        tipo = ev[0]
        if tipo == "linha":
            self._linha_do_modem(ev[1], ev[2])
        elif tipo == "canal":
            log.info("canal %s %s", ev[1], "aberto" if ev[2] else "fechado")
            if not ev[2]:
                self.estado[ev[1]].ultimo_hb = None
            self._avaliar_enlace(forcar=True)
        elif tipo == "mqtt":
            self._mensagem_mqtt(ev[1], ev[2], ev[3])
        elif tipo == "mqtt_conectado":
            self._avaliar_enlace(forcar=True)
            self._publicar_firmwares()

    # ------------------------------------------------------------------ modem -> Pi
    def _linha_do_modem(self, canal: Canal, linha: bytes) -> None:
        if not linha.startswith(b"$"):
            log.debug("[%s] %s", canal, linha.decode("utf-8", "replace"))
            return
        campos = quadro.abrir(linha)
        est = self.estado[canal]
        if campos is None:
            est.linhas_invalidas += 1
            log.debug("[%s] linha inválida: %r", canal, linha)
            return
        est.linhas_ok += 1
        tipo = campos[0]
        try:
            if tipo == "RX":
                self._rx(campos)
            elif tipo == "HB":
                est.ultimo_hb = self._relogio()
                self._hb(campos)
            elif tipo == "TXOK":
                self._tx_pendentes.pop(int(campos[1]), None)
            elif tipo == "TXERR":
                ref = int(campos[1])
                if self._tx_pendentes.pop(ref, None) is not None:
                    log.warning("modem não transmitiu o quadro %d: %s", ref,
                                campos[2] if len(campos) > 2 else "?")
            elif tipo == "BOOT":
                self._boot(canal, campos)
            else:
                log.debug("[%s] tipo desconhecido: %s", canal, tipo)
        except (ValueError, IndexError) as e:
            log.warning("[%s] quadro %s mal formado (%s): %r", canal, tipo, e, linha)

    def _rx(self, campos: List[str]) -> None:
        n, rssi, snr, dados = int(campos[1]), int(campos[2]), int(campos[3]), \
            bytes.fromhex(campos[4])
        if n in self._vistos:               # mesma recepção, chegou por outro canal
            return
        self._vistos[n] = None
        if len(self._vistos) > DEDUP_TAMANHO:
            self._vistos.popitem(last=False)
        self.rede.quadro_recebido(dados, rssi, snr)

    def _hb(self, campos: List[str]) -> None:
        nomes = ("uptime_s", "rx_ok", "rx_descartados", "tx_ok", "tx_erro", "fila_tx",
                 "linhas_invalidas")
        for nome, valor in zip(nomes, campos[1:]):
            self.modem[nome] = int(valor)

    def _boot(self, canal: Canal, campos: List[str]) -> None:
        # $BOOT,<versao_enlace>,<fw>,<net_id>,<motivo_reset>
        info = {"versao_enlace": campos[1], "fw": campos[2], "net_id": campos[3],
                "motivo_reset": campos[4] if len(campos) > 4 else "?"}
        log.warning("modem (re)iniciou: %s (via %s)", info, canal)
        self.modem["boot"] = info
        self._vistos.clear()                # o modem recomeça o n do zero
        self._tx_pendentes.clear()
        if campos[1] != "1":
            log.error("versão do enlace do modem (%s) diferente da esperada (1)", campos[1])

    # ------------------------------------------------------------------ Pi -> modem
    def canal_ativo(self) -> Optional[Canal]:
        """Primeiro canal (na ordem de LORA_CANAIS) com heartbeat do modem em dia."""
        agora = self._relogio()
        for c in self.canais:
            hb = self.estado[c].ultimo_hb
            if c.aberto and hb is not None and agora - hb < HB_TIMEOUT_S:
                return c
        return None

    def transmitir(self, dados: bytes) -> None:
        canal = self.canal_ativo()
        if canal is None:
            # Sem modem não há o que fazer agora. O nó repete a mudança de DI e a fila de
            # comandos tenta de novo; quando o enlace voltar, tudo continua.
            self.tx_sem_canal += 1
            log.warning("sem enlace com o modem: quadro de %d bytes não enviado", len(dados))
            return
        self._ref = self._ref % 65535 + 1
        self._tx_pendentes[self._ref] = self._relogio()
        if len(self._tx_pendentes) > 64:    # TXOK perdidos não podem acumular
            self._tx_pendentes.pop(next(iter(self._tx_pendentes)))
        canal.escrever(quadro.montar("TX", self._ref, dados.hex().upper()))

    # ------------------------------------------------------------------ MQTT -> rede
    def _mensagem_mqtt(self, sub: str, payload: bytes, retido: bool) -> None:
        partes = sub.split("/")
        if partes[:3] == ["gateway", "ota", "enviar"] and len(partes) == 4:
            if not retido:              # um envio retido no broker não é gravado de novo
                self._receber_firmware(partes[3], payload)
            return
        if partes[:3] == ["gateway", "ota", "apagar"] and len(partes) == 4:
            if not retido:              # nem um pedido de apagar retido é repetido
                self._apagar_firmware(partes[3])
            return
        if len(partes) < 3 or partes[0] != "node":
            return
        try:
            node = int(partes[1], 16)
        except ValueError:
            log.warning("tópico com id inválido: %s", sub)
            return

        if partes[2:] == ["status"]:
            if retido:
                try:
                    self.rede.no_retido(node, bool(json.loads(payload).get("online")))
                except (ValueError, AttributeError):
                    pass
            return

        if partes[2:] == ["ota"]:
            self._pedido_ota(node, payload)
            return

        if partes[2] != "cmd" or partes[3:4] == ["ack"]:
            return
        try:
            if len(partes) == 5 and partes[3] == "do":
                mascara, valor, cmd_id = _cmd_uma_saida(int(partes[4]), payload)
            elif len(partes) == 3:
                mascara, valor, cmd_id = _cmd_json(payload)
            else:
                return
        except ValueError as e:
            log.warning("comando inválido em %s: %s", sub, e)
            self._publicar(f"node/{node:04X}/cmd/ack",
                           {"id": None, "resultado": "invalido", "erro": str(e),
                            "ts": agora_iso()}, False)
            return
        self.rede.comando(node, mascara, valor, cmd_id)

    # ------------------------------------------------------------------ OTA
    def _pedido_ota(self, node: int, payload: bytes) -> None:
        """node/<id>/ota  {"arquivo": "no-1.2.0.bin", "id": 7}  (ou só o nome, em texto)."""
        try:
            doc = json.loads(payload)
        except ValueError:
            doc = payload.decode("utf-8", "replace").strip()
        if isinstance(doc, str):
            doc = {"arquivo": doc}
        ota_id = doc.get("id") if isinstance(doc, dict) else None
        arquivo = doc.get("arquivo") if isinstance(doc, dict) else None
        try:
            if self.firmwares is None:
                raise ErroFirmware("OTA desligada neste gateway (OTA_HTTP_PORTA=0)")
            img = self.firmwares.preparar(arquivo)
        except ErroFirmware as e:
            log.warning("OTA recusada para node %04X: %s", node, e)
            self._publicar(f"node/{node:04X}/ota/estado",
                           {"id": ota_id, "estado": "recusada", "erro": str(e),
                            "arquivo": arquivo, "ts": agora_iso()}, False)
            return
        self.firmwares.liberar(img)
        self._publicar_firmwares()
        self.rede.ota(node, img.sha256, img.tamanho, img.arquivo, ota_id)

    def _receber_firmware(self, arquivo: str, dados: bytes) -> None:
        """gateway/ota/enviar/<arquivo> (payload = o firmware.bin): grava na pasta da OTA.

        O resultado vai em gateway/ota/recebido (fora de enviar/+, para não voltar para cá)
        e a lista de firmwares é republicada.
        """
        resultado = {"arquivo": arquivo, "tamanho": len(dados), "ts": agora_iso()}
        try:
            if self.firmwares is None:
                raise ErroFirmware("OTA desligada neste gateway (OTA_HTTP_PORTA=0)")
            img = self.firmwares.salvar(arquivo, dados)
        except ErroFirmware as e:
            log.warning("firmware %s recusado: %s", arquivo, e)
            resultado.update(ok=False, erro=str(e))
        else:
            log.info("firmware %s recebido pelo MQTT (%d bytes, sha256 %s)", arquivo,
                     img.tamanho, img.sha_hex[:16])
            resultado.update(ok=True, sha256=img.sha_hex)
        self._publicar("gateway/ota/recebido", resultado, False)
        self._publicar_firmwares()

    def _apagar_firmware(self, arquivo: str) -> None:
        """gateway/ota/apagar/<arquivo>: apaga da pasta da OTA (gerenciamento pelo painel).

        Recusa um arquivo que está numa OTA em andamento. O resultado vai em gateway/ota/apagado
        (fora de apagar/+) e a lista de firmwares é republicada.
        """
        resultado = {"arquivo": arquivo, "ts": agora_iso()}
        try:
            if self.firmwares is None:
                raise ErroFirmware("OTA desligada neste gateway (OTA_HTTP_PORTA=0)")
            em_uso = [o for o in self.rede.otas.values() if o.arquivo == arquivo]
            if em_uso:
                raise ErroFirmware(f"{arquivo} está numa OTA em andamento (nó "
                                   f"{em_uso[0].node:04X}); espere terminar")
            self.firmwares.apagar(arquivo)
        except ErroFirmware as e:
            log.warning("firmware %s não apagado: %s", arquivo, e)
            resultado.update(ok=False, erro=str(e))
        else:
            log.info("firmware %s apagado pelo painel", arquivo)
            resultado.update(ok=True)
        self._publicar("gateway/ota/apagado", resultado, False)
        self._publicar_firmwares()

    def _publicar_firmwares(self) -> None:
        if self.firmwares is not None:
            self._publicar("gateway/ota/firmwares",
                           {"arquivos": self.firmwares.listar(), "ts": agora_iso()}, True)

    # ------------------------------------------------------------------ tempo
    def _tarefas_periodicas(self) -> None:
        agora = self._relogio()
        if agora - self._ultimo_hb_enviado >= HB_PERIODO_S:
            self._ultimo_hb_enviado = agora
            linha = quadro.montar("HB", int(agora))
            for c in self.canais:
                if c.aberto:
                    c.escrever(linha)
        self._avaliar_enlace()
        self._talvez_reiniciar_modem(agora)

    def resumo_enlace(self) -> dict:
        agora = self._relogio()
        ativo = self.canal_ativo()
        canais = []
        for c in self.canais:
            est = self.estado[c]
            hb = est.ultimo_hb
            canais.append({
                "nome": c.nome,
                "aberto": c.aberto,
                "modem_ok": c.aberto and hb is not None and agora - hb < HB_TIMEOUT_S,
                "hb_ha_s": round(agora - hb, 1) if hb is not None else None,
                "linhas_invalidas": est.linhas_invalidas,
            })
        return {
            "ok": ativo is not None,
            "canal_ativo": ativo.nome if ativo else None,
            "canais": canais,
            "modem": dict(self.modem),
            "tx_sem_canal": self.tx_sem_canal,
            "ts": agora_iso(),
        }

    def _avaliar_enlace(self, forcar: bool = False) -> None:
        agora = self._relogio()
        ativo = self.canal_ativo()
        ok = ativo is not None
        nome = ativo.nome if ativo else None
        mudou = ok != self._enlace_ok_publicado or nome != self._canal_ativo_publicado
        if mudou:
            if ok:
                log.info("enlace com o modem ok via %s", nome)
                self._sem_enlace_desde = None
            elif self._enlace_ok_publicado is None:
                log.info("aguardando o primeiro heartbeat do modem...")
            else:
                log.error("ALARME: sem enlace com o modem LoRa")
                self._sem_enlace_desde = agora
        if mudou or forcar or agora - self._ultimo_enlace_pub >= ENLACE_PUBLICAR_S:
            self._ultimo_enlace_pub = agora
            self._enlace_ok_publicado, self._canal_ativo_publicado = ok, nome
            self._publicar("gateway/enlace", self.resumo_enlace(), True)

    def _talvez_reiniciar_modem(self, agora: float) -> None:
        if not self._reset_cmd or self._sem_enlace_desde is None:
            return
        if agora - self._sem_enlace_desde < self._reset_apos_s:
            return
        if agora - self._ultimo_reset < 3 * self._reset_apos_s:
            return
        self._ultimo_reset = agora
        log.error("sem enlace há %.0f s: reiniciando o modem (%s)",
                  agora - self._sem_enlace_desde, self._reset_cmd)
        try:
            subprocess.run(self._reset_cmd, shell=True, timeout=10, check=False)
        except Exception as e:
            log.error("falha ao reiniciar o modem: %s", e)


# ---------------------------------------------------------------------- comandos
def _valor_saida(v) -> Optional[int]:
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)) and v in (0, 1):
        return int(v)
    if isinstance(v, str) and v.strip().lower() in ("1", "true", "on", "liga", "ligar"):
        return 1
    if isinstance(v, str) and v.strip().lower() in ("0", "false", "off", "desliga", "desligar"):
        return 0
    raise ValueError(f"valor de saída inválido: {v!r}")


def _cmd_json(payload: bytes):
    """{"do": [1, null], "id": 17}  ->  (mascara, valor, id). null = não mexer."""
    try:
        doc = json.loads(payload)
    except ValueError:
        raise ValueError("payload não é JSON")
    if not isinstance(doc, dict) or not isinstance(doc.get("do"), list):
        raise ValueError('esperado {"do": [..]}')
    mascara = valor = 0
    for i, v in enumerate(doc["do"]):
        b = _valor_saida(v)
        if b is None:
            continue
        if i >= 8:
            raise ValueError("saída inexistente")
        mascara |= 1 << i
        valor |= b << i
    if not mascara:
        raise ValueError("nenhuma saída para alterar")
    return mascara, valor, doc.get("id")


def _cmd_uma_saida(numero: int, payload: bytes):
    """Tópico .../cmd/do/<n> (n = 1, 2...) com payload 1/0/true/false/"on"/"off"."""
    if numero < 1 or numero > 8:
        raise ValueError("saída inexistente")
    texto = payload.decode("utf-8", "replace").strip()
    try:
        v = json.loads(texto)
    except ValueError:
        v = texto
    cmd_id = None
    if isinstance(v, dict):                   # {"valor": 1, "id": ...}
        cmd_id = v.get("id")
        v = v.get("valor")
    b = _valor_saida(v)
    if b is None:
        raise ValueError("valor ausente")
    bit = 1 << (numero - 1)
    return bit, bit if b else 0, cmd_id
