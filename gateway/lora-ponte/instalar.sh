#!/usr/bin/env bash
# Instala (ou atualiza) o lora-ponte no Raspberry Pi. Rodar a partir desta pasta:
#   sudo ./instalar.sh
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Rode com sudo: sudo ./instalar.sh" >&2
  exit 1
fi

AQUI="$(cd "$(dirname "$0")" && pwd)"
DESTINO=/opt/lora-ponte

echo "== pacotes do sistema"
apt-get install -y python3-venv >/dev/null

echo "== usuário de serviço lora-ponte"
id lora-ponte >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin lora-ponte
getent group gpio >/dev/null || groupadd --system gpio
usermod -aG dialout,gpio lora-ponte

echo "== pasta dos firmwares para OTA (/var/lib/lora-ponte/firmware)"
install -d -m 775 -o lora-ponte -g lora-ponte /var/lib/lora-ponte /var/lib/lora-ponte/firmware

echo "== código em $DESTINO"
mkdir -p "$DESTINO"
rm -rf "$DESTINO/lora_ponte"
cp -r "$AQUI/lora_ponte" "$AQUI/requirements.txt" "$DESTINO/"
[[ -d "$DESTINO/venv" ]] || python3 -m venv "$DESTINO/venv"
"$DESTINO/venv/bin/pip" install --quiet --upgrade pip
"$DESTINO/venv/bin/pip" install --quiet -r "$DESTINO/requirements.txt"

if [[ ! -f /etc/lora-ponte.env ]]; then
  echo "== configuração inicial em /etc/lora-ponte.env (edite a senha do MQTT!)"
  install -m 640 -g lora-ponte "$AQUI/lora-ponte.env.example" /etc/lora-ponte.env
else
  echo "== /etc/lora-ponte.env já existe: mantido"
fi

echo "== serviço systemd"
install -m 644 "$AQUI/systemd/lora-ponte.service" /etc/systemd/system/lora-ponte.service
systemctl daemon-reload
systemctl enable lora-ponte >/dev/null
systemctl restart lora-ponte

echo
echo "Pronto. Ver o log: journalctl -u lora-ponte -f"
