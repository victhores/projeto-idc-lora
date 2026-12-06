# Mosquitto

Criar o arquivo de senhas antes de subir o broker (o arquivo `passwd` não vai para o git). Rode dentro
desta pasta (`gateway/mosquitto`); o `-c` do primeiro comando cria o arquivo do zero:

```bash
docker run --rm -v "$PWD":/m eclipse-mosquitto:2 mosquitto_passwd -c -b /m/passwd bridge <senha>
docker run --rm -v "$PWD":/m eclipse-mosquitto:2 mosquitto_passwd -b /m/passwd nodered <senha>
docker run --rm -v "$PWD":/m eclipse-mosquitto:2 mosquitto_passwd -b /m/passwd dbwriter <senha>
```

Usuários: `bridge` (lora-ponte), `nodered` (Node-RED, páginas Ao vivo e Firmware) e `dbwriter`
(db-writer, `DB_WRITER_MQTT_*` do `gateway/.env`). Depois de mudar o `passwd`:
`docker compose restart mosquitto`.
