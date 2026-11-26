# Posicao de cada componente na placa-base (usado por gerar_pcb.py).
# ref -> (x, y, rotacao em graus), em mm, origem no canto superior esquerdo da placa (125 x 95).
P = {}
def p(ref, x, y, r=0): P[ref] = (x, y, r)
# ---- Heltec (USB na borda esquerda) ----
p('J10', 6, 11, 90)          # barra J2 do Heltec (GND, 5V, ..., DIs)
p('J11', 6, 33.86, 90)       # barra J3 do Heltec (GND, 3V3, I2C, DOs)
p('D3', 19.16, 7, 180)       # 1N5819: A em x=9, K em x=19.16
p('C7', 23, 6)
p('R5', 10, 22); p('R4', 10, 26); p('C6', 10, 30)   # embaixo do Heltec (componentes baixos)
p('J12', 6, 40, 90)          # expansao, mesma ordem da barra J3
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
p('J13', 36, 45, 90)
p('R2', 38, 52); p('R3', 38, 56); p('C5', 48, 56)   # embaixo do modulo ADS (baixos)
p('J8', 40, 89, 0)
for i, (ref) in enumerate(['R41', 'R43', 'C21', 'D51', 'D53']):
    p(ref, 36 + 3.5 * i, 80, 90)
for i, (ref) in enumerate(['R42', 'R44', 'C22', 'D52', 'D54']):
    p(ref, 53.5 + 3.5 * i, 80, 90)
# ---- Entradas digitais (canto superior direito) ----
rows = {1: 35, 2: 27, 3: 17, 4: 9}
for i, y0 in rows.items():
    p(f'R{20+i}', 66, y0)                 # pull-up 10k
    p(f'C{10+i}', 70, y0 - 3.4)           # 10 nF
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
