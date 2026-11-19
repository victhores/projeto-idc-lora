"""Lógica da rede LoRa: o que antes ficava no firmware do gateway.

- Decodifica o STATUS de cada nó e publica a telemetria.
- Responde com ACK as mudanças de DI (o nó repete até receber).
- Descarta duplicados, conta pacotes perdidos e detecta nó offline (~33 s).
- Fila de comandos de DO: no máximo 1 pendente por nó, 3 tentativas, confirmação pelo
  ``dout`` de qualquer STATUS do nó.
- Atualização remota (OTA): pede a versão ao nó, acompanha os INFO que ele manda e confirma
  a versão nova quando ela dá sinal de vida (docs/ota-firmware.md).

Esta classe não sabe nada de serial nem de MQTT: recebe duas funções, ``publicar`` e
``transmitir``. Isso deixa os testes simples (tests/test_rede.py).
"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from . import protocolo as p

log = logging.getLogger(__name__)

CMD_TENTATIVAS = 3
CMD_TIMEOUT_S = 1.5        # + até 0,5 s aleatório entre tentativas
DIAG_PERIODO_S = 60.0

OTA_TENTATIVAS = 3
OTA_RESPOSTA_S = 3.0       # espera pelo INFO de resposta antes de repetir o pedido
OTA_INSTALAR_S = 240.0     # do "ota_iniciando" até o 1º boot da versão nova (download + boot)

Publicar = Callable[[str, dict, bool], None]   # (subtópico, payload, retido)
Transmitir = Callable[[bytes], None]


def id_topico(node: int) -> str:
    """nodeId -> texto do tópico: 4 dígitos hex maiúsculos (igual à tela do nó)."""
    return f"{node:04X}"


def agora_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


@dataclass
class InfoNo:
    id: int
    ultimo_seq: Optional[int] = None    # None: ainda não recebemos nenhum STATUS dele
    visto: float = 0.0
    online: bool = False
    recebidos: int = 0
    perdidos: int = 0
    duplicados: int = 0
    rssi: int = 0
    snr: int = 0


@dataclass
class CmdPendente:
    node: int
    mascara: int
    valor: int
    ids: List[object] = field(default_factory=list)   # "id" de cada pedido MQTT mesclado
    tentativas: int = 0
    enviado: float = 0.0
    espera: float = 0.0


@dataclass
class OtaPendente:
    node: int
    versao: str
    flags: int
    id: object = None
    fase: str = "pedido"        # "pedido": esperando o nó responder; "baixando": nó no Wi-Fi
    tentativas: int = 0
    enviado: float = 0.0


class Rede:
    def __init__(self, publicar: Publicar, transmitir: Transmitir,
                 relogio: Callable[[], float] = time.monotonic,
                 sorteio: Callable[[], float] = random.random,
                 offline_s: float = p.OFFLINE_S) -> None:
        self._publicar = publicar
        self._transmitir = transmitir
        self._relogio = relogio
        self._sorteio = sorteio
        self.offline_s = offline_s
        self.nos: Dict[int, InfoNo] = {}
        self.cmds: Dict[int, CmdPendente] = {}
        self.otas: Dict[int, OtaPendente] = {}
        self._seq_cmd = 0
        self._ultimo_diag = relogio()
        self.descartados = 0
        self.outros_tipos = 0

    # ------------------------------------------------------------------ recepção
    def quadro_recebido(self, dados: bytes, rssi: int, snr: int) -> None:
        tipo = p.tipo_de(dados)
        if tipo == p.MSG_INFO:
            self._info_recebido(dados, rssi, snr)
            return
        if tipo != p.MSG_STATUS:
            # COMANDO/ACK de outro gateway na mesma rede, ou tipo novo que esta versão não
            # conhece. Não é erro: só não é para nós.
            self.outros_tipos += 1
            log.debug("ignorado: tipo %s (%d bytes)", tipo, len(dados))
            return
        try:
            st = p.decodificar_status(dados)
        except p.PacoteInvalido as e:
            self.descartados += 1
            log.warning("STATUS descartado: %s (%s)", e, dados.hex())
            return

        # Confirma antes de olhar duplicados: se o nosso ACK se perdeu, o nó repete e
        # precisa de outro ACK, mesmo que o STATUS não seja publicado de novo.
        if st.motivo == p.MOT_MUDANCA_DI:
            self._transmitir(p.montar_ack(st.node, st.seq))

        perdidos = self._atualizar_tabela(st, rssi, snr)
        if perdidos is None:
            log.debug("duplicado: node %s seq %d", id_topico(st.node), st.seq)
            return

        self._publicar(f"node/{id_topico(st.node)}/telemetry", {
            "node": id_topico(st.node),
            "seq": st.seq,
            "motivo": st.nome_motivo,
            "di": st.lista_di(),
            "do": st.lista_do(),
            "ai_mv": st.ai_mv,
            "rssi": rssi,
            "snr": snr,
            "perdidos": perdidos,
            "ts": agora_iso(),
        }, True)
        self._conferir_comando(st)

    def _atualizar_tabela(self, st: p.Status, rssi: int, snr: int) -> Optional[int]:
        """Retorna quantos pacotes se perderam desde o último, ou None se for duplicado."""
        n = self.nos.get(st.node)
        if n is None:
            n = self.nos[st.node] = InfoNo(st.node)

        perdidos = 0
        if n.ultimo_seq is not None and st.motivo != p.MOT_BOOT:   # BOOT zera o seq
            salto = (st.seq - n.ultimo_seq) & 0xFFFF   # funciona na virada do contador
            if salto == 0:
                n.duplicados += 1
                return None
            if salto < 1000:
                perdidos = salto - 1
            # salto enorme: o nó reiniciou e o BOOT se perdeu; não conta como perda

        n.ultimo_seq = st.seq
        n.visto = self._relogio()
        n.recebidos += 1
        n.perdidos += perdidos
        n.rssi, n.snr = rssi, snr
        if not n.online:
            n.online = True
            self._publicar_status(n)
        return perdidos

    def _publicar_status(self, n: InfoNo) -> None:
        log.info("node %s %s", id_topico(n.id), "online" if n.online else "offline")
        self._publicar(f"node/{id_topico(n.id)}/status",
                       {"online": n.online, "ts": agora_iso()}, True)

    def no_retido(self, node: int, online: bool) -> None:
        """Nó que o broker lembra (status retido) mas que esta execução ainda não ouviu.

        Sem isso, um nó que estava online quando o serviço reiniciou ficaria "online" para
        sempre no MQTT, mesmo morto. Aqui ele entra na tabela e, se não falar em ~33 s,
        é marcado offline normalmente.
        """
        if node in self.nos or not online:
            return
        self.nos[node] = InfoNo(node, visto=self._relogio(), online=True)

    # ------------------------------------------------------------------ comandos
    def comando(self, node: int, mascara: int, valor: int, cmd_id: object = None) -> None:
        """Pede para mudar as DO de um nó. Bits fora da máscara ficam como estão."""
        if not mascara or mascara >> p.N_DO:
            self._publicar(f"node/{id_topico(node)}/cmd/ack", {
                "id": cmd_id, "resultado": "invalido",
                "erro": f"o nó tem {p.N_DO} saídas", "ts": agora_iso()}, False)
            return
        c = self.cmds.get(node)
        if c:
            # Já há um pendente para este nó: mescla (o mais recente vence, bit a bit).
            c.valor = (c.valor & ~mascara) | (valor & mascara)
            c.mascara |= mascara
            c.tentativas = 0          # conteúdo mudou: recomeça
        else:
            c = self.cmds[node] = CmdPendente(node, mascara, valor & mascara)
            if node not in self.nos:
                log.warning("comando para node %s, que ainda não foi ouvido", id_topico(node))
        if cmd_id is not None:
            c.ids.append(cmd_id)
        self._enviar_comando(c)

    def _enviar_comando(self, c: CmdPendente) -> None:
        self._transmitir(p.montar_comando(c.node, self._seq_cmd, c.mascara, c.valor))
        self._seq_cmd = (self._seq_cmd + 1) & 0xFFFF
        c.tentativas += 1
        c.enviado = self._relogio()
        c.espera = CMD_TIMEOUT_S + 0.5 * self._sorteio()
        log.info("cmd -> node %s mascara=0x%X valor=0x%X (tentativa %d/%d)",
                 id_topico(c.node), c.mascara, c.valor, c.tentativas, CMD_TENTATIVAS)

    def _conferir_comando(self, st: p.Status) -> None:
        # Qualquer STATUS confirma se o dout já mostra o pedido (nos bits da máscara).
        # Funciona mesmo se a resposta se perder e só o heartbeat chegar.
        c = self.cmds.get(st.node)
        if c and c.tentativas and ((st.dout ^ c.valor) & c.mascara) == 0:
            self._fim_comando(c, "ok")

    def _fim_comando(self, c: CmdPendente, resultado: str) -> None:
        del self.cmds[c.node]
        log.info("cmd node %s: %s após %d tentativa(s)", id_topico(c.node), resultado,
                 c.tentativas)
        ids = c.ids or [None]
        for cmd_id in ids:
            self._publicar(f"node/{id_topico(c.node)}/cmd/ack", {
                "id": cmd_id, "resultado": resultado, "tentativas": c.tentativas,
                "ts": agora_iso()}, False)

    # ------------------------------------------------------------------ OTA
    def ota(self, node: int, versao: str, forcar: bool = False, ota_id: object = None) -> None:
        """Pede ao nó para baixar e instalar ``versao`` ("1.2.3") do servidor de firmware."""
        try:
            versao = p.versao_texto(p.versao_bytes(versao))    # normaliza ("01.2.3" -> "1.2.3")
        except ValueError as e:
            self._pub_ota(node, {"id": ota_id, "versao": versao, "resultado": "invalido",
                                 "erro_texto": str(e)})
            return
        atual = self.otas.get(node)
        if atual and atual.fase == "baixando":
            self._pub_ota(node, {"id": ota_id, "versao": versao, "resultado": "ocupado",
                                 "erro_texto": f"o nó já está instalando {atual.versao}"})
            return
        if node not in self.nos:
            log.warning("OTA para node %s, que ainda não foi ouvido", id_topico(node))
        o = self.otas[node] = OtaPendente(node, versao, p.OTA_FLAG_FORCAR if forcar else 0,
                                          ota_id)
        self._enviar_ota(o)

    def _enviar_ota(self, o: OtaPendente) -> None:
        self._transmitir(p.montar_ota(o.node, self._seq_cmd, p.OTA_ATUALIZAR, o.versao, o.flags))
        self._seq_cmd = (self._seq_cmd + 1) & 0xFFFF
        o.tentativas += 1
        o.enviado = self._relogio()
        log.info("OTA -> node %s versão %s (tentativa %d/%d)", id_topico(o.node), o.versao,
                 o.tentativas, OTA_TENTATIVAS)
        self._pub_ota(o.node, {"id": o.id, "versao": o.versao, "resultado": "pedido",
                               "tentativas": o.tentativas})

    def _pub_ota(self, node: int, estado: dict) -> None:
        estado["ts"] = agora_iso()
        # Retido: o painel mostra o último estado da OTA de cada nó mesmo se abrir depois.
        self._publicar(f"node/{id_topico(node)}/ota/estado", estado, True)

    def _fim_ota(self, node: int, resultado: str, info: p.Info) -> None:
        o = self.otas.pop(node, None)
        estado = {"id": o.id if o else None, "versao": o.versao if o else None,
                  "resultado": resultado, "fw": info.fw}
        if info.evento == p.OTA_FALHOU:
            estado["erro"] = info.erro
            estado["erro_texto"] = p.ERROS_OTA.get(info.erro, "erro da HTTPUpdate")
        log.info("OTA node %s: %s (rodando %s)", id_topico(node), resultado, info.fw)
        self._pub_ota(node, estado)

    def _info_recebido(self, dados: bytes, rssi: int, snr: int) -> None:
        try:
            info = p.decodificar_info(dados)
        except p.PacoteInvalido as e:
            self.descartados += 1
            log.warning("INFO descartado: %s (%s)", e, dados.hex())
            return
        node = info.node
        payload = {"node": id_topico(node), "fw": info.fw, "evento": info.nome_evento,
                   "rssi": rssi, "snr": snr, "ts": agora_iso()}
        if info.erro:
            payload["erro"] = info.erro
        self._publicar(f"node/{id_topico(node)}/info", payload, True)

        o = self.otas.get(node)
        if info.evento == p.OTA_NOVO_BOOT:
            # A versão nova falou pelo LoRa e chegou aqui: o caminho todo funciona. Confirma
            # (sempre, mesmo sem pedido nosso: pode ter sido antes de o serviço reiniciar).
            # Se esta confirmação se perder, o nó repete o NOVO_BOOT e confirmamos de novo.
            self._transmitir(p.montar_ota(node, self._seq_cmd, p.OTA_CONFIRMAR, info.fw))
            self._seq_cmd = (self._seq_cmd + 1) & 0xFFFF
            if o or info.seq == 0:            # seq 0 = 1º NOVO_BOOT deste boot
                self._fim_ota(node, "ok" if not o or info.fw == o.versao else "versao_diferente",
                              info)
        elif info.evento == p.OTA_INICIANDO:
            if o:
                o.fase = "baixando"
                o.enviado = self._relogio()
                self._pub_ota(node, {"id": o.id, "versao": o.versao, "resultado": "baixando",
                                     "fw": info.fw})
        elif info.evento == p.OTA_IGNORADO:
            self._fim_ota(node, "ignorado", info)
        elif info.evento == p.OTA_FALHOU:
            self._fim_ota(node, "falhou", info)
        elif info.evento == p.OTA_ROLLBACK:
            self._fim_ota(node, "rollback", info)

    # ------------------------------------------------------------------ tempo
    def tick(self) -> None:
        """Chamar várias vezes por segundo."""
        agora = self._relogio()
        for c in list(self.cmds.values()):
            if c.tentativas and agora - c.enviado < c.espera:
                continue
            if c.tentativas >= CMD_TENTATIVAS:
                self._fim_comando(c, "falhou")
            else:
                self._enviar_comando(c)

        for o in list(self.otas.values()):
            if o.fase == "pedido" and agora - o.enviado >= OTA_RESPOSTA_S:
                if o.tentativas >= OTA_TENTATIVAS:
                    del self.otas[o.node]
                    log.warning("OTA node %s: sem resposta", id_topico(o.node))
                    self._pub_ota(o.node, {"id": o.id, "versao": o.versao,
                                           "resultado": "sem_resposta",
                                           "tentativas": o.tentativas})
                else:
                    self._enviar_ota(o)
            elif o.fase == "baixando" and agora - o.enviado >= OTA_INSTALAR_S:
                del self.otas[o.node]
                log.warning("OTA node %s: a versão nova não deu sinal", id_topico(o.node))
                self._pub_ota(o.node, {"id": o.id, "versao": o.versao,
                                       "resultado": "tempo_esgotado"})

        for n in self.nos.values():
            if n.online and agora - n.visto > self.offline_s:
                n.online = False
                self._publicar_status(n)

        if agora - self._ultimo_diag >= DIAG_PERIODO_S:
            self._ultimo_diag = agora
            for n in self.nos.values():
                self._publicar(f"node/{id_topico(n.id)}/diag", {
                    "online": n.online, "recebidos": n.recebidos, "perdidos": n.perdidos,
                    "duplicados": n.duplicados, "rssi": n.rssi, "snr": n.snr,
                    "visto_ha_s": round(agora - n.visto, 1) if n.recebidos else None,
                    "ts": agora_iso()}, True)
