from lora_ponte import quadro


def test_crc_vetor_padrao():
    assert quadro.crc16(b"123456789") == 0x29B1


def test_montar_e_abrir():
    linha = quadro.montar("TX", 7, "42AB")
    assert linha.startswith(b"$TX,7,42AB*") and linha.endswith(b"\n")
    assert quadro.abrir(linha) == ["TX", "7", "42AB"]
    assert quadro.abrir(linha.rstrip(b"\n") + b"\r\n") == ["TX", "7", "42AB"]


def test_rejeita_crc_errado_e_lixo():
    linha = bytearray(quadro.montar("RX", 1, -60, 9, "4201"))
    linha[4] ^= 0x01                                  # um bit trocado (mau contato)
    assert quadro.abrir(bytes(linha)) is None
    assert quadro.abrir(b"# debug qualquer") is None
    assert quadro.abrir(b"ESP-ROM:esp32s3-20210327") is None
    assert quadro.abrir(b"$HB,1*ZZZZ") is None
    assert quadro.abrir(b"") is None
