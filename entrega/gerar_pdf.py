"""Gera a documentação do projeto em PDF (um arquivo só) e o .zip da entrega (só os .md + o PDF).

Junta os .md do repositório na ordem de CAPITULOS, com capa e sumário, desenha os diagramas Mermaid,
transforma os links entre documentos em links dentro do PDF e anexa os PDFs da placa e do banco.

Precisa de: Python 3.10+, `pip install markdown-it-py pygments pypdf`, Google Chrome (ou Edge) e
internet (o Mermaid vem do jsDelivr). Rodar da raiz do repositório:

    python entrega/gerar_pdf.py          # gera entrega/documentacao-projeto-idc-lora.pdf
    python entrega/gerar_pdf.py --zip    # e também entrega/documentacao-projeto-idc-lora.zip (os .md do último commit + PDF)

Para incluir um documento novo, acrescente o caminho em CAPITULOS.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound
from pypdf import PdfReader, PdfWriter

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "entrega" / "documentacao-projeto-idc-lora.pdf"
ZIP = RAIZ / "entrega" / "documentacao-projeto-idc-lora.zip"

# (título da parte, [(arquivo .md, título no sumário)])
CAPITULOS = [
    ("Visão geral", [
        ("README.md", "O projeto e o repositório"),
        ("docs/requisitos.md", "Requisitos e situação de cada um"),
        ("docs/arquitetura.md", "Arquitetura"),
        ("docs/decisoes-tecnicas.md", "Decisões técnicas"),
    ]),
    ("Reprodução", [
        ("docs/reproducao.md", "Como reproduzir o projeto do zero"),
    ]),
    ("Hardware do nó", [
        ("hardware/README.md", "Hardware: visão geral"),
        ("hardware/calculos/README.md", "Memória de cálculo da placa-base"),
        ("hardware/pcb-node/README.md", "Placa-base do nó (rev A)"),
        ("hardware/enclosure/README.md", "Caixa impressa em 3D"),
    ]),
    ("Firmware e rádio", [
        ("firmware/no-gateway/README.md", "Firmware do nó e do modem"),
        ("docs/protocolo-lora.md", "Protocolo LoRa"),
        ("docs/enlace-modem-pi.md", "Enlace modem ↔ Raspberry Pi"),
        ("docs/ota.md", "Atualização remota (OTA)"),
    ]),
    ("Gateway no Raspberry Pi", [
        ("docs/gateway-raspberry-pi.md", "Guia do gateway"),
        ("gateway/lora-ponte/README.md", "Serviço lora-ponte"),
        ("gateway/mosquitto/README.md", "Mosquitto (MQTT)"),
        ("docs/topicos-mqtt.md", "Tópicos MQTT"),
    ]),
    ("Banco de dados", [
        ("docs/banco-de-dados.md", "Banco de dados"),
        ("docs/guia-banco-de-dados.md", "Guia do banco de dados"),
    ]),
    ("Painel", [
        ("docs/guia-dashboard.md", "Guia do dashboard"),
    ]),
    ("Testes e validação", [
        ("docs/testes/README.md", "Testes de validação (V01–V13)"),
        (".github/pull_request_template.md", "Modelo de pull request (como cada mudança é testada)"),
    ]),
    ("Apêndice A — Histórico", [
        ("docs/historico/README.md", "Documentos históricos"),
        ("docs/historico/guia-firmware-no.md", "Guia antigo do firmware do nó"),
        ("docs/historico/guia-firmware-gateway.md", "Guia antigo do firmware do gateway"),
        ("docs/historico/comparacao-firmware-funcional.md", "Comparação firmware × requisitos (antiga)"),
    ]),
]

# PDFs anexados no fim, depois de uma página de apresentação
ANEXOS = [
    ("Apêndice B — Esquemático da placa-base (rev A)", "hardware/pcb-node/no-idc.pdf",
     "Esquemático completo exportado do KiCad (folha grande: use o zoom do leitor de PDF)."),
    ("Apêndice C — Montagem e jumpers da placa-base", "hardware/fabricacao/rev-a/no-idc-montagem-e-jumpers.pdf",
     "Vista de cima com a posição dos componentes e os 8 jumpers. Os PDFs de transferência térmica "
     "(1:1) ficam em hardware/fabricacao/rev-a/ e devem ser impressos do arquivo original, sem escala."),
    ("Apêndice D — Apresentação do banco de dados", "docs/apresentacao/banco-de-dados-lucas.pdf",
     "Slides usados na apresentação da parte de banco de dados."),
]

EQUIPE = [
    ("Victor", "Hardware, PCI e firmware do nó e do gateway"),
    ("Fábio", "Gateway no Raspberry Pi"),
    ("Bruno", "Nuvem e interface (Node-RED)"),
    ("Lucas", "Banco de dados e histórico"),
]

MERMAID = "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"


# ---------------------------------------------------------------- âncoras e links

def slug(texto: str) -> str:
    """Âncora no estilo do GitHub: minúsculas, sem pontuação, espaços viram hífens."""
    texto = texto.strip().lower()
    texto = re.sub(r"[^\w\- ]", "", texto)
    return texto.replace(" ", "-")


def chave(titulo: str) -> str:
    """Título comparável com o do marcador do PDF (o Chrome às vezes perde espaços nas quebras de linha)."""
    return re.sub(r"\s+", "", titulo)


def id_doc(caminho: str) -> str:
    return "doc-" + re.sub(r"[^a-z0-9]+", "-", caminho.lower()).strip("-")


def texto_inline(token) -> str:
    return "".join(c.content for c in (token.children or []) if c.type in ("text", "code_inline"))


class Conversor:
    def __init__(self) -> None:
        self.md = MarkdownIt("commonmark", {"html": True, "typographer": False}).enable(["table", "strikethrough"])
        self.md.renderer.rules["fence"] = self._fence
        self.docs = {c: id_doc(c) for _, caps in CAPITULOS for c, _ in caps}
        self.avisos: list[str] = []

    def _fence(self, tokens, idx, options, env):
        tok = tokens[idx]
        lang = (tok.info or "").strip().split(" ")[0]
        if lang == "mermaid":
            return f'<pre class="mermaid">{html.escape(tok.content)}</pre>\n'
        try:
            lexer = get_lexer_by_name(lang) if lang else None
        except ClassNotFound:
            lexer = None
        if lexer is None:
            return f'<pre class="code"><code>{html.escape(tok.content)}</code></pre>\n'
        return highlight(tok.content, lexer, HtmlFormatter(nowrap=False, cssclass="code"))

    def converter(self, caminho: str, numero: str, titulo_sumario: str) -> tuple[str, list[str]]:
        fonte = (RAIZ / caminho).read_text(encoding="utf-8")
        doc = self.docs[caminho]
        tokens = self.md.parse(fonte)
        usados: dict[str, int] = {}
        primeiro_h1 = True
        for i, tok in enumerate(tokens):
            if tok.type == "heading_open":
                texto = texto_inline(tokens[i + 1])
                base = slug(texto)
                n = usados.get(base, 0)
                usados[base] = n + 1
                ancora = base if n == 0 else f"{base}-{n}"
                tok.attrSet("id", f"{doc}--{ancora}")
                nivel = int(tok.tag[1])
                if nivel == 1 and primeiro_h1:
                    primeiro_h1 = False
                    tok.attrSet("class", "titulo-doc")
                    tokens[i + 1].children = [_texto(tokens[i + 1], f"{numero}. {titulo_sumario}")]
                # o título do documento vira h2 (a parte é o h1); o resto desce um nível
                nova = min(nivel + 1, 6)
                tok.tag = f"h{nova}"
                tokens[i + 2].tag = f"h{nova}"
            if tok.type == "inline":
                for filho in tok.children or []:
                    if filho.type == "link_open":
                        self._link(filho, caminho)
                    elif filho.type == "image":
                        src = filho.attrGet("src") or ""
                        if not re.match(r"^[a-z]+:", src):
                            filho.attrSet("src", (RAIZ / caminho).parent.joinpath(src).resolve().as_uri())
        corpo = self.md.renderer.render(tokens, self.md.options, {})
        if primeiro_h1:  # documento sem título próprio (ex.: modelo de PR)
            corpo = f'<h2 class="titulo-doc">{numero}. {html.escape(titulo_sumario)}</h2>' + corpo
        origem = f'<p class="origem">Arquivo no repositório: <code>{caminho}</code></p>'
        corpo = corpo.replace("</h2>", "</h2>" + origem, 1)
        return f'<section class="doc" id="{doc}">{corpo}</section>', []

    def _link(self, tok, origem: str) -> None:
        href = unquote(tok.attrGet("href") or "")  # o markdown-it codifica acentos (%C3%A7...)
        if re.match(r"^[a-z]+:", href):
            return
        if href.startswith("#"):
            tok.attrSet("href", f"#{self.docs[origem]}--{href[1:]}")
            return
        alvo, _, ancora = href.partition("#")
        destino = (RAIZ / origem).parent.joinpath(alvo).resolve()
        try:
            rel = destino.relative_to(RAIZ).as_posix()
        except ValueError:
            rel = alvo
        if rel in self.docs:
            tok.attrSet("href", f"#{self.docs[rel]}--{ancora}" if ancora else f"#{self.docs[rel]}")
        else:
            # arquivo do repositório que não está no PDF (código, PDF, pasta): link vira referência
            tok.attrSet("href", "")
            tok.attrSet("data-arquivo", rel)


def _texto(inline, conteudo: str):
    from markdown_it.token import Token
    t = Token("text", "", 0)
    t.content = conteudo
    return t


# ---------------------------------------------------------------- HTML

CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm;
  @bottom-left { content: "Plataforma de aquisição e supervisão industrial via LoRa"; font: 8pt 'Segoe UI', sans-serif; color: #888; }
  @bottom-right { content: counter(page); font: 8pt 'Segoe UI', sans-serif; color: #888; } }
@page capa { @bottom-left { content: none } @bottom-right { content: none } }
@page anexo { @bottom-left { content: none } @bottom-right { content: none } }
html { font: 10pt/1.45 'Segoe UI', Calibri, Arial, sans-serif; color: #1b1f24; }
body { margin: 0; }
.capa { page: capa; height: 255mm; display: flex; flex-direction: column; justify-content: space-between; }
.capa .faixa { border-left: 6px solid #c0392b; padding-left: 14px; }
.capa .inst { font-size: 11pt; color: #555; }
.capa h1 { font-size: 27pt; line-height: 1.15; margin: 18mm 0 4mm; border: 0; }
.capa .sub { font-size: 14pt; color: #444; }
.capa table { width: auto; margin-top: 6mm; }
.capa .rodape { font-size: 9.5pt; color: #555; }
h1, h2, h3, h4, h5, h6 { font-family: 'Segoe UI', Calibri, sans-serif; color: #111; break-after: avoid; }
h1.parte { break-before: page; font-size: 11pt; text-transform: uppercase; letter-spacing: .08em; color: #c0392b; margin: 0 0 2mm; }
h1.parte + section.doc h2.titulo-doc { margin-top: 0; }
section.doc { break-before: page; }
h1.parte + section.doc { break-before: auto; }
h2.titulo-doc { font-size: 19pt; border-bottom: 2px solid #1b1f24; padding-bottom: 2mm; margin: 0 0 1mm; }
p.origem { font-size: 8.5pt; color: #777; margin: 0 0 5mm; }
h3 { font-size: 13.5pt; margin: 6mm 0 2mm; border-bottom: 1px solid #ddd; padding-bottom: 1mm; }
h4 { font-size: 11.5pt; margin: 5mm 0 1.5mm; }
h5, h6 { font-size: 10.5pt; margin: 4mm 0 1mm; }
p, li { orphans: 3; widows: 3; }
a { color: #1f5f8b; text-decoration: none; }
a[data-arquivo] { color: inherit; }
code { font-family: Consolas, 'Cascadia Mono', monospace; font-size: 8.8pt; background: #f2f4f6; padding: 0 2px; border-radius: 2px; overflow-wrap: anywhere; }
pre, div.code { background: #f6f8fa; border: 1px solid #e1e4e8; border-radius: 3px; padding: 2.5mm 3mm; font-size: 8.3pt; line-height: 1.35;
  white-space: pre-wrap; overflow-wrap: anywhere; break-inside: auto; }
div.code pre { background: none; border: 0; padding: 0; margin: 0; }
pre code { background: none; padding: 0; font-size: inherit; }
pre.mermaid { background: none; border: 0; text-align: center; break-inside: avoid; white-space: pre; }
pre.mermaid svg { max-width: 100% !important; height: auto; }
table { border-collapse: collapse; width: 100%; margin: 2mm 0 4mm; font-size: 8.6pt; }
th, td { border: 1px solid #d0d7de; padding: 1.2mm 1.8mm; text-align: left; vertical-align: top; overflow-wrap: break-word; }
td code { overflow-wrap: anywhere; }
th { background: #eef1f4; }
tr { break-inside: avoid; }
blockquote { margin: 3mm 0; padding: 1mm 4mm; border-left: 4px solid #d0d7de; color: #444; background: #fafbfc; }
img { max-width: 100%; max-height: 120mm; display: block; margin: 3mm auto; }
.sumario { break-before: page; }
.sumario h2 { font-size: 19pt; border-bottom: 2px solid #1b1f24; padding-bottom: 2mm; }
.sumario .p { font-weight: 600; margin: 4mm 0 1mm; color: #c0392b; text-transform: uppercase; font-size: 9pt; letter-spacing: .06em; }
.sumario a { display: flex; color: #1b1f24; padding: .6mm 0; }
.sumario a .t { flex: none; }
.sumario a .l { flex: 1; border-bottom: 1px dotted #999; margin: 0 2mm 1.2mm; }
.sumario a .n { flex: none; font-variant-numeric: tabular-nums; }
.leia { break-before: page; }
.anexo { break-before: page; page: anexo; }
"""


def pygments_css() -> str:
    return HtmlFormatter(cssclass="code").get_style_defs(".code")


def versao() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RAIZ, capture_output=True,
                             text=True, check=True).stdout.strip()
        sujo = subprocess.run(["git", "status", "--porcelain", "--", ".", ":!entrega"], cwd=RAIZ, capture_output=True,
                              text=True, check=True).stdout.strip()
        return sha + (" + alterações locais" if sujo else "")
    except (OSError, subprocess.CalledProcessError):
        return "desconhecida"


def montar_html(paginas: dict[str, int]) -> tuple[str, list[str]]:
    conv = Conversor()
    hoje = dt.date.today().strftime("%d/%m/%Y")
    blocos, sumario = [], []
    n = 0
    for parte, caps in CAPITULOS:
        sumario.append(f'<div class="p">{html.escape(parte)}</div>')
        for i, (caminho, titulo) in enumerate(caps):
            n += 1
            corpo, _ = conv.converter(caminho, str(n), titulo)
            if i == 0:
                blocos.append(f'<h1 class="parte">{html.escape(parte)}</h1>')
            blocos.append(corpo)
            pag = paginas.get(chave(f"{n}. {titulo}"), 0)
            sumario.append(f'<a href="#{id_doc(caminho)}"><span class="t">{n}. {html.escape(titulo)}</span>'
                           f'<span class="l"></span><span class="n">{pag or "00"}</span></a>')
    sumario.append('<div class="p">Apêndices em PDF</div>')
    for k, (titulo, arquivo, descricao) in enumerate(ANEXOS):
        ida = "anexo-" + slug(titulo)
        parte = '<h1 class="parte">Apêndices em PDF</h1>' if k == 0 else ""
        blocos.append(f'<section class="anexo" id="{ida}">{parte}'
                      f'<h2 class="titulo-doc">{html.escape(titulo)}</h2>'
                      f'<p class="origem">Arquivo no repositório: <code>{arquivo}</code></p>'
                      f'<p>{html.escape(descricao)}</p><p>O documento começa na página seguinte.</p></section>')
        pag = paginas.get(chave(titulo), 0)
        sumario.append(f'<a href="#{ida}"><span class="t">{html.escape(titulo)}</span>'
                       f'<span class="l"></span><span class="n">{pag or "00"}</span></a>')

    equipe = "".join(f"<tr><td><b>{a}</b></td><td>{b}</td></tr>" for a, b in EQUIPE)
    capa = f"""
<div class="capa">
  <div class="faixa">
    <div class="inst">Universidade Federal de São Paulo — Instituto de Ciência e Tecnologia, São José dos Campos<br>
    Internet das Coisas — Projeto final</div>
    <h1>Plataforma de aquisição e supervisão industrial via LoRa</h1>
    <div class="sub">Documentação técnica completa: requisitos, arquitetura, decisões, hardware, firmware,
    gateway, banco de dados, painel, testes e roteiro de reprodução</div>
    <table>{equipe}</table>
  </div>
  <div class="rodape"><b>Repositório:</b> <a href="https://github.com/victhores/projeto-idc-lora">https://github.com/victhores/projeto-idc-lora</a>
  (privado: o acesso é liberado pelo dono, @victhores).<br><br>
  Gerado em {hoje} a partir do repositório (versão {html.escape(versao())}).<br>
  Este PDF reúne os arquivos .md do repositório. Os caminhos citados (código, flows, esquemáticos) são
  do repositório acima.</div>
</div>"""
    leia = """
<section class="leia">
<h2 class="titulo-doc">Como ler este documento</h2>
<p>Cada capítulo é um arquivo <code>.md</code> do repositório, na ordem em que faz sentido ler. Os links
entre capítulos funcionam dentro do PDF. Quando o texto cita um arquivo de código, um flow ou um projeto do
KiCad, o caminho é relativo à raiz do repositório no GitHub (endereço na capa).</p>
<ul>
<li><b>Para entender o projeto:</b> capítulos 1 a 4 (o que o sistema faz, requisitos, arquitetura e o porquê
de cada escolha).</li>
<li><b>Para reproduzir:</b> capítulo 5 é o roteiro do zero, em ordem, e aponta para o guia detalhado de cada
parte.</li>
<li><b>Para conferir:</b> o capítulo de testes liga cada requisito a um roteiro de validação (V01–V13) e
registra o que já foi feito.</li>
</ul>
<p>Senhas não aparecem em nenhum documento: cada uma fica num arquivo fora do git, criado a partir de um
exemplo (lista no capítulo 5, seção 2).</p>
</section>"""
    pagina = f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Plataforma de aquisição e supervisão industrial via LoRa — documentação</title>
<style>{CSS}{pygments_css()}</style>
<script src="{MERMAID}"></script></head><body>
{capa}
<nav class="sumario"><h2>Sumário</h2>{''.join(sumario)}</nav>
{leia}
{''.join(blocos)}
<script>
for (const a of document.querySelectorAll('a[data-arquivo]')) {{
  const c = document.createElement('code'); c.textContent = a.dataset.arquivo;
  if (!a.textContent.includes(a.dataset.arquivo.split('/').filter(Boolean).pop())) {{
    a.after(' (', c, ')'); }}
  a.removeAttribute('href');
}}
mermaid.initialize({{ startOnLoad: true, theme: 'neutral', securityLevel: 'loose',
  flowchart: {{ useMaxWidth: true }}, er: {{ useMaxWidth: true }} }});
</script></body></html>"""
    return pagina, conv.avisos


# ---------------------------------------------------------------- Chrome e PDF

def achar_chrome() -> str:
    candidatos = [
        os.environ.get("CHROME", ""),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome") or "", shutil.which("chromium") or "", shutil.which("chromium-browser") or "",
    ]
    for c in candidatos:
        if c and Path(c).exists():
            return c
    sys.exit("Chrome/Edge não encontrado: defina a variável CHROME com o caminho do executável.")


def imprimir(chrome: str, pagina_html: Path, pdf: Path) -> None:
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--generate-pdf-document-outline", "--allow-file-access-from-files",
                    "--virtual-time-budget=60000", f"--print-to-pdf={pdf}", pagina_html.as_uri()],
                   check=True, capture_output=True)
    if not pdf.exists():
        sys.exit("O Chrome não gerou o PDF.")


def paginas_dos_titulos(pdf: Path) -> tuple[dict[str, int], int]:
    leitor = PdfReader(str(pdf))
    achadas: dict[str, int] = {}

    def andar(itens):
        for it in itens:
            if isinstance(it, list):
                andar(it)
            else:
                achadas.setdefault(chave(it.title), leitor.get_destination_page_number(it) + 1)

    andar(leitor.outline)
    return achadas, len(leitor.pages)


def gerar(zipar: bool) -> None:
    chrome = achar_chrome()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        paginas: dict[str, int] = {}
        for passo in (1, 2, 3):
            pagina, avisos = montar_html(paginas)
            ids = set(re.findall(r'id="([^"]+)"', pagina))
            for alvo in sorted(set(re.findall(r'href="#([^"]+)"', pagina)) - ids):
                avisos.append(f"aviso: link interno sem destino: #{alvo}")
            arq = tmp / "documentacao.html"
            arq.write_text(pagina, encoding="utf-8")
            pdf = tmp / f"passo{passo}.pdf"
            imprimir(chrome, arq, pdf)
            achadas, total = paginas_dos_titulos(pdf)
            # anexos: cada página de apresentação é seguida pelo PDF anexado
            deslocamento = 0
            for titulo, arquivo, _ in ANEXOS:
                if chave(titulo) in achadas:
                    achadas[chave(titulo)] += deslocamento
                deslocamento += len(PdfReader(str(RAIZ / arquivo)).pages)
            if achadas == paginas:
                break
            paginas = achadas
        principal = PdfReader(str(pdf))
        escritor = PdfWriter()
        escritor.append(principal)
        # insere cada anexo logo depois da sua página de apresentação (de trás para frente)
        apresentacoes = []
        def andar(itens):
            for it in itens:
                if isinstance(it, list):
                    andar(it)
                else:
                    apresentacoes.append((chave(it.title), principal.get_destination_page_number(it)))
        andar(principal.outline)
        inicio = {t: p for t, p in apresentacoes}
        for titulo, arquivo, _ in reversed(ANEXOS):
            pos = inicio[chave(titulo)] + 1
            anexo = PdfReader(str(RAIZ / arquivo))
            for k, pg in enumerate(anexo.pages):
                escritor.insert_page(pg, index=pos + k)
        escritor.add_metadata({"/Title": "Plataforma de aquisição e supervisão industrial via LoRa — documentação técnica",
                               "/Subject": "Internet das Coisas — UNIFESP ICT", "/Creator": "entrega/gerar_pdf.py"})
        escritor.page_mode = "/UseOutlines"
        SAIDA.parent.mkdir(exist_ok=True)
        with open(SAIDA, "wb") as f:
            escritor.write(f)
        if avisos:
            print("\n".join(avisos))
    print(f"PDF: {SAIDA.relative_to(RAIZ)} ({len(PdfReader(str(SAIDA)).pages)} páginas)")

    if zipar:
        # só os .md do último commit (mesma estrutura de pastas) + o PDF na raiz
        mds = subprocess.run(["git", "ls-files", "*.md"], cwd=RAIZ, capture_output=True, text=True,
                             check=True).stdout.split()
        mds = [m for m in mds if not m.startswith("entrega/")]  # instruções do gerador não vão para o professor
        pasta = "documentacao-projeto-idc-lora"
        with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as destino:
            destino.write(SAIDA, f"{pasta}/{SAIDA.name}")
            for md in mds:
                conteudo = subprocess.run(["git", "show", f"HEAD:{md}"], cwd=RAIZ, capture_output=True,
                                          check=True).stdout
                destino.writestr(f"{pasta}/{md}", conteudo)
        print(f"ZIP: {ZIP.relative_to(RAIZ)} ({len(mds)} .md do commit {versao().split()[0]} + PDF)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", action="store_true", help="gera também o .zip da entrega")
    gerar(ap.parse_args().zip)
