"""Guia temático para criar e atualizar um token pessoal do GitHub."""
from __future__ import annotations

from html import escape

URL_TOKEN_GITHUB = (
    "https://github.com/settings/tokens/new"
    "?description=hen-IDE"
    "&scopes=repo,workflow,delete_repo,read:user,user:email"
)


def mostrar_guia_token_github(
    parent=None,
    escopos_ausentes=(),
    abrir_conta=None,
) -> str | None:
    """Exibe instruções e abre a página apenas após escolha explícita."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from COMPARTILHADO_.UTILITARIOS.hen_pou_pap import henPopup

    ausentes = sorted({
        str(escopo).strip()
        for escopo in (escopos_ausentes or ())
        if str(escopo).strip()
    })
    texto = (
        "<b>Criação do token pessoal</b><br>"
        "1. Em <b>Note</b>, informe um nome para reconhecer o token "
        "(por exemplo, <code>hen-IDE</code>). Ele vale para os repositórios "
        "da conta autorizados pelas permissões escolhidas.<br>"
        "2. Em <b>Expiration</b>, escolha <b>No expiration</b>.<br>"
        "3. Em <b>Select scopes</b>, marque as permissões necessárias:<br>"
        "&nbsp;&nbsp;• <code>repo</code>: criar repositórios e fazer push, pull e releases.<br>"
        "&nbsp;&nbsp;• <code>workflow</code>: criar e executar GitHub Actions.<br>"
        "&nbsp;&nbsp;• <code>read:user</code> e <code>user:email</code>: "
        "ler dados da conta para exibição e autoria de commits.<br>"
        "&nbsp;&nbsp;• <code>delete_repo</code>: apagar repositórios remotos "
        "a partir da IDE.<br>"
        "4. Clique em <b>Generate token</b>, copie o token gerado "
        "(normalmente começa com <code>ghp_</code>) e cole-o na tela inicial "
        "ou em Git → Conta."
    )
    if ausentes:
        texto += (
            "<br><br><b>Permissões ausentes no token atual:</b> "
            + ", ".join(f"<code>{escape(escopo)}</code>" for escopo in ausentes)
            + ". Gere um token com essas permissões e cole-o na tela inicial "
            "ou em Git → Conta."
        )
    informativo = (
        "Um token sem validade continua ativo até ser revogado. Trate-o como "
        "uma senha e não o compartilhe."
    )
    botoes = [("Abrir página do GitHub agora", "abrir")]
    if callable(abrir_conta):
        botoes.append(("Ir para Git → Conta", "conta"))
    botoes.append(("Cancelar", None))

    dialogo = henPopup(
        "Como gerar um token do GitHub",
        texto,
        informativo=informativo,
        botoes=botoes,
        tipo="info",
        parent=parent,
    )
    dialogo.exec()
    if dialogo.resultado == "abrir":
        QDesktopServices.openUrl(QUrl(URL_TOKEN_GITHUB))
    elif dialogo.resultado == "conta" and callable(abrir_conta):
        abrir_conta()
    return dialogo.resultado
