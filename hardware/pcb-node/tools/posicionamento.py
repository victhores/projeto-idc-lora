# Posicao de cada componente na placa-base (usado por gerar_pcb.py).
# ref -> (x, y, rotacao em graus), em mm, origem no canto superior esquerdo da placa (125 x 95).
P = {}
def p(ref, x, y, r=0): P[ref] = (x, y, r)
# ---- Heltec (USB na borda esquerda) ----
# Heltec WiFi LoRa 32 V3 com o display para cima e o USB para a esquerda (pinout oficial):
# barra J3 (GND, 3V3, expansao, DIs) em cima, y=11; barra J2 (GND, 5V, I2C, DOs) embaixo, y=33,86.
# A origem do footprint e o pad 1 (J2-1, ponta do USB).
p('U2', 6, 33.86, 0)
p('D3', 19.16, 40, 180)      # 1N5819: A em x=9, K em x=19.16, perto do 5V da J2
p('C7', 24, 40)
p('R5', 24, 22); p('R4', 24, 26); p('C6', 10, 30)   # embaixo do Heltec (componentes baixos); pull-ups do I2C
p('J12', 6, 4.2, 90)         # expansao, mesma ordem da barra J3 (logo acima dela)
# ---- Alimentacao (canto inferior esquerdo) ----
p('J1', 5.5, 50, 270); p('J2', 5.5, 74, 270)
p('F1', 14, 45)
p('D1', 30, 51, 180)
p('D2', 14, 56.5)
p('C1', 16, 63)
p('U1', 16, 74)
p('C2', 28, 64); p('C3', 28, 69); p('C4', 28, 74)
p('R1', 12, 85); p('D4', 22, 85)
# ---- ADS1115 + entradas analogicas ----
p('J13', 26.32, 45, 90)              # SCL/SDA do soquete logo abaixo dos GPIO 34/33 da J2
p('J8', 50, 89, 0)                   # AI1 x=50, AI2 x=55,08, 0V x=60,16
p('R41', 50, 80, 90); p('R42', 55.08, 80, 90)          # 22k em pe, entrada embaixo
for i, ref in enumerate(['R43', 'C21', 'D53']):        # canal 1 a esquerda
    p(ref, 46.5 - 3.5 * i, 72.38, 270)
p('D51', 36, 66)                                        # grampo 3V3 do canal 1
p('D52', 46, 61)                                        # grampo 3V3 do canal 2 (passa por cima da AI1)
for i, ref in enumerate(['R44', 'C22', 'D54']):        # canal 2 a direita
    p(ref, 58.5 + 3.4 * i, 72.38, 270)
p('R2', 58.5, 50); p('R3', 58.5, 54); p('C5', 58.5, 58)  # monitor 24 V, embaixo do modulo
# ---- Entradas digitais (canto superior direito) ----
# Pull-ups R21-R24 fora da placa (pull-up interno). GND da logica chega por uma trilha vertical
# em x=82,5, entre os pinos 3/4 dos PC817 e a barreira de isolacao.
rows = {1: 34, 2: 25, 3: 15, 4: 6}
for i, y0 in rows.items():
    p(f'C{10+i}', 77.5, y0 + 3.2)         # 10 nF: pad 1 (DI) em 77,5, pad 2 (GND) em 82,5
    p(f'U{10+i}', 88, y0, 180)            # PC817: 3/4 em x=80.38 (logica), 1/2 em x=88 (campo)
    p(f'D{20+i}', 91, y0)                 # LED amarelo
    p(f'R{10+i}', 104.5, y0, 180)         # 2k2
    p(f'D{30+i}', 91, y0 - 3.6)           # 1N4148 antiparalelo (K em 91)
    p(f'D{10+i}', 112, y0 - 3.6, 180)     # zener 8V2 (K em 112)
p('J5', 119.5, 21, 90)   # COM, DI4, DI3 (de cima para baixo)
p('J4', 119.5, 38, 90)   # COM, DI2, DI1
# ---- Reles ----
for i, dy in ((1, 0), (2, 24)):
    p(f'K{i}', 92, 54 + dy)
    p(f'Q{i}', 80, 58 + dy)
    p(f'R{30+i}', 70, 62 + dy)
    p(f'R{32+i}', 70, 65.5 + dy)
    p(f'D{40+i}', 88, 58 + dy, 90)
    p(f'D{42+i}', 82, 50 + dy)
    p(f'R{34+i}', 70, 50 + dy)
    p(f'JP{1+i}', 106.5, 65 + dy, 90)
p('J6', 119.5, 60.5, 90)
p('J7', 119.5, 83.5, 90)
# ---- Furos M3 ----
p('H1', 4, 91); p('H2', 121, 91); p('H3', 121, 4); p('H4', 60, 4)
