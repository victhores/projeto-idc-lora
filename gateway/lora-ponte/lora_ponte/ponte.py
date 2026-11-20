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

Atualização remota do modem (docs/ota-firmware.md)
--------------------------------------------------
``idc/<gw>/gateway/ota`` -> ``$OTA,<versao>,<flags>`` ao modem. Ele responde ``$INFO`` (mesmos
eventos do MSG_INFO do nó), baixa ``gateway-<versao>.bin`` pelo Wi-Fi e reinicia. Quando a
versão nova manda ``$INFO`` de novo boot, a ponte responde ``$OTAOK`` e ela vira definitiva.
Andamento em ``idc/<gw>/gateway/ota/estado`` (retido).

Assinatura dos quadros LoRa (lora_ponte/assinatura.py)
-----------------------------------------------------
Todo quadro que chega do rádio precisa da assinatura feita com ``LORA_CHAVE``; sem ela é
descartado (sem ACK, sem MQTT) e conta em ``rx_sem_assinatura`` no ``gateway/enlace``. Todo
quadro que sai (ACK, COMANDO, OTA) é assinado aqui, antes do ``$TX``.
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

from . import protocolo as p
from . import quadro
from .assinatura import Assinatura, AssinaturaInvalida
from .canais import Canal
from .rede import Rede, agora_iso

log = logging.getLogger(__name__)

HB_PERIODO_S = 1.0
HB_TIMEOUT_S = 3.5
ENLACE_PUBLICAR_S = 10.0
DEDUP_TAMANHO = 256
OTA_MODEM_RESPOSTA_S = 2.0     # espera pelo $INFO antes de repetir o $OTA
OTA_MODEM_TENTATIVAS = 3
OTA_MODEM_INSTALAR_S = 180.0   # do "iniciando" até o $INFO de novo boot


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
                 assinatura: Optional[Assinatura] = None) -> None:
        self.canais: List[Canal] = list(canais)
        # Todo quadro LoRa é assinado (lora_ponte/assinatura.py): sem a chave, não entra nem sai.
        self.assinatura = assinatura or Assinatura()
        self.rx_sem_assinatura = 0
        self._ultimo_aviso_assinatura = -1e9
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
        self.ota_modem: Optional[dict] = None   # pedido de OTA do modem em andamento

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
            elif tipo == "INFO":
                self._info_modem(campos)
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
        try:
            dados = self.assinatura.abrir(dados)
        except AssinaturaInvalida as e:
            # Nó com outra chave, firmware antigo sem assinatura ou alguém tentando se passar
            # por um nó. Não responde (nem ACK) e não publica nada.
            self.rx_sem_assinatura += 1
            agora = self._relogio()
            if agora - self._ultimo_aviso_assinatura >= 10:
                self._ultimo_aviso_assinatura = agora
                quem = f"{int.from_bytes(dados[3:5], 'little'):04X}" if len(dados) >= 5 else "?"
                log.warning("quadro recusado (%s), diz ser do nó %s, RSSI %d: %d recusado(s) até agora",
                            e, quem, rssi, self.rx_sem_assinatura)
            return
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
        self.modem["fw"] = campos[2]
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
        dados = self.assinatura.fechar(dados)
        self._ref = self._ref % 65535 + 1
        self._tx_pendentes[self._ref] = self._relogio()
        if len(self._tx_pendentes) > 64:    # TXOK perdidos não podem acumular
            self._tx_pendentes.pop(next(iter(self._tx_pendentes)))
        canal.escrever(quadro.montar("TX", self._ref, dados.hex().upper()))

    # ------------------------------------------------------------------ MQTT -> rede
    def _mensagem_mqtt(self, sub: str, payload: bytes, retido: bool) -> None:
        if sub == "gateway/ota":
            self._pedido_ota_modem(payload, retido)
            return
        partes = sub.split("/")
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
            self._pedido_ota(node, payload, retido)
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

    def _pedido_ota(self, node: int, payload: bytes, retido: bool) -> None:
        if retido:
            # Um pedido retido seria repetido a cada vez que o serviço reconecta ao broker.
            log.warning("pedido de OTA retido para node %04X ignorado (publique sem retain)",
                        node)
            return
        try:
            versao, forcar, ota_id = _pedido_ota_json(payload)
        except ValueError as e:
            log.warning("pedido de OTA inválido para node %04X: %s", node, e)
            self._publicar(f"node/{node:04X}/ota/estado",
                           {"id": None, "resultado": "invalido", "erro_texto": str(e),
                            "ts": agora_iso()}, True)
            return
        self.rede.ota(node, versao, forcar, ota_id)

    # ------------------------------------------------------------------ OTA do modem
    def _pub_ota_modem(self, estado: dict) -> None:
        estado["ts"] = agora_iso()
        self._publicar("gateway/ota/estado", estado, True)

    def _pedido_ota_modem(self, payload: bytes, retido: bool) -> None:
        if retido:
            log.warning("pedido de OTA do modem retido ignorado (publique sem retain)")
            return
        try:
            versao, forcar, ota_id = _pedido_ota_json(payload)
            versao = p.versao_texto(p.versao_bytes(versao))
        except ValueError as e:
            self._pub_ota_modem({"id": None, "resultado": "invalido", "erro_texto": str(e)})
            return
        if self.ota_modem and self.ota_modem["fase"] == "baixando":
            self._pub_ota_modem({"id": ota_id, "versao": versao, "resultado": "ocupado",
                                 "erro_texto": f"o modem já está instalando "
                                               f"{self.ota_modem['versao']}"})
            return
        self.ota_modem = {"versao": versao, "flags": p.OTA_FLAG_FORCAR if forcar else 0,
                          "id": ota_id, "fase": "pedido", "tentativas": 0, "enviado": 0.0}
        self._enviar_ota_modem()

    def _enviar_ota_modem(self) -> None:
        o = self.ota_modem
        canal = self.canal_ativo()
        o["tentativas"] += 1
        o["enviado"] = self._relogio()
        if canal is None:
            log.warning("OTA do modem: sem enlace (tentativa %d)", o["tentativas"])
        else:
            canal.escrever(quadro.montar("OTA", o["versao"], o["flags"]))
            log.info("OTA -> modem versão %s (tentativa %d/%d)", o["versao"], o["tentativas"],
                     OTA_MODEM_TENTATIVAS)
        self._pub_ota_modem({"id": o["id"], "versao": o["versao"], "resultado": "pedido",
                             "tentativas": o["tentativas"]})

    def _fim_ota_modem(self, resultado: str, fw: Optional[str], erro: int = 0) -> None:
        o, self.ota_modem = self.ota_modem, None
        estado = {"id": o["id"] if o else None, "versao": o["versao"] if o else None,
                  "resultado": resultado, "fw": fw}
        if erro:
            estado["erro"] = erro
            estado["erro_texto"] = p.ERROS_OTA.get(erro, "erro da HTTPUpdate")
        log.info("OTA do modem: %s (rodando %s)", resultado, fw)
        self._pub_ota_modem(estado)

    def _info_modem(self, campos: List[str]) -> None:
        # $INFO,<evento>,<fw>,<erro>
        evento, fw, erro = int(campos[1]), campos[2], int(campos[3]) if len(campos) > 3 else 0
        self.modem["fw"] = fw
        self.modem["info"] = {"evento": p.EVENTOS_INFO.get(evento, "desconhecido"), "fw": fw,
                              "erro": erro}
        o = self.ota_modem
        if evento == p.OTA_NOVO_BOOT:
            # O modem novo falou pelo enlace: confirma (sempre; ele repete até ouvir).
            self.transmitir_linha(quadro.montar("OTAOK", fw))
            if o:
                self._fim_ota_modem("ok" if fw == o["versao"] else "versao_diferente", fw)
        elif evento == p.OTA_INICIANDO:
            if o:
                o["fase"] = "baixando"
                o["enviado"] = self._relogio()
                self._pub_ota_modem({"id": o["id"], "versao": o["versao"],
                                     "resultado": "baixando", "fw": fw})
        elif evento == p.OTA_IGNORADO:
            self._fim_ota_modem("ignorado", fw)
        elif evento == p.OTA_FALHOU:
            self._fim_ota_modem("falhou", fw, erro)
        elif evento == p.OTA_ROLLBACK:
            self._fim_ota_modem("rollback", fw)

    def transmitir_linha(self, linha: bytes) -> None:
        """Manda uma linha de controle ao modem pelo canal ativo (ou por todos, se nenhum)."""
        canal = self.canal_ativo()
        for c in ([canal] if canal else [c for c in self.canais if c.aberto]):
            c.escrever(linha)

    def _tick_ota_modem(self, agora: float) -> None:
        o = self.ota_modem
        if not o:
            return
        if o["fase"] == "pedido" and agora - o["enviado"] >= OTA_MODEM_RESPOSTA_S:
            if o["tentativas"] >= OTA_MODEM_TENTATIVAS:
                self.ota_modem = None
                self._pub_ota_modem({"id": o["id"], "versao": o["versao"],
                                     "resultado": "sem_resposta",
                                     "tentativas": o["tentativas"]})
            else:
                self._enviar_ota_modem()
        elif o["fase"] == "baixando" and agora - o["enviado"] >= OTA_MODEM_INSTALAR_S:
            self.ota_modem = None
            self._pub_ota_modem({"id": o["id"], "versao": o["versao"],
                                 "resultado": "tempo_esgotado"})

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
        self._tick_ota_modem(agora)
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
            "rx_sem_assinatura": self.rx_sem_assinatura,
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


def _pedido_ota_json(payload: bytes):
    """{"versao": "1.0.1", "forcar": false, "id": 3}  ou só  1.0.1  ->  (versao, forcar, id)."""
    texto = payload.decode("utf-8", "replace").strip()
    try:
        doc = json.loads(texto)
    except ValueError:
        doc = texto                           # mosquitto_pub -m 1.0.1
    if isinstance(doc, str):
        return doc, False, None
    if not isinstance(doc, dict) or not isinstance(doc.get("versao"), str):
        raise ValueError('esperado {"versao": "x.y.z"}')
    return doc["versao"], bool(doc.get("forcar", False)), doc.get("id")
