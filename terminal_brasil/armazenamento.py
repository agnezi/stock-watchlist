"""Watchlists e cache em disco, em arquivos separados."""
import json
import os
import pathlib
import tempfile
import time
from dataclasses import asdict, dataclass, field

import platformdirs

from .modelo import Leitura

PRINCIPAIS = (
    ("PETR4.SA", "Petrobras"), ("VALE3.SA", "Vale"), ("ITUB4.SA", "Itaú"), ("BBAS3.SA", "Banco do Brasil"),
    ("WEGE3.SA", "WEG"), ("EMBJ3.SA", "Embraer"), ("MGLU3.SA", "Magazine Luiza"),
)


@dataclass
class Ativo:
    simbolo: str
    nome: str


@dataclass
class Lista:
    nome: str
    ativos: list[Ativo] = field(default_factory=list)


@dataclass
class Listas:
    listas: list[Lista]
    indice: int = 0

    @classmethod
    def iniciais(cls) -> "Listas":
        return cls([Lista("Principais", [Ativo(s, n) for s, n in PRINCIPAIS])])

    @property
    def atual(self) -> Lista:
        return self.listas[self.indice]

    def _nome_valido(self, nome: str, ignorar: Lista | None = None) -> str:
        nome = " ".join(nome.split())
        if not nome:
            raise ValueError("Dê um nome para a lista.")
        if any(l.nome.casefold() == nome.casefold() for l in self.listas if l is not ignorar):
            raise ValueError(f"Já existe uma lista chamada {nome}.")
        return nome

    def criar(self, nome: str) -> None:
        self.listas.append(Lista(self._nome_valido(nome)))
        self.indice = len(self.listas) - 1

    def renomear(self, nome: str, indice: int | None = None) -> None:
        lista = self.listas[self.indice if indice is None else indice]
        lista.nome = self._nome_valido(nome, ignorar=lista)

    def apagar(self, indice: int | None = None) -> None:
        indice = self.indice if indice is None else indice
        if len(self.listas) == 1:
            raise ValueError("Esta é a única lista. Crie outra antes de apagar.")
        del self.listas[indice]
        if indice <= self.indice:
            self.indice = max(0, self.indice - 1)

    def trocar(self, passo: int) -> None:
        self.indice = (self.indice + passo) % len(self.listas)

    def adicionar(self, simbolo: str, nome: str) -> None:
        if any(a.simbolo == simbolo for a in self.atual.ativos):
            raise ValueError(f"{simbolo} já está na lista {self.atual.nome}.")
        self.atual.ativos.append(Ativo(simbolo, nome))

    def remover(self, simbolo: str) -> None:
        self.atual.ativos = [a for a in self.atual.ativos if a.simbolo != simbolo]


class Armazem:
    def __init__(self, pasta: pathlib.Path | str | None = None):
        self.pasta = pathlib.Path(pasta or platformdirs.user_data_dir("terminal-brasil", appauthor=False))
        self.arq_listas = self.pasta / "watchlists.json"
        self.arq_cache = self.pasta / "cache.json"

    def _gravar(self, destino: pathlib.Path, dados: object) -> None:
        """Escreve ao lado e troca no fim: uma queda no meio não estraga o arquivo antigo."""
        self.pasta.mkdir(parents=True, exist_ok=True)
        fd, temporario = tempfile.mkstemp(dir=self.pasta, prefix=destino.name, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(dados, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporario, destino)
        except BaseException:
            pathlib.Path(temporario).unlink(missing_ok=True)
            raise

    def salvar_listas(self, listas: Listas) -> None:
        self._gravar(self.arq_listas, asdict(listas))

    def carregar_listas(self) -> Listas:
        try:
            d = json.loads(self.arq_listas.read_text(encoding="utf-8"))
            listas = [Lista(l["nome"], [Ativo(**a) for a in l["ativos"]]) for l in d["listas"]]
            if not listas:
                raise ValueError("arquivo sem listas")
            return Listas(listas, min(max(int(d["indice"]), 0), len(listas) - 1))
        except FileNotFoundError:
            return Listas.iniciais()
        except (ValueError, KeyError, TypeError):
            # O arquivo é do usuário: guarda uma cópia em vez de sobrescrever.
            self.arq_listas.rename(self.arq_listas.with_name(f"watchlists.json.corrompido-{int(time.time())}"))
            return Listas.iniciais()

    def salvar_cache(self, leituras: dict[str, Leitura]) -> None:
        self._gravar(self.arq_cache, [l.para_dict() for l in leituras.values()])

    def carregar_cache(self) -> dict[str, Leitura]:
        try:
            lidas = [Leitura.de_dict(d) for d in json.loads(self.arq_cache.read_text(encoding="utf-8"))]
            return {l.chave: l for l in lidas}
        except (OSError, ValueError, KeyError, TypeError):
            return {}
