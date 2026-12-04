"""Lógica da rede LoRa: o que antes ficava no firmware do gateway.

- Decodifica o STATUS de cada nó e publica a telemetria.
- Responde com ACK as mudanças de DI (o nó repete até receber).
- Descarta duplicados, conta pacotes perdidos e detecta nó offline (~33 s).
- Fila de comandos de DO: no máximo 1 pendente por nó, 3 tentativas, confirmação pelo
  ``dout`` de qualquer STATUS do nó.
- OTA: manda a ordem (MSG_OTA) e acompanha o nó pelo MSG_INFO até ele voltar na versão nova.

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

OTA_TENTATIVAS = 4         # envios do MSG_OTA até o nó responder INFO_OTA_ACEITA
OTA_INTERVALO_S = 4.0
# Prazo total da OTA: download (até 3 min) + boot + o nó repetindo o INFO_OTA_NOVA.
OTA_PRAZO_S = 6 * 60.0
INFO_DUPLICADO_S = 120.0   # mesmo seq de INFO dentro disso = repetição (só confirma)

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
    fw: Optional[str] = None
    ultimo_info: Optional[tuple] = None   # (seq, quando) do último INFO publicado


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
    sha256: bytes
    tamanho: int
    arquivo: str
    inicio: float
    ids: List[object] = field(default_factory=list)
    estado: str = "enviando"       # enviando -> baixando -> (fim)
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
        self._seq_ota = 0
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
        payload = {"online": n.online, "ts": agora_iso()}
        if n.fw:
            payload["fw"] = n.fw      # versão do firmware (requisito V12: OTA aparece no status)
        self._publicar(f"node/{id_topico(n.id)}/status", payload, True)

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

    # ------------------------------------------------------------------ INFO e OTA
    def _info_recebido(self, dados: bytes, rssi: int, snr: int) -> None:
        try:
            info = p.decodificar_info(dados)
        except p.PacoteInvalido as e:
            self.descartados += 1
            log.warning("INFO descartado: %s (%s)", e, dados.hex())
            return
        # Confirma sempre (o nó repete até receber), mesmo que seja repetição.
        self._transmitir(p.montar_ack(info.node, info.seq, p.MSG_ACK_INFO))

        agora = self._relogio()
        n = self.nos.get(info.node)
        if n is None:
            n = self.nos[info.node] = InfoNo(info.node)
        n.visto = agora               # INFO também mostra que o nó está vivo
        n.rssi, n.snr = rssi, snr
        if n.ultimo_info and n.ultimo_info[0] == info.seq and \
                agora - n.ultimo_info[1] < INFO_DUPLICADO_S:
            return
        n.ultimo_info = (info.seq, agora)
        fw_mudou = n.fw != info.fw
        n.fw = info.fw
        if fw_mudou and n.online:
            self._publicar_status(n)  # status retido passa a mostrar a versão (nova)

        no = id_topico(info.node)
        log.info("node %s INFO %s fw=%s%s", no, info.nome_evento, info.fw,
                 f" erro={info.nome_erro}" if info.evento == p.INFO_OTA_ERRO else "")
        self._publicar(f"node/{no}/info", {
            "node": no, "fw": info.fw, "evento": info.nome_evento,
            "erro": info.nome_erro if info.evento == p.INFO_OTA_ERRO else None,
            "ota_sha": info.sha.hex() if any(info.sha) else None,
            "rssi": rssi, "snr": snr, "ts": agora_iso()}, True)
        self._ota_andamento(info)

    def _ota_andamento(self, info: p.Info) -> None:
        o = self.otas.get(info.node)
        if o is not None and info.sha != o.sha256[:4]:
            o = None                  # INFO de outra OTA (ex.: anterior a esta)
        ev = info.evento
        if ev == p.INFO_OTA_ACEITA:
            if o and o.estado == "enviando":
                o.estado = "baixando"
                self._publicar_ota(o, "baixando")
        elif ev == p.INFO_OTA_ERRO:
            if o:
                self._fim_ota(o, "erro", erro=info.nome_erro)
        elif ev == p.INFO_OTA_NOVA:
            if o:
                self._fim_ota(o, "concluida", fw=info.fw)
        elif ev == p.INFO_OTA_VOLTOU:
            if o:
                self._fim_ota(o, "voltou", fw=info.fw)
            else:                     # voltou depois do prazo: avisa mesmo assim
                self._publicar(f"node/{id_topico(info.node)}/ota/estado", {
                    "id": None, "estado": "voltou", "fw": info.fw,
                    "sha256": info.sha.hex(), "ts": agora_iso()}, True)

    def ota(self, node: int, sha256: bytes, tamanho: int, arquivo: str,
            ota_id: object = None) -> None:
        """Manda o nó baixar a imagem (já liberada no servidor HTTP do Pi)."""
        o = self.otas.get(node)
        if o and o.estado == "baixando":
            self._publicar(f"node/{id_topico(node)}/ota/estado", {
                "id": ota_id, "estado": "recusada", "erro": "outra OTA em andamento",
                "arquivo": arquivo, "ts": agora_iso()}, False)
            return
        if node not in self.nos:
            log.warning("OTA para node %s, que ainda não foi ouvido", id_topico(node))
        o = self.otas[node] = OtaPendente(node, sha256, tamanho, arquivo, self._relogio())
        if ota_id is not None:
            o.ids.append(ota_id)
        self._publicar_ota(o, "enviando")
        self._enviar_ota(o)

    def _enviar_ota(self, o: OtaPendente) -> None:
        self._transmitir(p.montar_ota(o.node, self._seq_ota, o.tamanho, o.sha256))
        self._seq_ota = (self._seq_ota + 1) & 0xFFFF
        o.tentativas += 1
        o.enviado = self._relogio()
        log.info("OTA -> node %s %s (%d bytes, tentativa %d/%d)", id_topico(o.node),
                 o.arquivo, o.tamanho, o.tentativas, OTA_TENTATIVAS)

    def _publicar_ota(self, o: OtaPendente, estado: str, **extra) -> None:
        self._publicar(f"node/{id_topico(o.node)}/ota/estado", {
            "id": o.ids[-1] if o.ids else None, "estado": estado, "arquivo": o.arquivo,
            "sha256": o.sha256.hex(), "tamanho": o.tamanho, "tentativas": o.tentativas,
            **extra, "ts": agora_iso()}, True)

    def _fim_ota(self, o: OtaPendente, estado: str, **extra) -> None:
        del self.otas[o.node]
        log.info("OTA node %s: %s %s", id_topico(o.node), estado, extra or "")
        self._publicar_ota(o, estado, **extra)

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
            if agora - o.inicio > OTA_PRAZO_S:
                # Sem ACEITA: o nó não ouviu (ou o aviso se perdeu e ele também não voltou).
                self._fim_ota(o, "sem_resposta" if o.estado == "enviando"
                              else "sem_confirmacao")
            elif o.estado == "enviando" and o.tentativas < OTA_TENTATIVAS and \
                    agora - o.enviado >= OTA_INTERVALO_S:
                self._enviar_ota(o)
            # Esgotadas as tentativas, continua esperando: o INFO_OTA_ACEITA pode ter se
            # perdido e o nó estar baixando. O INFO_OTA_NOVA do boot fecha a OTA.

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
