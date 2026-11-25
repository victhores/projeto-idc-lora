-- Cadastro de exemplo (o mesmo do antigo cloud/node-red/tags.json), no no 1111:
-- o primeiro no virtual do simulador do lora-ponte. Com placas reais, use o nodeId da tela do no.
-- O no ganha os canais padrao pelo gatilho e depois recebe nomes e escala proprios.
-- Ele entra como 'pendente', como qualquer no: para ver os dados do simulador, aprove o 1111
-- na tela "Aprovação de nós" do dashboard.

INSERT INTO gateway (id, descricao) VALUES ('gw1', 'Gateway do laboratório');

INSERT INTO no (gateway_id, id, nome, descricao)
VALUES ('gw1', '1111', 'Bancada 1', 'Nó de teste na bancada do laboratório');

UPDATE canal SET nome = 'Motor ligado'   WHERE gateway_id = 'gw1' AND no_id = '1111' AND canal = 'di1';
UPDATE canal SET nome = 'Porta aberta'   WHERE gateway_id = 'gw1' AND no_id = '1111' AND canal = 'di2';
UPDATE canal SET nome = 'Sinaleiro'      WHERE gateway_id = 'gw1' AND no_id = '1111' AND canal = 'do1';
UPDATE canal SET nome = 'Nível do tanque', unidade = '%', mv_min = 0, mv_max = 10000, eng_min = 0, eng_max = 100
WHERE gateway_id = 'gw1' AND no_id = '1111' AND canal = 'ai1';
