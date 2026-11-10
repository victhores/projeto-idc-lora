-- Cadastro de exemplo (o mesmo do antigo cloud/node-red/tags.json).
-- O no 03 ganha os canais padrao pelo gatilho e depois recebe nomes e escala proprios.

INSERT INTO gateway (id, descricao) VALUES ('gw1', 'Gateway do laboratório');

INSERT INTO no (gateway_id, id, nome, descricao)
VALUES ('gw1', '03', 'Bancada 1', 'Nó de teste na bancada do laboratório');

UPDATE canal SET nome = 'Motor ligado'   WHERE gateway_id = 'gw1' AND no_id = '03' AND canal = 'di0';
UPDATE canal SET nome = 'Porta aberta'   WHERE gateway_id = 'gw1' AND no_id = '03' AND canal = 'di1';
UPDATE canal SET nome = 'Sinaleiro'      WHERE gateway_id = 'gw1' AND no_id = '03' AND canal = 'do0';
UPDATE canal SET nome = 'Nível do tanque', unidade = '%', mv_min = 0, mv_max = 10000, eng_min = 0, eng_max = 100
WHERE gateway_id = 'gw1' AND no_id = '03' AND canal = 'ai0';
