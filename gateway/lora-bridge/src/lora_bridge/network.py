"""Estado da rede: cadastro de nos, descarte de duplicados e deteccao de offline."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

OFFLINE_AFTER_PERIODS = 3  # RF09


@dataclass
class NodeState:
    addr: int
    period_s: float = 10.0
    last_seen: float = 0.0
    last_seq: int | None = None
    online: bool = False
    rssi: int | None = None
    snr: float | None = None
    rx_count: int = 0
    dup_count: int = 0


@dataclass
class Network:
    nodes: dict[int, NodeState] = field(default_factory=dict)

    def on_packet(self, addr: int, seq: int, rssi: int, snr: float, now: float | None = None) -> tuple[bool, bool]:
        """Registra um pacote. Retorna (eh_duplicado, voltou_online)."""
        now = time.monotonic() if now is None else now
        node = self.nodes.setdefault(addr, NodeState(addr=addr))
        if node.last_seq == seq and now - node.last_seen < node.period_s:
            node.dup_count += 1
            return True, False
        came_online = not node.online
        node.last_seq = seq
        node.last_seen = now
        node.online = True
        node.rssi = rssi
        node.snr = snr
        node.rx_count += 1
        return False, came_online

    def check_offline(self, now: float | None = None) -> list[NodeState]:
        """Marca como offline os nos sem mensagem ha 3 periodos. Retorna os que cairam agora."""
        now = time.monotonic() if now is None else now
        dropped = []
        for node in self.nodes.values():
            if node.online and now - node.last_seen > OFFLINE_AFTER_PERIODS * node.period_s:
                node.online = False
                dropped.append(node)
        return dropped
