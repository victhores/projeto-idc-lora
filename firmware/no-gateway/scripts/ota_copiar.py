# Script do PlatformIO (extra_scripts = post:scripts/ota_copiar.py no node e no gateway).
# Depois de gerar o firmware.bin, copia para ota/<custom_ota_nome>-<custom_fw_versao>.bin
# (ex.: node-1.0.1.bin, gateway-1.1.0.bin), que é o nome pedido ao servidor do Pi na
# atualização remota. Ver docs/ota-firmware.md
import os
import shutil

Import("env")  # noqa: F821  (fornecido pelo PlatformIO)


def copiar_para_ota(source, target, env):
    versao = env.GetProjectOption("custom_fw_versao")
    nome = env.GetProjectOption("custom_ota_nome", "node")
    pasta = os.path.join(env.subst("$PROJECT_DIR"), "ota")
    os.makedirs(pasta, exist_ok=True)
    destino = os.path.join(pasta, "%s-%s.bin" % (nome, versao))
    shutil.copyfile(target[0].get_abspath(), destino)
    print("[ota] %s pronto (copie para a pasta do servidor no Pi)" % destino)


env.AddPostAction("$BUILD_DIR/${PROGNAME}.bin", copiar_para_ota)  # noqa: F821
