# Entrega: documentação em PDF e pacote para o professor

| Arquivo | O que é |
| --- | --- |
| `documentacao-projeto-idc-lora.pdf` | Toda a documentação do repositório num PDF só: capa (com o link do repositório), sumário com páginas, os `.md` em ordem de leitura, os diagramas desenhados e, em anexo, o esquemático da placa, a montagem com jumpers e a apresentação do banco |
| `documentacao-projeto-idc-lora.zip` | Gerado na hora (fora do git): o PDF e todos os `.md` do último commit, na mesma estrutura de pastas do repositório. É o que se entrega ao professor |
| `gerar_pdf.py` | Gera os dois arquivos acima |

O código, os flows e o projeto da placa ficam no repositório:
<https://github.com/victhores/projeto-idc-lora> (privado).

## Gerar de novo

Depois de mudar qualquer `.md`, faça o commit e rode na raiz do repositório:

```bash
pip install markdown-it-py pygments pypdf      # uma vez
python entrega/gerar_pdf.py --zip
```

Precisa do Google Chrome (ou Edge) instalado e de internet (os diagramas usam o Mermaid do jsDelivr). Se o
Chrome estiver em outro lugar, defina a variável `CHROME` com o caminho do executável. O sumário é numerado
automaticamente; o rodapé da capa mostra o commit usado.

- **Documento novo:** acrescente o caminho e o título na lista `CAPITULOS` de `gerar_pdf.py`.
- **PDF novo em anexo** (ex.: fotos da placa montada): acrescente em `ANEXOS`.
- **Links entre documentos** viram links dentro do PDF; caminhos de código aparecem como texto (estão no
  repositório).
- Os `.md` do `.zip` saem do **último commit**: mudanças sem commit não entram.
