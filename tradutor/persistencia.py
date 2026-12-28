"""Gravação segura dos arquivos persistidos (TXT, INI, JSON e páginas traduzidas)."""

import contextlib
import os
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

# Serializa os ciclos "ler, alterar, gravar" entre a interface e as threads de trabalho
LOCK_ARQUIVOS = threading.RLock()

_TENTATIVAS_SUBSTITUICAO = 5


def _substituir(origem: Path, destino: Path):
    """os.replace com novas tentativas: no Windows, antivírus e indexadores travam o destino por instantes."""
    for tentativa in range(1, _TENTATIVAS_SUBSTITUICAO + 1):
        try:
            os.replace(origem, destino)
            return
        except PermissionError:
            if tentativa == _TENTATIVAS_SUBSTITUICAO:
                raise
            time.sleep(0.1 * tentativa)


@contextlib.contextmanager
def destino_atomico(caminho: Path):
    """Entrega um caminho temporário que só substitui o destino se o bloco terminar sem erro."""
    # O sufixo .tmp impede que o arquivo parcial seja contado como página concluída
    temporario = caminho.with_name(f"{caminho.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        yield temporario
        _substituir(temporario, caminho)
    finally:
        temporario.unlink(missing_ok=True)


def escrever_texto_atomico(caminho: Path, texto: str):
    with destino_atomico(caminho) as temporario:
        temporario.write_text(texto, encoding="utf-8")


def escrever_bytes_atomico(caminho: Path, dados: bytes):
    with destino_atomico(caminho) as temporario:
        temporario.write_bytes(dados)


def copiar_atomico(origem: Path, destino: Path):
    with destino_atomico(destino) as temporario:
        shutil.copy2(origem, temporario)


def anexar_texto_atomico(caminho: Path, texto: str):
    with LOCK_ARQUIVOS:
        anterior = caminho.read_text(encoding="utf-8") if caminho.exists() else ""
        escrever_texto_atomico(caminho, anterior + texto)


def preservar_arquivo_invalido(caminho: Path) -> Path:
    """Renomeia um arquivo ilegível para que ele não seja sobrescrito pelos valores padrão."""
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    destino = caminho.with_name(f"{caminho.name}.invalido-{carimbo}")
    _substituir(caminho, destino)
    return destino
