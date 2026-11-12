import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Relogio:
    """Relógio manual: os testes avançam o tempo sem esperar."""

    def __init__(self, t: float = 1000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def avancar(self, s: float) -> None:
        self.t += s
