# 📁 _MOTORES_/Git/git_api.py

"""
Comunicação com a API REST do GitHub v3.
PyNaCl é usado somente para cifrar valores destinados ao Actions Secrets API.
"""
import base64
import json
import re
import urllib.request
import urllib.parse
import urllib.error
from LOG_.log import log
_ARQ = "git_api.py"
from .git_config import config_github
_BASE = "https://api.github.com"

class GitHubAPI:
    def __init__(self):
        self.ultimo_status_http: int | None = None
        self.ultimo_scopes: set[str] | None = None

    def _headers(self) -> dict:
        return {

            "Authorization":        f"token {config_github().token}",
            "Accept":               "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type":         "application/json",
        }

    def _get(self, endpoint: str) -> dict | list | None:
        self.ultimo_status_http = None
        self.ultimo_scopes = None
        sessao = config_github()
        token = sessao.token
        try:
            req = urllib.request.Request(
                f"{_BASE}{endpoint}",
                headers={
                    **self._headers(),
                    "Authorization": f"token {token}",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                self.ultimo_status_http = resp.status
                cabecalhos = getattr(resp, "headers", {})
                scopes = cabecalhos.get("X-OAuth-Scopes")
                if scopes is not None:
                    self.ultimo_scopes = {
                        parte.strip() for parte in str(scopes).split(",") if parte.strip()
                    }
                dados = json.loads(resp.read())
                if endpoint == "/user":
                    sessao.registrar_validacao_token(
                        resp.status == 200,
                        self.ultimo_scopes,
                        escopos_informados=self.ultimo_scopes is not None,
                        fine_grained=token.startswith("github_pat_"),
                        status_http=resp.status,
                        login=sessao.login,
                        token=token,
                    )
                return dados

        except urllib.error.HTTPError as e:
            self.ultimo_status_http = e.code
            if endpoint == "/user":
                sessao.registrar_validacao_token(
                    False,
                    None,
                    escopos_informados=False,
                    fine_grained=token.startswith("github_pat_"),
                    status_http=e.code,
                    login=sessao.login,
                    token=token,
                )
            log.erro(_ARQ, "_get", f"GET {endpoint} → {e.code}")

            return None

        except Exception as e:
            log.erro(_ARQ, "_get", f"Erro: {e}")

            return None

    def _post(self, endpoint: str, corpo: dict) -> dict | None:
        self.ultimo_status_http = None
        try:
            req = urllib.request.Request(
                f"{_BASE}{endpoint}",
                data=json.dumps(corpo).encode(),
                headers=self._headers(),
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                self.ultimo_status_http = resp.status
                return json.loads(resp.read())

        except urllib.error.HTTPError as e:
            self.ultimo_status_http = e.code
            log.erro(_ARQ, "_post", f"POST {endpoint} → {e.code}")

            return None

        except Exception as e:
            log.erro(_ARQ, "_post", f"Erro: {e}")

            return None

    def _put(self, endpoint: str, corpo: dict) -> dict | None:
        self.ultimo_status_http = None
        try:
            req = urllib.request.Request(
                f"{_BASE}{endpoint}",
                data=json.dumps(corpo).encode(),
                headers=self._headers(),
                method="PUT",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                self.ultimo_status_http = resp.status
                conteudo = resp.read()
                return json.loads(conteudo) if conteudo else {}
        except urllib.error.HTTPError as e:
            self.ultimo_status_http = e.code
            log.erro(_ARQ, "_put", f"PUT {endpoint} → {e.code}")
            return None
        except Exception as e:
            log.erro(_ARQ, "_put", f"Erro: {e}")
            return None

    def _delete(self, endpoint: str) -> bool:
        """Executa uma exclusão na API e retorna apenas sucesso/falha."""
        self.ultimo_status_http = None
        try:
            req = urllib.request.Request(
                f"{_BASE}{endpoint}", headers=self._headers(), method="DELETE"
            )
            with urllib.request.urlopen(req, timeout=15):
                return True

        except urllib.error.HTTPError as e:
            self.ultimo_status_http = e.code
            log.erro(_ARQ, "_delete", f"DELETE {endpoint} → {e.code}")
            return False

        except Exception as e:
            log.erro(_ARQ, "_delete", f"Erro: {e}")
            return False

    # ------------------------------------------------------------------

    def buscar_usuario(self) -> dict | None:
        return self._get("/user")

    def escopos_ausentes(
        self, necessarios: set[str] | tuple[str, ...] | list[str]
    ) -> list[str]:
        """Retorna permissões necessárias que não constam no cabeçalho OAuth."""
        exigidos = {str(item).strip() for item in necessarios if str(item).strip()}
        usuario = self.buscar_usuario()
        if not isinstance(usuario, dict):
            raise RuntimeError(
                "Não foi possível validar as permissões da sessão GitHub "
                f"(HTTP {self.ultimo_status_http or 'sem resposta'})."
            )
        if self.ultimo_scopes is None:
            if config_github().acessos_token().get("valido") is True:
                # Fine-grained tokens and some GitHub credential types do not
                # expose OAuth scopes; the requested action remains authoritative.
                return []
            return sorted(exigidos)
        return sorted(exigidos - self.ultimo_scopes)

    def validar_scopes(self, necessarios: set[str] | tuple[str, ...]) -> bool:
        """Confere escopos OAuth informados pelo GitHub sem revelar o token."""
        ausentes = self.escopos_ausentes(necessarios)
        if self.ultimo_scopes is None:
            if config_github().acessos_token().get("valido") is True:
                return True
            raise RuntimeError(
                "O GitHub não informou os escopos e a sessão não está validada. "
                "Conecte novamente uma conta GitHub pela aba Git → Conta."
            )
        if ausentes:
            nomes = ", ".join(ausentes)
            raise RuntimeError(
                f"Permissões ausentes no token: {nomes}. "
                "Gere e conecte um token pessoal pela aba Git → Conta."
            )
        return True

    def obter_modelo_licenca(self, chave: str) -> dict | None:
        """Busca o texto oficial de uma licença publicada pela API do GitHub."""
        chave = (chave or "").strip().lower()
        if not chave:
            return None

        dados = self._get(f"/licenses/{urllib.parse.quote(chave, safe='')}")
        if not isinstance(dados, dict) or not isinstance(dados.get("body"), str):
            return None
        return dados

    def criar_repositorio(
        self,
        nome: str,
        descricao: str = "",
        privado: bool = False,
    ) -> dict | None:
        """Retorna dict com clone_url e html_url, ou None se falhar."""
        nome = nome.strip().replace(" ", "-")
        descricao = str(descricao or "").strip()[:350]

        return self._post("/user/repos", {

            "name":        nome,
            "description": descricao,
            "private":     privado,
            "auto_init":   False,
        })

    def garantir_repositorio_publico(self, nome: str) -> dict:
        """Busca ou cria um repositório público na conta GitHub ativa."""
        nome = str(nome or "").strip()
        if (
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", nome)
            or nome in {".", ".."}
            or nome.endswith(".")
        ):
            raise ValueError("Nome de repositório público inválido.")

        login = config_github().login.strip()
        if not login:
            usuario = self.buscar_usuario()
            login = str(usuario.get("login", "")).strip() if usuario else ""
        if not login:
            raise RuntimeError("Não foi possível identificar a conta GitHub ativa.")

        endpoint = (
            f"/repos/{urllib.parse.quote(login, safe='')}/"
            f"{urllib.parse.quote(nome, safe='')}"
        )
        existente = self._get(endpoint)
        if isinstance(existente, dict):
            dono = str((existente.get("owner") or {}).get("login", "")).strip()
            if existente.get("private") is True:
                raise RuntimeError(
                    f"{login}/{nome} existe, mas é privado; o destino precisa ser público."
                )
            if dono.casefold() != login.casefold():
                raise RuntimeError("O repositório encontrado pertence a outra conta.")
            return existente
        if self.ultimo_status_http != 404:
            raise RuntimeError(
                "Não foi possível verificar o repositório público no GitHub "
                f"(HTTP {self.ultimo_status_http or 'sem resposta'})."
            )

        criado = self.criar_repositorio(nome, privado=False)
        if not isinstance(criado, dict):
            raise RuntimeError(
                "O GitHub não criou o repositório público. "
                f"Resposta HTTP: {self.ultimo_status_http or 'sem resposta'}."
            )
        if criado.get("private") is True:
            raise RuntimeError("O GitHub retornou um repositório privado inesperadamente.")
        return criado

    def configurar_secret_release_externo(
        self, dono: str, repositorio: str
    ) -> bool:
        """Armazena o token da sessão Git como secret de Actions, cifrado no cliente."""
        token = config_github().token
        if not token:
            raise RuntimeError("Não há sessão GitHub ativa para configurar o secret.")
        dono = str(dono or "").strip()
        repositorio = str(repositorio or "").strip()
        if not dono or not repositorio:
            raise ValueError("O repositório privado de código é inválido.")

        chave = self._get(
            f"/repos/{urllib.parse.quote(dono, safe='')}/"
            f"{urllib.parse.quote(repositorio, safe='')}/actions/secrets/public-key"
        )
        if not isinstance(chave, dict):
            raise RuntimeError(
                "Não foi possível obter a chave pública de Actions Secrets "
                f"(HTTP {self.ultimo_status_http or 'sem resposta'})."
            )
        try:
            from nacl.public import PublicKey, SealedBox

            chave_bytes = base64.b64decode(chave["key"], validate=True)
            cifrado = SealedBox(PublicKey(chave_bytes)).encrypt(token.encode("utf-8"))
            valor_cifrado = base64.b64encode(cifrado).decode("ascii")
        except (KeyError, ValueError, TypeError) as exc:
            raise RuntimeError("A chave pública do GitHub é inválida.") from exc
        except ImportError as exc:
            raise RuntimeError(
                "PyNaCl não está instalado; não é possível cifrar o secret do Actions."
            ) from exc

        endpoint = (
            f"/repos/{urllib.parse.quote(dono, safe='')}/"
            f"{urllib.parse.quote(repositorio, safe='')}/actions/secrets/"
            "RELEASE_EXTERN_TOKEN"
        )
        resultado = self._put(
            endpoint,
            {
                "encrypted_value": valor_cifrado,
                "key_id": str(chave.get("key_id", "")),
            },
        )
        if resultado is None:
            raise RuntimeError(
                "O GitHub recusou a gravação do secret RELEASE_EXTERN_TOKEN "
                f"(HTTP {self.ultimo_status_http or 'sem resposta'})."
            )
        return True

    def listar_repositorios(self) -> list[dict]:
        dados = self._get("/user/repos?per_page=50&sort=updated")

        return dados if isinstance(dados, list) else []

    def repositorio_existe(self, login: str, nome: str) -> bool:
        return self._get(f"/repos/{login}/{nome}") is not None

    def deletar_repositorio(self, login: str, nome: str) -> bool:
        """Apaga um repositório remoto do GitHub após confirmação da UI."""
        self.validar_scopes({"delete_repo"})
        login = urllib.parse.quote(login.strip(), safe="")
        nome = urllib.parse.quote(nome.strip(), safe="")
        if not login or not nome:
            return False
        return self._delete(f"/repos/{login}/{nome}")
