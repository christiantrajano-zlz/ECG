"""Entrada para hospedagem em plataforma (Vercel e outros serviços que rodam ASGI).

A plataforma procura a variável `app` neste arquivo. Cada requisição é atendida por um
servidor MCP novo e sem estado, criado e encerrado dentro da própria requisição. Assim o
servidor não depende de a plataforma manter um processo vivo entre chamadas.

Endereço MCP: https://<seu-endereço>/mcp        Verificação: https://<seu-endereço>/health

Variável de ambiente opcional:
  ALLOWED_HOSTS  nomes aceitos no cabeçalho Host, separados por vírgula
                 (por exemplo: calc.exemplo.org,meu-projeto.vercel.app).
                 Se definida, chamadas com outro nome recebem 421.
"""
from __future__ import annotations

import os

from fastapi import FastAPI

import calc_server


MCP_PATH = '/mcp'


def _allowed_hosts() -> set[str]:
    raw = os.environ.get('ALLOWED_HOSTS', '')
    return {h.strip().lower() for h in raw.split(',') if h.strip()}


class PerRequestMCP:
    """Aplicação ASGI que monta um servidor MCP novo para cada requisição HTTP."""

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return
        allowed = _allowed_hosts()
        if allowed:
            host = dict(scope.get('headers') or []).get(b'host', b'').decode('latin-1').lower()
            if host not in allowed and host.split(':')[0] not in allowed:
                await send({'type': 'http.response.start', 'status': 421,
                            'headers': [(b'content-type', b'text/plain; charset=utf-8')]})
                await send({'type': 'http.response.body', 'body': b'Invalid Host header'})
                return
        # GET em /mcp abriria um canal de eventos que fica aberto sem nada a enviar: em
        # plataforma sem processo vivo, isso prende a função até o tempo limite. O
        # protocolo MCP permite responder 405 quando o servidor não oferece esse canal.
        if scope.get('method') == 'GET' and scope.get('path', '').rstrip('/') == MCP_PATH:
            await send({'type': 'http.response.start', 'status': 405,
                        'headers': [(b'allow', b'POST'),
                                    (b'content-type', b'text/plain; charset=utf-8')]})
            await send({'type': 'http.response.body', 'body': b'Method Not Allowed: use POST'})
            return
        inner = calc_server.build_app()
        async with inner.router.lifespan_context(inner):
            await inner(scope, receive, send)


app = FastAPI(title='ECG MI / MR - servidor de calculo', version=calc_server.SERVER_VERSION,
              docs_url=None, redoc_url=None, openapi_url=None)
app.mount('/', PerRequestMCP())
