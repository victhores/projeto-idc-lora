import pytest

from lora_ponte import protocolo as p


def test_tamanhos_iguais_ao_firmware():
    assert (p.TAM_STATUS, p.TAM_COMANDO, p.TAM_ACK) == (16, 11, 9)


def test_status_ida_e_volta():
    st = p.Status(0x1A2B, 513, p.MOT_MUDANCA_DI, 0b0101, 0b10, [4950, None])
    dados = p.montar_status(st)
    assert dados[0] == p.NET_ID and dados[1] == p.PROTO_VERSAO
    assert p.decodificar_status(dados) == st
    assert st.lista_di() == [1, 0, 1, 0] and st.lista_do() == [0, 1]


@pytest.mark.parametrize("pos", [0, 1, 2, 7, 15])
def test_status_corrompido(pos):
    dados = bytearray(p.montar_status(p.Status(1, 2, 0, 0, 0, [0, 0])))
    dados[pos] ^= 0x10
    with pytest.raises(p.PacoteInvalido):
        p.decodificar_status(bytes(dados))


def test_comando_e_ack():
    assert p.decodificar_comando(p.montar_comando(0x1234, 9, 0b11, 0b01)) == (0x1234, 9, 3, 1)
    assert p.decodificar_ack(p.montar_ack(0x1234, 77)) == (0x1234, 77)
