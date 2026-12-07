# 📁 COMPARTILHADO_/_ajuda_/conteudos/__init__.py
"""
Um arquivo por tela/módulo que tem botão de ajuda. Cada arquivo expõe
uma função `texto() -> str` com o HTML (RichText) do popup.

Arquivos existentes:
- busca.py          → barra de busca universal
- editor.py         → abas e área do editor
- filetree.py       → árvore de arquivos do projeto
- git_terminal.py   → ajuda da interface Git (ainda sem botão conectado)
- navegador.py      → navegador integrado
- outline.py        → árvore de símbolos e tarefas do Outline
- painel_ia.py      → painel de Inteligência Artificial
- painel_inferior.py → contêiner inferior esquerdo
- tarefas.py        → painel de tarefas F2–F10
- terminal.py       → painel de terminais e aba Saída

Para adicionar ajuda a uma tela nova, crie `<nome_da_tela>.py` aqui com uma
função `texto()` e importe-a no local onde o botão é criado.
"""
