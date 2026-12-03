#!/usr/bin/env python3
"""Gera o esquematico KiCad da placa-base do no (hardware/pcb-node).

Estilo "por rotulos": cada componente fica no seu bloco e cada pino recebe um
toco de fio e um rotulo com o nome da rede (ou um simbolo de alimentacao).
A ligacao eletrica vem dos nomes das redes, como num netlist.

Uso:
    python3 gerar_esquematico.py            # escreve ../no-idc.kicad_sch
Depois de gerado, o arquivo .kicad_sch passa a ser a fonte: edite no KiCad.
Rode de novo so se quiser recomecar a partir da lista de redes abaixo.

Requer as bibliotecas oficiais de simbolos do KiCad (7 ou 8). Caminho padrao:
/usr/share/kicad/symbols, ou defina KICAD_SYMBOL_DIR.
"""
import math
import os
import sys
import uuid as _uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sexpr import Sym, dump, find, first, fmt, parse  # noqa: E402

SYMDIR = os.environ.get("KICAD_SYMBOL_DIR",
                        os.environ.get("KICAD8_SYMBOL_DIR", "/usr/share/kicad/symbols"))
LOCAL_LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "no-idc.kicad_sch")
PROJECT = "no-idc"
ROOT_UUID = "6f1c2a7e-3b7d-4c55-9a51-2f3d0c1b9e10"
# Fase 2 (saida 0-10 V e RS-485) fora da PCB caseira face simples da rev A: os simbolos
# continuam no esquematico, mas sem footprint na placa. True volta a colocar na placa.
FASE2_NA_PLACA = False
_ns = _uuid.UUID("0b8f3c52-6d0e-4a52-8d3a-9a3b1f4c7e21")


def uid(*key):
    """UUID estavel (mesma entrada gera o mesmo arquivo)."""
    return str(_uuid.uuid5(_ns, "/".join(str(k) for k in key)))


S = Sym
GRID = 1.27


def snap(v):
    return round(v / GRID) * GRID


# --------------------------------------------------------------------------
# Footprints (todos PTH, para soldar a mao)
FP = {
    "R": "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal",
    "C": "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm",
    "CP8": "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm",
    "CP5": "Capacitor_THT:CP_Radial_D5.0mm_P2.00mm",
    "DO35": "Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal",
    "DO41": "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
    "DO15": "Diode_THT:D_DO-15_P10.16mm_Horizontal",
    "DO201": "Diode_THT:D_DO-201AD_P15.24mm_Horizontal",
    "LED": "LED_THT:LED_D3.0mm",
    "TO92": "Package_TO_SOT_THT:TO-92_Inline_Wide",  # passo 2,54 mm: mais facil na PCB caseira
    "DIP4": "Package_DIP:DIP-4_W7.62mm",
    "DIP8": "Package_DIP:DIP-8_W7.62mm",
    "RELAY": "Relay_THT:Relay_SPDT_SANYOU_SRD_Series_Form_C",
    "SIP3": "Converter_DCDC:Converter_DCDC_TRACO_TSR-1_THT",
    "PTC": "Capacitor_THT:C_Disc_D7.5mm_W5.0mm_P5.00mm",
    "TB2": "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
    "TB3": "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-3-5.08_1x03_P5.08mm_Horizontal",
    "SOCK18": "Connector_PinSocket_2.54mm:PinSocket_1x18_P2.54mm_Vertical",
    "SOCK10": "Connector_PinSocket_2.54mm:PinSocket_1x10_P2.54mm_Vertical",
    "SOCK6": "Connector_PinSocket_2.54mm:PinSocket_1x06_P2.54mm_Vertical",
    "HDR2": "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
    "HDR3": "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
    "HDR8": "Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical",
    "HOLE": "MountingHole:MountingHole_3.2mm_M3",
}

POWER_NETS = {"GND": "power:GND", "+3V3": "power:+3V3", "+5V": "power:+5V", "+24V": "power:+24V"}

# --------------------------------------------------------------------------
# Lista de componentes: (bloco, ref, lib_id, valor, footprint, {pino: rede}, opcoes)
# Rede None = pino sem ligacao (recebe marcador "nao conectado").
PARTS = []


def part(block, ref, lib, value, fp, pins, unit=1, rot=0, dnp=False, note=None, cell=None):
    PARTS.append(dict(block=block, ref=ref, lib=lib, value=value, fp=FP.get(fp, fp),
                      pins=pins, unit=unit, rot=rot, dnp=dnp, note=note, cell=cell))


# ---- 1. Alimentacao 24 V -> 5 V ----------------------------------------
B = "1 - Alimentacao 24 V"
part(B, "J1", "Connector:Screw_Terminal_01x02", "ENTRADA 24V", "TB2", {"1": "VIN_RAW", "2": "GND"})
part(B, "F1", "Device:Polyfuse", "PTC 0,75A 60V (RXEF075)", "PTC", {"1": "VIN_RAW", "2": "VIN_F"})
part(B, "D1", "Diode:1N5822", "1N5822", "DO201", {"A": "VIN_F", "K": "+24V"})
part(B, "D2", "Device:D_TVS", "P6KE33CA", "DO15", {"1": "+24V", "2": "GND"})
part(B, "C1", "Device:C_Polarized", "100uF 50V", "CP8", {"1": "+24V", "2": "GND"})
part(B, "C2", "Device:C", "100nF", "C", {"1": "+24V", "2": "GND"})
part(B, "U1", "Regulator_Switching:TSR_1-2450", "K7805-1000R3 (ou TSR 1-2450)", "SIP3",
     {"Vin": "+24V", "GND": "GND", "Vout": "+5V"})
part(B, "C3", "Device:C_Polarized", "47uF 16V", "CP5", {"1": "+5V", "2": "GND"})
part(B, "C4", "Device:C", "100nF", "C", {"1": "+5V", "2": "GND"})
part(B, "D3", "Diode:1N5819", "1N5819", "DO41", {"A": "+5V", "K": "+5V_HELTEC"})
part(B, "R1", "Device:R", "2k2", "R", {"1": "+5V", "2": "LED_PWR"})
part(B, "D4", "Device:LED", "VERDE 3mm (energia)", "LED", {"A": "LED_PWR", "K": "GND"})
part(B, "J2", "Connector:Screw_Terminal_01x02", "SAIDA 24V AUX", "TB2", {"1": "+24V", "2": "GND"})
part(B, "R2", "Device:R", "100k 1%", "R", {"1": "+24V", "2": "VMON_24V"})
part(B, "R3", "Device:R", "10k 1%", "R", {"1": "VMON_24V", "2": "GND"})
part(B, "C5", "Device:C", "100nF", "C", {"1": "VMON_24V", "2": "GND"})
part("7 - Mecanica", "#FLG01", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "+24V"})
part("7 - Mecanica", "#FLG02", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "GND"})
part("7 - Mecanica", "#FLG04", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "+5V_HELTEC"})
part("7 - Mecanica", "#FLG06", "power:PWR_FLAG", "PWR_FLAG", "", {"1": "VIN_RAW"})

# ---- 2. Heltec WiFi LoRa 32 V3 + I2C + expansao ------------------------
B = "2 - Heltec V3, I2C e expansao"
# Pinos iguais a firmware/no-gateway/lib/protocolo/pinos.h (trocados em 02/12/2026 para a placa
# ter menos jumpers): DI1..DI4 = GPIO 4-7 (barra J3, de frente para os PC817), DO1/DO2 = GPIO 47/48 e
# I2C SCL/SDA = GPIO 34/33 (barra J2, de frente para os reles e o ADS). O ALERT do ADS fica sem ligar.
HELTEC_J2 = ["GND", "+5V_HELTEC", None, None, None, None, None, None, None, None,
             "I2C_SCL", "I2C_SDA", "DO1_CTL", "DO2_CTL", None, None, "RS485_RO", "RS485_DI"]
HELTEC_J2_NAMES = ["GND", "5V", "Ve", "Ve", "GPIO44/RX", "GPIO43/TX", "RST", "GPIO0/PRG",
                   "GPIO36/Vext", "GPIO35/LED", "GPIO34", "GPIO33", "GPIO47", "GPIO48",
                   "GPIO26", "GPIO21/OLED_RST", "GPIO20", "GPIO19"]
HELTEC_J3 = ["GND", "+3V3", "+3V3", None, "EXP_IO46", "EXP_IO45", "EXP_IO42", "EXP_IO41",
             "RS485_DE", "EXP_IO39", None, None, None, "EXP_IO3",
             "DI1_LOG", "DI2_LOG", "DI3_LOG", "DI4_LOG"]
HELTEC_J3_NAMES = ["GND", "3V3", "3V3", "GPIO37/ADC_Ctrl", "GPIO46", "GPIO45", "GPIO42",
                   "GPIO41", "GPIO40", "GPIO39", "GPIO38", "GPIO1/VBAT", "GPIO2", "GPIO3",
                   "GPIO4", "GPIO5", "GPIO6", "GPIO7"]
# Um simbolo so para o Heltec: pinos 1-18 = barra J2, 19-36 = barra J3 (lib/Heltec_LoRa32.kicad_sym).
# Na placa: display para cima e USB para a esquerda deixam a J3 em cima e a J2 embaixo (pinout oficial).
HELTEC_PINS = {str(i + 1): n for i, n in enumerate(HELTEC_J2)}
HELTEC_PINS.update({str(i + 19): n for i, n in enumerate(HELTEC_J3)})
part(B, "U2", "Heltec_LoRa32:Heltec_WiFi_LoRa32_V3", "Heltec WiFi LoRa 32 V3",
     "Heltec_LoRa32:Heltec_WiFi_LoRa32_V3", HELTEC_PINS)
part(B, "C6", "Device:C", "100nF", "C", {"1": "+3V3", "2": "GND"})
part(B, "C7", "Device:C_Polarized", "10uF 16V", "CP5", {"1": "+5V_HELTEC", "2": "GND"})
part(B, "R4", "Device:R", "4k7", "R", {"1": "+3V3", "2": "I2C_SDA"})
part(B, "R5", "Device:R", "4k7", "R", {"1": "+3V3", "2": "I2C_SCL"})
part(B, "J12", "Connector_Generic:Conn_01x08", "EXPANSAO", "HDR8",
     # Mesma ordem dos pinos na barra J3 do Heltec, para a trilha nao cruzar na PCB face simples
     {"1": "GND", "2": "+3V3", "3": "EXP_IO46", "4": "EXP_IO45", "5": "EXP_IO42",
      "6": "EXP_IO41", "7": "EXP_IO39", "8": "EXP_IO3"})

# ---- 3. Entradas digitais 24 V isoladas (4x) ---------------------------
B = "3 - Entradas digitais 24 V"
part(B, "J4", "Connector:Screw_Terminal_01x03", "DI1 DI2 COM", "TB3",
     {"1": "DI1_IN", "2": "DI2_IN", "3": "COM_DI"}, cell=(0, 0))
part(B, "J5", "Connector:Screw_Terminal_01x03", "DI3 DI4 COM", "TB3",
     {"1": "DI3_IN", "2": "DI4_IN", "3": "COM_DI"}, cell=(0, 2))
for i in range(1, 5):
    n = f"DI{i}"
    c = iter(range(1, 8))
    part(B, f"D{10 + i}", "Device:D_Zener", "1N4738A (8V2)", "DO41", {"K": f"{n}_IN", "A": f"{n}_Z"}, cell=(next(c), i - 1))
    part(B, f"R{10 + i}", "Device:R", "2k2", "R", {"1": f"{n}_Z", "2": f"{n}_R"}, cell=(next(c), i - 1))
    part(B, f"D{20 + i}", "Device:LED", "AMARELO 3mm", "LED", {"A": f"{n}_R", "K": f"{n}_LED"}, cell=(next(c), i - 1))
    part(B, f"U{10 + i}", "Isolator:PC817", "PC817", "DIP4",
         {"1": f"{n}_LED", "2": "COM_DI", "3": "GND", "4": f"{n}_LOG"}, cell=(next(c), i - 1))
    part(B, f"D{30 + i}", "Diode:1N4148", "1N4148", "DO35", {"A": "COM_DI", "K": f"{n}_R"}, cell=(next(c), i - 1))
    # Pull-up opcional: o firmware ja usa o pull-up interno do ESP32 (INPUT_PULLUP). Fora da placa
    # na rev A para a trilha de 3V3 nao cruzar as linhas das DIs na face simples.
    part(B, f"R{20 + i}", "Device:R", "10k", "R", {"1": "+3V3", "2": f"{n}_LOG"}, cell=(next(c), i - 1),
         dnp="pull-up interno")
    part(B, f"C{10 + i}", "Device:C", "10nF", "C", {"1": f"{n}_LOG", "2": "GND"}, cell=(next(c), i - 1))

# ---- 4. Saidas digitais a rele (2x) ------------------------------------
B = "4 - Saidas digitais (rele)"
for i in range(1, 3):
    n = f"DO{i}"
    part(B, f"R{30 + i}", "Device:R", "1k", "R", {"1": f"{n}_CTL", "2": f"{n}_B"})
    part(B, f"R{32 + i}", "Device:R", "10k", "R", {"1": f"{n}_CTL", "2": "GND"})
    part(B, f"Q{i}", "Transistor_BJT:BC337", "BC337", "TO92", {"C": f"{n}_COIL", "B": f"{n}_B", "E": "GND"})
    part(B, f"D{40 + i}", "Diode:1N4148", "1N4148", "DO35", {"A": f"{n}_COIL", "K": "+5V"})
    part(B, f"K{i}", "Relay:SANYOU_SRD_Form_C", "SRD-05VDC-SL-C", "RELAY",
         {"2": "+5V", "5": f"{n}_COIL", "1": f"{n}_COM", "3": f"{n}_NA", "4": f"{n}_NF"})
    part(B, f"R{34 + i}", "Device:R", "2k2", "R", {"1": "+5V", "2": f"{n}_LEDR"})
    part(B, f"D{42 + i}", "Device:LED", "VERMELHO 3mm", "LED", {"A": f"{n}_LEDR", "K": f"{n}_COIL"})
    # Jumper de modo: 1-2 = COM no +24V (saida PNP), 2-3 = COM no 0V (saida NPN),
    # sem jumper = contato seco. Jumper de 3 pinos evita curto entre 24 V e 0 V.
    part(B, f"JP{1 + i}", "Jumper:Jumper_3_Open", f"MODO {n}: 24V|COM|0V", "HDR3",
         {"1": "+24V", "2": f"{n}_COM", "3": "GND"})
    part(B, f"J{5 + i}", "Connector:Screw_Terminal_01x03", f"{n}: COM NA NF", "TB3",
         {"1": f"{n}_COM", "2": f"{n}_NA", "3": f"{n}_NF"})

# ---- 5. Entradas analogicas 0-10 V (2x) + ADS1115 ----------------------
B = "5 - Entradas analogicas 0-10 V"
part(B, "J8", "Connector:Screw_Terminal_01x03", "AI1 AI2 0V", "TB3",
     {"1": "AI1_IN", "2": "AI2_IN", "3": "GND"}, cell=(0, 0))
for i in range(1, 3):
    n = f"AI{i}"
    c = iter(range(1, 6))
    part(B, f"R{40 + i}", "Device:R", "22k 1%", "R", {"1": f"{n}_IN", "2": f"{n}_ADC"}, cell=(next(c), i - 1))
    part(B, f"R{42 + i}", "Device:R", "10k 1%", "R", {"1": f"{n}_ADC", "2": "GND"}, cell=(next(c), i - 1))
    part(B, f"C{20 + i}", "Device:C", "100nF", "C", {"1": f"{n}_ADC", "2": "GND"}, cell=(next(c), i - 1))
    part(B, f"D{50 + i}", "Diode:1N4148", "1N4148", "DO35", {"A": f"{n}_ADC", "K": "+3V3"}, cell=(next(c), i - 1))
    part(B, f"D{52 + i}", "Diode:1N4148", "1N4148", "DO35", {"A": "GND", "K": f"{n}_ADC"}, cell=(next(c), i - 1))
part(B, "J13", "Connector_Generic:Conn_01x10", "Modulo ADS1115", "SOCK10",
     {"1": "+3V3", "2": "GND", "3": "I2C_SCL", "4": "I2C_SDA", "5": "GND", "6": None,
      "7": "AI1_ADC", "8": "AI2_ADC", "9": "VMON_24V", "10": None},
     note=["VDD", "GND", "SCL", "SDA", "ADDR", "ALRT", "A0", "A1", "A2", "A3"], cell=(6, 0))

# ---- 6. Opcionais: saida analogica 0-10 V e RS-485 (nao montar no MVP) -
B = "6 - Opcionais (NAO MONTAR no MVP)"
part(B, "J14", "Connector_Generic:Conn_01x06", "Modulo MCP4725", "SOCK6",
     {"1": "+3V3", "2": "GND", "3": "I2C_SCL", "4": "I2C_SDA", "5": "GND", "6": "DAC_OUT"},
     dnp=True, note=["VCC", "GND", "SCL", "SDA", "A0", "OUT"])
part(B, "U20", "Amplifier_Operational:LM358", "LM358", "DIP8",
     {"3": "DAC_OUT", "2": "AO_FB", "1": "AO_AMP"}, unit=1, dnp=True)
part(B, "U20", "Amplifier_Operational:LM358", "LM358", "DIP8",
     {"5": "GND", "6": "AO_UNUSED", "7": "AO_UNUSED"}, unit=2, dnp=True)
part(B, "U20", "Amplifier_Operational:LM358", "LM358", "DIP8",
     {"8": "+24V", "4": "GND"}, unit=3, dnp=True)
part(B, "R50", "Device:R", "20k 1%", "R", {"1": "AO_AMP", "2": "AO_FB"}, dnp=True)
part(B, "R51", "Device:R", "10k 1%", "R", {"1": "AO_FB", "2": "GND"}, dnp=True)
part(B, "R52", "Device:R", "100R", "R", {"1": "AO_AMP", "2": "AO1_OUT"}, dnp=True)
part(B, "C30", "Device:C", "100nF", "C", {"1": "+24V", "2": "GND"}, dnp=True)
part(B, "J9", "Connector:Screw_Terminal_01x02", "AO1 0V", "TB2", {"1": "AO1_OUT", "2": "GND"}, dnp=True)
part(B, "U21", "Interface_UART:MAX3485", "MAX3485", "DIP8",
     {"RO": "RS485_RO", "~{RE}": "RS485_DE", "DE": "RS485_DE", "DI": "RS485_DI",
      "GND": "GND", "A": "RS485_A", "B": "RS485_B", "VCC": "+3V3"}, dnp=True)
part(B, "C31", "Device:C", "100nF", "C", {"1": "+3V3", "2": "GND"}, dnp=True)
part(B, "R53", "Device:R", "10k", "R", {"1": "+3V3", "2": "RS485_RO"}, dnp=True)
part(B, "R54", "Device:R", "120R", "R", {"1": "RS485_A", "2": "RS485_TERM"}, dnp=True)
part(B, "JP10", "Jumper:Jumper_2_Open", "TERMINACAO 120R", "HDR2", {"1": "RS485_TERM", "2": "RS485_B"}, dnp=True)
part(B, "J15", "Connector:Screw_Terminal_01x03", "RS485 A B 0V", "TB3",
     {"1": "RS485_A", "2": "RS485_B", "3": "GND"}, dnp=True)

# ---- Furos de fixacao ---------------------------------------------------
B = "7 - Mecanica"
for i in range(1, 5):
    part(B, f"H{i}", "Mechanical:MountingHole", "M3", "HOLE", {})

# Posicao de cada bloco na folha A2 (mm) e largura da coluna de componentes
BLOCKS = {
    "1 - Alimentacao 24 V": (20, 30, 4),
    "2 - Heltec V3, I2C e expansao": (215, 30, 4),
    "3 - Entradas digitais 24 V": (20, 175, 8),
    "4 - Saidas digitais (rele)": (420, 30, 3),
    "5 - Entradas analogicas 0-10 V": (20, 330, 7),
    "6 - Opcionais (NAO MONTAR no MVP)": (400, 246, 4),
    "7 - Mecanica": (215, 145, 10, 20.32, 20.32),
}
CELL_W, CELL_H = 46.99, 33.02

NOTES = [
    ("1 - Alimentacao 24 V", "24 V do CLP -> PTC -> diodo contra inversao -> TVS -> regulador chaveado 5 V (SIP-3)."
     "\nD3 impede que os 5 V da placa voltem para a USB do PC. R2/R3: monitor do 24 V no ADS1115 (A2)."),
    ("2 - Heltec V3, I2C e expansao", "Heltec encaixa em duas barras femeas 1x18 (U2). Pinos com X ficam livres."
     "\nSimbolo e footprint do Heltec em lib/ (Heltec_LoRa32). Barras a 22,86 mm. R4/R5 opcionais se o modulo ADS ja tiver pull-up."),
    ("3 - Entradas digitais 24 V", "Por canal: zener 8V2 + 2k2 + LED + PC817. Desligada abaixo de ~11 V, ligada com certeza acima de 15 V."
     "\nCorrente a 24 V ~5,7 mA. 1N4148 protege contra inversao. Logica invertida: entrada ativa = GPIO em 0."),
    ("4 - Saidas digitais (rele)", "BC337 aciona rele 5 V, 1N4148 de roda livre. Saida no borne NA (ou NF)."
     "\nJumper JP: 24V-COM = saida PNP (manda 24 V) | COM-0V = saida NPN (manda 0 V) | sem jumper = contato seco."
     "\nResistor de 10k segura a saida desligada durante o boot."),
    ("5 - Entradas analogicas 0-10 V", "Divisor 22k/10k: 10 V -> 3,125 V no ADS1115 (PGA +-4,096 V)."
     "\n1N4148 grampeiam em 3V3/GND. Calibrar 2 pontos no firmware para erro <= 1 %."),
    ("6 - Opcionais (NAO MONTAR no MVP)", "Fase 2: MCP4725 + LM358 (ganho 3) para saida 0-10 V; MAX3485 para Modbus RTU."
     "\nFootprints ficam na placa, componentes so se der tempo."),
]


# --------------------------------------------------------------------------
_libcache = {}


def load_lib(lib):
    if lib not in _libcache:
        path = os.path.join(LOCAL_LIB, lib + ".kicad_sym")   # bibliotecas do projeto (lib/)
        if not os.path.exists(path):
            path = os.path.join(SYMDIR, lib + ".kicad_sym")
        _libcache[lib] = parse(open(path, encoding="utf-8").read())
    return _libcache[lib]


def flat_symbol(lib_id):
    """Simbolo pronto para a secao lib_symbols (resolve 'extends')."""
    lib, name = lib_id.split(":")
    syms = {s[1]: s for s in find(load_lib(lib), "symbol")}
    s = syms[name]
    ext = first(s, "extends")
    if ext:
        parent = syms[ext[1]]
        child_props = {p[1]: p for p in find(s, "property")}
        out = [S("symbol"), lib_id]
        for x in parent[2:]:
            if isinstance(x, list) and x[0] == "property" and x[1] in child_props:
                out.append(child_props.pop(x[1]))
            elif isinstance(x, list) and x[0] == "symbol":
                sub = list(x)
                sub[1] = name + sub[1][len(ext[1]):]
                out.append(sub)
            else:
                out.append(x)
        for p in child_props.values():
            out.insert(len(out) - len(find(out, "symbol")), p)
        return out
    out = list(s)
    out[1] = lib_id
    return out


def sym_pins(flat, unit):
    """Lista (numero, nome, x, y, angulo) dos pinos de uma unidade."""
    name = flat[1].split(":")[1]
    pins = []
    for sub in find(flat, "symbol"):
        tail = sub[1][len(name) + 1:].split("_")
        u, conv = int(tail[0]), int(tail[1])
        if u not in (0, unit) or conv not in (0, 1):
            continue
        for p in find(sub, "pin"):
            at = first(p, "at")
            pins.append((first(p, "number")[1], first(p, "name")[1],
                         float(at[1]), float(at[2]), float(at[3])))
    return pins


def to_sheet(x, y, sx, sy, rot):
    """Coordenada do simbolo (y para cima) -> folha (y para baixo), com rotacao."""
    xs, ys = x, -y
    r = math.radians(rot)
    return (sx + xs * math.cos(r) + ys * math.sin(r),
            sy - xs * math.sin(r) + ys * math.cos(r))


def outward(angle, rot):
    """Angulo de tela (0=direita, 90=cima) para fora do corpo do simbolo."""
    return (angle + 180 + rot) % 360


def font(size=1.27, justify=None, hide=False):
    e = [S("effects"), [S("font"), [S("size"), size, size]]]
    if justify:
        e.append([S("justify")] + [S(j) for j in justify.split()])
    if hide:
        e.append(S("hide"))
    return e


def prop(key, val, x, y, ang=0, hide=False, justify=None, pid=None):
    p = [S("property"), key, val, [S("at"), x, y, ang]]
    p.append(font(justify=justify, hide=hide))
    return p


def wire(x1, y1, x2, y2, key):
    return [S("wire"), [S("pts"), [S("xy"), x1, y1], [S("xy"), x2, y2]],
            [S("stroke"), [S("width"), 0], [S("type"), S("default")]], [S("uuid"), uid("w", key)]]


def label(text, x, y, ang, key):
    just = "left" if ang in (0, 90) else "right"
    return [S("label"), text, [S("at"), x, y, ang], [S("fields_autoplaced")],
            font(justify=just), [S("uuid"), uid("l", key)]]


def main():
    lib_symbols = {}
    items = []
    used_power = 0

    for blk, (bx, by, *_r) in BLOCKS.items():
        items.append([S("text"), blk.upper(), [S("at"), bx, by - 12, 0],
                      [S("effects"), [S("font"), [S("size"), 3, 3], [S("thickness"), 0.6], S("bold")],
                       [S("justify"), S("left")]], [S("uuid"), uid("t", blk)]])
    for blk, txt in NOTES:
        bx, by = BLOCKS[blk][:2]
        items.append([S("text"), txt, [S("at"), bx, by - 7, 0],
                      [S("effects"), [S("font"), [S("size"), 1.5, 1.5]], [S("justify"), S("left")]],
                      [S("uuid"), uid("n", blk)]])

    occupied = {b: set() for b in BLOCKS}
    for p in PARTS:
        lib_id = p["lib"]
        if lib_id not in lib_symbols:
            lib_symbols[lib_id] = flat_symbol(lib_id)
        flat = lib_symbols[lib_id]
        bx, by, cols, cw, ch = (list(BLOCKS[p["block"]]) + [CELL_W, CELL_H])[:5]
        tall = len(sym_pins(flat, p["unit"])) > 8
        occ = occupied[p["block"]]
        if p["cell"]:
            col, row = p["cell"]
        else:
            k = 0
            while (k % cols, k // cols) in occ:
                k += 1
            col, row = k % cols, k // cols
        occ.add((col, row))
        if tall:  # conectores longos ocupam tres linhas da coluna
            occ.update({(col, row + 1), (col, row + 2)})
        sx = snap(bx + 18 + col * cw)
        sy = snap(by + 12 + row * ch)
        if tall:
            sy = snap(sy + len(sym_pins(flat, p["unit"])) * 1.27 - 2.54)
        rot = p["rot"]
        # componentes de 2 pinos verticais ficam deitados (rotulos na horizontal)
        pins = sym_pins(flat, p["unit"])
        if len(pins) == 2 and all(abs(pp[2]) < 0.01 for pp in pins):
            rot = 90
        key_ref = p["ref"] + "_" + str(p["unit"])

        is_power_flag = lib_id == "power:PWR_FLAG"
        fields = [
            prop("Reference", p["ref"], sx, sy - 7.62, hide=is_power_flag),
            prop("Value", p["value"], sx, (sy + 24.13) if lib_id.startswith("Heltec_LoRa32:")
                 else sy + 7.62 + (2.54 if tall else 0), hide=is_power_flag),
            prop("Footprint", p["fp"], sx, sy, hide=True),
            prop("Datasheet", "~", sx, sy, hide=True),
        ]
        if tall:
            n = len(pins)
            fields[0][3] = [S("at"), sx, snap(sy - n * 1.27 - 3.81), 0]
            fields[1][3] = [S("at"), sx, snap(sy + n * 1.27 + 3.81), 0]
            if lib_id.startswith("Heltec_LoRa32:"):   # simbolo grande: valor dentro do retangulo
                fields[1][3] = [S("at"), snap(sx - 7.62), snap(sy + 22.86), 0]
        sym = [S("symbol"), [S("lib_id"), lib_id], [S("at"), sx, sy, rot], [S("unit"), p["unit"]],
               [S("in_bom"), S("no") if is_power_flag else S("yes")], [S("on_board"), S("no") if (p["dnp"] and (p["dnp"] is not True or not FASE2_NA_PLACA)) else S("yes")],
               [S("dnp"), S("yes") if p["dnp"] else S("no")],
               [S("uuid"), uid("s", key_ref)]] + fields
        for num, _n, _x, _y, _a in pins:
            sym.append([S("pin"), num, [S("uuid"), uid("p", key_ref, num)]])
        sym.append([S("instances"), [S("project"), PROJECT,
                    [S("path"), "/" + ROOT_UUID, [S("reference"), p["ref"]], [S("unit"), p["unit"]]]]])
        items.append(sym)

        names = p.get("note")
        for idx, (num, pname, px, py, pa) in enumerate(pins):
            net = p["pins"].get(num, p["pins"].get(pname, "__missing__"))
            if net == "__missing__":
                raise SystemExit(f"{p['ref']}: pino {num}/{pname} sem rede definida")
            x, y = to_sheet(px, py, sx, sy, rot)
            x, y = round(x, 2), round(y, 2)
            d = outward(pa, rot)
            dx, dy = round(math.cos(math.radians(d))), -round(math.sin(math.radians(d)))
            k2 = (key_ref, num)
            if names and not is_power_flag:  # nome do pino do modulo, ao lado do corpo
                items.append([S("text"), names[idx], [S("at"), sx + 2.2, y, 0],
                              [S("effects"), [S("font"), [S("size"), 1, 1]], [S("justify"), S("left")]],
                              [S("uuid"), uid("nt", *k2)]])
            if net is None:
                items.append([S("no_connect"), [S("at"), x, y], [S("uuid"), uid("nc", *k2)]])
                continue
            stub = 2.54
            ex, ey = round(x + dx * stub, 2), round(y + dy * stub, 2)
            items.append(wire(x, y, ex, ey, k2))
            if net in POWER_NETS and not is_power_flag:
                plib = POWER_NETS[net]
                if plib not in lib_symbols:
                    lib_symbols[plib] = flat_symbol(plib)
                used_power += 1
                body = 270 if net == "GND" else 90  # direcao do desenho do simbolo
                prot = (d - body) % 360
                pref = "#PWR%03d" % used_power
                items.append([S("symbol"), [S("lib_id"), plib], [S("at"), ex, ey, prot], [S("unit"), 1],
                              [S("in_bom"), S("yes")], [S("on_board"), S("yes")], [S("dnp"), S("no")],
                              [S("uuid"), uid("ps", *k2)],
                              prop("Reference", pref, ex, ey, hide=True),
                              prop("Value", net, ex + dx * 4, ey + dy * 4, justify=None),
                              prop("Footprint", "", ex, ey, hide=True),
                              prop("Datasheet", "", ex, ey, hide=True),
                              [S("pin"), "1", [S("uuid"), uid("pp", *k2)]],
                              [S("instances"), [S("project"), PROJECT,
                               [S("path"), "/" + ROOT_UUID, [S("reference"), pref], [S("unit"), 1]]]]])
            else:
                ang = int(d)
                items.append(label(net, ex, ey, ang, k2))

    doc = [S("kicad_sch"), [S("version"), S("20230121")], [S("generator"), S("eeschema")],
           [S("uuid"), ROOT_UUID], [S("paper"), "A2"],
           [S("title_block"), [S("title"), "No IdC - placa-base para Heltec WiFi LoRa 32 V3"],
            [S("date"), "2026-10-26"], [S("rev"), "A"],
            [S("company"), "Projeto Final IdC"],
            [S("comment"), 1, "24 V | 4 DI isoladas | 2 DO rele | 2 AI 0-10 V | opcionais AO e RS-485"],
            [S("comment"), 2, "Gerado por tools/gerar_esquematico.py - revisar no KiCad 8 (ERC)"]],
           [S("lib_symbols")] + list(lib_symbols.values())]
    doc += items
    doc.append([S("sheet_instances"), [S("path"), "/", [S("page"), "1"]]])
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(dump(doc) + "\n")
    print("escrito", os.path.normpath(OUT), "-", len(PARTS), "componentes")


def write_bom(path):
    """BOM agrupada por valor + footprint (CSV)."""
    import csv
    groups = {}
    for p in PARTS:
        if p["ref"].startswith("#") or (p["unit"] != 1 and p["lib"] == "Amplifier_Operational:LM358"):
            continue
        k = (p["value"], p["fp"], p["dnp"])
        groups.setdefault(k, []).append(p["ref"])

    def refkey(r):
        head = r.rstrip("0123456789")
        return head, int(r[len(head):] or 0)
    rows = sorted(groups.items(), key=lambda kv: (bool(kv[0][2]), refkey(kv[1][0])))
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Qtd", "Referencias", "Valor", "Footprint", "Montar"])
        for (value, fp, dnp), refs in rows:
            refs = sorted(refs, key=refkey)
            w.writerow([len(refs), " ".join(refs), value, fp.split(":")[-1], ("NAO (fase 2)" if dnp is True else f"NAO ({dnp})") if dnp else "sim"])
    print("escrito", os.path.normpath(path))


if __name__ == "__main__":
    main()
    write_bom(os.path.join(os.path.dirname(OUT), "bom.csv"))
