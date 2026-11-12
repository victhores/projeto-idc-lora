# Mosquitto

Criar o arquivo de senhas antes de subir o broker (o arquivo `passwd` nao vai para o git):

```bash
docker run --rm -v "$PWD":/m eclipse-mosquitto:2 mosquitto_passwd -c -b /m/passwd bridge <senha>
docker run --rm -v "$PWD":/m eclipse-mosquitto:2 mosquitto_passwd -b /m/passwd nodered <senha>
docker run --rm -v "$PWD":/m eclipse-mosquitto:2 mosquitto_passwd -b /m/passwd dbwriter <senha>
```
