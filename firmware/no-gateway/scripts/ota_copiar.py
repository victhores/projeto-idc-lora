# Script do PlatformIO (extra_scripts = post:scripts/ota_copiar.py no env:node).
# Depois de gerar o firmware.bin, copia para ota/node-<custom_fw_versao>.bin, que é o nome
# que o nó pede ao servidor do Pi na atualização remota. Ver docs/ota-firmware.md
import os
import shutil

Import("env")  # noqa: F821  (fornecido pelo PlatformIO)


def copiar_para_ota(source, target, env):
    versao = env.GetProjectOption("custom_fw_versao")
    pasta = os.path.join(env.subst("$PROJECT_DIR"), "ota")
    os.makedirs(pasta, exist_ok=True)
    destino = os.path.join(pasta, "node-%s.bin" % versao)
    shutil.copyfile(target[0].get_abspath(), destino)
    print("[ota] %s pronto (copie para a pasta do servidor no Pi)" % destino)


env.AddPostAction("$BUILD_DIR/${PROGNAME}.bin", copiar_para_ota)  # noqa: F821
