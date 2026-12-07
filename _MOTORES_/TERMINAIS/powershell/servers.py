"""Responsabilidades de servers do terminal PowerShell."""

from ._shared import *


class ServersMixin:
    def _arquivo_servidores(self) -> pathlib.Path:
        """JSON em ~/.hen/servidores_locais.json"""
        p = pathlib.Path.home() / ".hen"
        p.mkdir(exist_ok=True)

        return p / "servidores_locais.json"


    def _carregar_servidores(self) -> list:
        """Le o JSON de servidores rastreados (todos os terminais)."""
        arq = self._arquivo_servidores()
        if not arq.exists():

            return []

        try:

            return json.loads(arq.read_text(encoding="utf-8"))

        except Exception:

            return []


    def _salvar_servidores(self, lista: list) -> None:
        """Persiste a lista de servidores no JSON."""
        try:
            self._arquivo_servidores().write_text(
                json.dumps(lista, ensure_ascii=False, indent=2),
                encoding="utf-8"
            )
        except Exception:
            pass


    def _detectar_servidor(self, text: str) -> None:
        """
        Varre o output do terminal buscando URLs de servidor local.
        Quando detecta http://127.0.0.1:PORT (ou localhost / 0.0.0.0),
        registra {porta, terminal_id, comando, quando} no JSON.
        Ignora portas ja rastreadas por este terminal.
        """
        for m in _RE_SERVIDOR.finditer(text):
            porta = int(m.group(1))
            todos = self._carregar_servidores()
            ja_tem = any(
                e.get("porta") == porta and e.get("terminal_id") == self._terminal_id
                for e in todos
            )
            if ja_tem:
                continue
            entrada = {
                "porta":       porta,
                "terminal_id": self._terminal_id,
                "comando":     self._ultimo_cmd_executado.strip() or "desconhecido",
                "quando":      datetime.datetime.now().strftime("%H:%M:%S"),
                "project":     self.project_path or "",
            }
            todos.append(entrada)
            self._servidores_rastreados = [
                e for e in todos if e.get("terminal_id") == self._terminal_id
            ]
            self._salvar_servidores(todos)
            self._status(f"Servidor detectado na porta {porta}", 3000)


    def _porta_ativa(self, porta: int) -> bool:
        """Verifica se ha algum processo escutando na porta (socket rapido)."""
        import socket
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.1)

                return s.connect_ex(("127.0.0.1", porta)) == 0

        except Exception:

            return False


    def _popular_menu_servidores(self) -> None:
        """Preenche o menu dropdown antes de exibir."""
        self._menu_servidores.clear()
        todos = self._carregar_servidores()
        # Sanitiza: garante que porta e int valido em todas as entradas
        todos = [e for e in todos if isinstance(e.get("porta"), int) and e["porta"] > 0]
        meus  = [e for e in todos if e.get("terminal_id") == self._terminal_id]

        # Remove portas inativas de todos os terminais (limpeza global)
        todos_ativos = [e for e in todos if self._porta_ativa(e["porta"])]
        if len(todos_ativos) != len(todos):
            self._salvar_servidores(todos_ativos)
            meus = [e for e in todos_ativos if e.get("terminal_id") == self._terminal_id]
            self._servidores_rastreados = meus

        if not meus:
            # Sem rastreamento: escaneia portas de dev comuns
            portas_dev = [3000, 4000, 4173, 5000, 5173, 8000, 8080]
            ativas = [p for p in portas_dev if self._porta_ativa(p)]
            if ativas:
                cab = self._menu_servidores.addAction(
                    "Portas ativas (nao rastreadas):"
                )
                cab.setEnabled(False)
                for p in ativas:
                    a = self._menu_servidores.addAction(f"  x  :{p}")
                    a.triggered.connect(
                        lambda checked=False, _p=p: self._matar_porta_avulsa(_p)
                    )
                self._menu_servidores.addSeparator()
            else:
                vazio = self._menu_servidores.addAction("Nenhum servidor ativo")
                vazio.setEnabled(False)
                self._menu_servidores.addSeparator()
            tudo = self._menu_servidores.addAction("x  Matar todas as portas de dev")
            tudo.triggered.connect(self._matar_localhost_tudo)

            return

        # Servidores rastreados: lista um por um com kill individual
        for e in meus:
            porta   = e["porta"]
            comando = e.get("comando", "?")[:40]
            quando  = e.get("quando", "")
            label   = f"  x  :{porta}  -  {comando}  ({quando})"
            acao = self._menu_servidores.addAction(label)
            acao.triggered.connect(lambda checked=False, _e=e: self._matar_servidor_rastreado(_e))

        self._menu_servidores.addSeparator()
        todos_acao = self._menu_servidores.addAction(
            f"x  Encerrar todos deste terminal ({len(meus)})"
        )
        todos_acao.triggered.connect(self._matar_todos_rastreados)


    def _matar_servidor_rastreado(self, entrada: dict) -> None:
        """Mata o processo na porta rastreada e remove do JSON."""
        porta = entrada["porta"]
        if IS_WINDOWS:
            cmd = (
                # Busca PID na porta + PID do processo pai (ex: uvicorn reloader)
                f"$ids = @(netstat -ano | Select-String ':{porta}\\s') "
                "| ForEach-Object { ($_ -split '\\s+')[-1] } "
                "| Where-Object { $_ -match '^[1-9][0-9]*$' } | Sort-Object -Unique; "
                "$todos = @(); "
                "foreach ($x in $ids) { "
                "  $todos += $x; "
                "  try { "
                "    $pai = (Get-CimInstance Win32_Process -Filter \"ProcessId=$x\" -EA SilentlyContinue).ParentProcessId; "
                "    if ($pai -and \"$pai\" -match '^[1-9][0-9]*$') { $todos += \"$pai\" } "
                "  } catch {} "
                "}; "
                "$mortos = @(); "
                "foreach ($x in ($todos | Sort-Object -Unique)) { "
                "  taskkill /PID $x /F /T 2>$null | Out-Null; "
                "  if ($LASTEXITCODE -eq 0) { $mortos += \"PID $x\" } "
                "}; "
                f"if ($mortos.Count -gt 0) {{ Write-Host '[hen] Encerrado:' ($mortos -join ', ') '(porta {porta})' }} "
                f"else {{ Write-Host '[hen] Porta {porta}: nenhum processo encontrado.' }}"
            )
        else:
            cmd = (
                f"_pids=$(lsof -ti :{porta} 2>/dev/null); "
                '[ -n "$_pids" ] && echo "$_pids" | xargs kill -15 2>/dev/null; '
                "sleep 0.3; "
                '[ -n "$_pids" ] && echo "$_pids" | xargs kill -9 2>/dev/null; '
                f"echo '[hen] Porta {porta} encerrada.'"
            )
        self.enviar_comando(cmd)
        # Remove do JSON
        todos = self._carregar_servidores()
        todos = [
            e for e in todos
            if not (e.get("porta") == porta and e.get("terminal_id") == self._terminal_id)
        ]
        self._salvar_servidores(todos)
        self._servidores_rastreados = [
            e for e in self._servidores_rastreados if e.get("porta") != porta
        ]


    def _matar_todos_rastreados(self) -> None:
        """Mata todos os servidores rastreados por este terminal."""
        todos = self._carregar_servidores()
        meus  = [e for e in todos if e.get("terminal_id") == self._terminal_id]
        for e in meus:
            self._matar_servidor_rastreado(e)


    def _matar_porta_avulsa(self, porta: int) -> None:
        """
        Mata processo em uma porta especifica sem rastreamento previo.
        Usado no fallback de scan de portas ativas.
        """
        if IS_WINDOWS:
            cmd = (
                # Busca PID na porta + PID do processo pai (ex: uvicorn reloader)
                f"$ids = @(netstat -ano | Select-String ':{porta}\\s') "
                "| ForEach-Object { ($_ -split '\\s+')[-1] } "
                "| Where-Object { $_ -match '^[1-9][0-9]*$' } | Sort-Object -Unique; "
                "$todos = @(); "
                "foreach ($x in $ids) { "
                "  $todos += $x; "
                "  try { "
                "    $pai = (Get-CimInstance Win32_Process -Filter \"ProcessId=$x\" -EA SilentlyContinue).ParentProcessId; "
                "    if ($pai -and \"$pai\" -match '^[1-9][0-9]*$') { $todos += \"$pai\" } "
                "  } catch {} "
                "}; "
                "$mortos = @(); "
                "foreach ($x in ($todos | Sort-Object -Unique)) { "
                "  taskkill /PID $x /F /T 2>$null | Out-Null; "
                "  if ($LASTEXITCODE -eq 0) { $mortos += \"PID $x\" } "
                "}; "
                f"if ($mortos.Count -gt 0) {{ Write-Host '[hen] Encerrado:' ($mortos -join ', ') '(porta {porta})' }} "
                f"else {{ Write-Host '[hen] Porta {porta}: nenhum processo encontrado.' }}"
            )
        else:
            cmd = (
                f"_pids=$(lsof -ti :{porta} 2>/dev/null); "
                '[ -n "$_pids" ] && echo "$_pids" | xargs kill -15 2>/dev/null; '
                "sleep 0.3; "
                '[ -n "$_pids" ] && echo "$_pids" | xargs kill -9 2>/dev/null; '
                f"echo '[hen] Porta {porta} encerrada.'"
            )
        self.enviar_comando(cmd)


    def _matar_localhost_tudo(self) -> None:
        """Fallback: mata todas as portas de dev (sem rastreamento)."""
        portas = [3000, 4000, 4173, 5000, 5173, 8000, 8080]
        if IS_WINDOWS:
            linhas = ["$mortos = @()"]
            for p in portas:
                linhas.append(
                    f"$ids{p} = @(netstat -ano | Select-String ':{p} ') "
                    f"| ForEach-Object {{ ($_ -split '\\s+')[-1] }} "
                    f"| Where-Object {{ $_ -match '^[1-9][0-9]*$' }} "
                    f"| Sort-Object -Unique; "
                    f"foreach ($x in $ids{p}) {{ "
                    f"  taskkill /PID $x /F 2>$null | Out-Null; "
                    f"  if ($LASTEXITCODE -eq 0) {{ $mortos += 'PID ' + $x + ' (:{p})' }} "
                    f"}}"
                )
            linhas.append(
                "if ($mortos.Count -gt 0) { "
                "  Write-Host '[hen] Encerrados:' ($mortos -join ', ') "
                "} else { "
                "  Write-Host '[hen] Nenhum processo encontrado nas portas de dev.' "
                "}"
            )
            cmd = "; ".join(linhas)
        else:
            portas_str = " ".join(str(p) for p in portas)
            cmd = (
                f"for _p in {portas_str}; do "
                "_pids=$(lsof -ti :$_p 2>/dev/null); "
                '[ -n "$_pids" ] && echo "$_pids" | xargs kill -15 2>/dev/null; '
                'sleep 0.3; '
                '[ -n "$_pids" ] && echo "$_pids" | xargs kill -9 2>/dev/null '
                '&& echo "[hen] Porta $_p encerrada."; '
                "done; echo '[hen] Concluido.'"
            )
        self.enviar_comando(cmd)


    def _matar_localhost(self) -> None:
        """Compatibilidade: nao usado diretamente (menu via QToolButton)."""
        pass


