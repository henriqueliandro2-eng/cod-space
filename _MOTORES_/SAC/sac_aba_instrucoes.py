# _MOTORES_/SAC/sac_aba_instrucoes.py
from CONFIGURA_ import FONTE_MONO, FONTE_MONO_FALLBACK
from CONFIGURA_.gerenciador_tema import tema_global
"""
Aba de instruções do SAC — exibida no painel terminal central.

Uso:
    widget = AbaInstrucoes()
    tab_widget.addTab(widget, "Instruções")
"""
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QScrollArea, QLabel, QFrame
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocument

def _ico_html(nome: str, size: int = 14) -> str:
    from COMPARTILHADO_.UTILITARIOS.icones import icone_tema
    from PySide6.QtCore import QBuffer, QIODevice
    import base64
    px = icone_tema(nome).pixmap(size, size)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    px.save(buf, "PNG")
    b64 = base64.b64encode(buf.data().data()).decode()

    return f'<img src="data:image/png;base64,{b64}" width="{size}" height="{size}">'

_TEMPLATE_INSTRUCOES = """
<style>
  body  {{ background:#0a0a0a; color:#c9d1d9; font-size:11px; }}
  h2    {{ color:#4ec994; font-size:12px; margin-bottom:4px; margin-top:14px; }}
  h3    {{ color:#61afef; font-size:11px; margin-bottom:2px; margin-top:10px; }}
  p     {{ margin:3px 0 6px 0; line-height:1.5; }}
  code  {{ background:#161b22; color:#e5c07b; padding:1px 4px;
          border-radius:3px; font-family:Consolas,monospace; font-size:10px; }}
  ul    {{ margin:4px 0 4px 16px; padding:0; }}
  li    {{ margin-bottom:3px; line-height:1.5; }}
  .dim  {{ color:#555; font-size:10px; }}
  .ok   {{ color:#4ec994; }}
  .warn {{ color:#e5c07b; }}
</style>

<h2>{ICO_SAC} SAC — Sistema de Análise e Conhecimento</h2>
<p>O SAC acompanha a estrutura e o conhecimento do projeto, gera documentação,
índices e diagnósticos. Não é a estrutura central da IDE.</p>

<h2>Botões do painel</h2>

<h3>{ICO_INDEXAR} Indexar projeto</h3>
<p>Varre todos os arquivos <code>.py</code> e gera o índice do projeto:
funções, classes, importações e dependências entre módulos.<br>
Resultado salvo em <code>.hen/sac/_dados_/indice.json</code> e
<code>.hen/sac/_dados_/arquitetura.md</code>.</p>

<h3>{ICO_DOC} Gerar documentação</h3>
<p>Para cada pasta do projeto, cria um arquivo <code>_DOC_&lt;pasta&gt;.txt</code>
dentro da própria pasta com a descrição técnica do módulo — gerada pela IA.<br>
Requer que o projeto tenha sido indexado ao menos uma vez.</p>

<h3>{ICO_DOCSTR} Gerar docstrings</h3>
<p>Percorre funções e classes sem docstring e insere uma linha explicativa
diretamente no arquivo <code>.py</code>.<br>
<span class="warn">{ICO_ALERTA} Modifica os arquivos do projeto — faça um commit antes de usar.</span></p>

<h3>{ICO_FORMATAR} Formatar código</h3>
<p>Executa o formatador <code>black</code> no venv do projeto (nunca no venv da IDE).
Requer que o projeto tenha um venv ativo com <code>black</code> instalado.<br>
Atalho: <code>Ctrl+Alt+F</code></p>

<h3>{ICO_EXPORTAR} Exportar completo</h3>
<p>Gera os arquivos do SAC de uma vez: índice, documentação e
o arquivo <code>PROJ.md</code> com a visão geral do projeto.<br>
Também é acionado automaticamente após um <span class="ok">push</span> para o GitHub.</p>

<h2>Configuração do SAC</h2>
<p>Os valores de formatação e indexação são lidos pela camada de configuração
da IDE. A configuração legada <code>nucleo.json</code> continua aceita durante
a transição. Abra com <code>Ctrl+7</code> ou pelo menu Projeto.</p>

<h3>Seção <code>"ia"</code></h3>
<ul>
  <li><code>"provedor": "ollama"</code> — usa a <b>IA do computador</b> (local, sem internet).
      Se não responder, tenta a IA da rede como fallback.</li>
  <li><code>"provedor": "openrouter"</code> — usa a <b>IA da rede</b> (internet).
      Se não responder, tenta a IA do computador como fallback.</li>
</ul>
<p class="dim">Configure as chaves de API no painel lateral de IA ({ICO_IA} IA).</p>

<h3>Seção <code>"formatar"</code></h3>
<ul>
  <li><code>"pastas_ignorar"</code> — lista de pastas que o formatador deve pular
      (além das padrões: <code>.venv</code>, <code>.git</code>, <code>__pycache__</code>).</li>
  <li><code>"arquivos_ignorar"</code> — lista de arquivos <code>.py</code>
      específicos para pular.</li>
</ul>

<h2>Arquivos gerados</h2>
<ul>
  <li><code>.hen/sac/_dados_/indice.json</code> — índice completo do projeto</li>
  <li><code>.hen/sac/_dados_/arquitetura.md</code> — grafo de dependências + árvore de arquivos</li>
  <li><code>.hen/sac/PROJETO.md</code> — resumo do projeto gerado pela IA</li>
  <li><code>&lt;pasta&gt;/_DOC_&lt;pasta&gt;.txt</code> — documentação por módulo</li>
</ul>

<h2>Separação de ambientes</h2>
<p>O SAC <b>nunca</b> usa o venv da IDE para executar código do usuário.
Quando formata ou gera docstrings, usa o venv detectado dentro do projeto
(<code>&lt;projeto&gt;/.venv/</code> ou <code>&lt;projeto&gt;/venv/</code>).</p>

<p class="dim">SAC v1 · hen IDE</p>
"""

class AbaInstrucoes(QWidget):
    """
    Aba de instruções de uso do SAC.
    Adicionada ao QTabWidget do painel terminal do SAC.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        texto = _TEMPLATE_INSTRUCOES.format(
            ICO_SAC      = _ico_html("mdi.hexagon"),
            ICO_INDEXAR  = _ico_html("mdi.magnify"),
            ICO_DOC      = _ico_html("mdi.file-document"),
            ICO_DOCSTR   = _ico_html("mdi.text-box-plus-outline"),
            ICO_FORMATAR = _ico_html("mdi.wrench"),
            ICO_EXPORTAR = _ico_html("mdi.export"),
            ICO_ALERTA   = _ico_html("mdi.alert"),
            ICO_IA       = _ico_html("mdi.robot"),
        )
        self._construir(texto)

    def _construir(self, texto: str):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background:#0a0a0a; border:none;")

        self._conteudo = QLabel()
        self._conteudo.setTextFormat(Qt.RichText)
        self._conteudo.setText(texto)
        self._conteudo.setWordWrap(True)
        self._conteudo.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._conteudo.setContentsMargins(14, 10, 14, 14)
        self._conteudo.setStyleSheet(
            "background:#0a0a0a; color:#c9d1d9;"
            " font-size:11px;"
        )
        self._conteudo.setOpenExternalLinks(False)

        scroll.setWidget(self._conteudo)
        lay.addWidget(scroll)

    def texto_para_copiar(self) -> str:
        """Retorna o conteúdo visível das instruções em texto simples."""
        documento = QTextDocument()
        documento.setHtml(self._conteudo.text())

        return documento.toPlainText().replace("\ufffc", "").strip()
