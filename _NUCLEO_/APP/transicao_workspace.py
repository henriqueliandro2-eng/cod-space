"""Coordena a passagem do picker para a janela principal."""


def transicionar_picker_para_mainwindow(
    *,
    overlay,
    construir_main,
    exibir_main,
    fechar_picker,
    processar_eventos=None,
):
    """Mantém o overlay até a MainWindow estar exibida e então fecha o picker."""
    try:
        overlay.set_mensagem("Inicializando núcleo e motores...")
        if callable(processar_eventos):
            processar_eventos()
        janela = construir_main()
        overlay.set_mensagem("Abrindo workspace...")
        exibir_main(janela)
        if callable(processar_eventos):
            processar_eventos()
        fechar_picker()
        return janela
    except Exception:
        fechar_suave = getattr(overlay, "fechar_suave", None)
        if callable(fechar_suave):
            fechar_suave()
        else:
            overlay.fechar()
        raise
