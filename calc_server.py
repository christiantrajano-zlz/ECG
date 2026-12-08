#!/usr/bin/env python3
"""Servidor de cálculo ECG MI / MR (MCP).

Expõe como ferramentas as três contas do protocolo ECG MI / MR: GRACE clássico por
tabela, Sgarbossa (clássico e modificado) e QTc. Quem calcula são os mesmos scripts da
skill, copiados sem alteração. Eles podem ficar ao lado deste arquivo ou na pasta calc/.
Ao ser carregado, este módulo confere o SHA-256 de cada cópia com os valores esperados,
escritos abaixo, e para se algum diferir.

O servidor não guarda nada: não tem banco de dados, não escreve arquivos e não registra
o conteúdo das chamadas. Recebe números e devolve números.

Uso local:      python3 calc_server.py
Em outra rede:  HOST=0.0.0.0 PORT=8000 ALLOWED_HOSTS=calc.exemplo.org python3 calc_server.py
Endereço MCP:   http://<host>:<porta>/mcp   (transporte streamable HTTP)
Hospedagem em plataforma (Vercel e similares): ver app.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import sys
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
SERVER_VERSION = 'v0.8-rc5'
SERVER_NAME = 'ecg-mi-mr-calc'

# SHA-256 dos scripts da skill v0.8-rc5 (linhas scripts/... do MANIFEST.txt da skill).
# Ficam aqui, e não em arquivo à parte, para que a conferência não dependa de a
# hospedagem incluir arquivos que não são Python.
EXPECTED_SHA256 = {
    'grace_classic.py': '9c3c60fca0f16aaceddec615832ae3169f1516e05d4f74e0eeb218cd2c05cd0e',
    'qtc.py': '0bc3975f11ccb71c7bcea43c1ad06452bd54ffedc2e5374806cef2b8f318f554',
    'sgarbossa.py': '94576147ea9ae4e6805c2de6f35f5a613e3dea6e834a230c4b504102494f4e3b',
}


def find_calc_dir() -> pathlib.Path:
    """Pasta em que estão os três scripts: calc/ ou a própria pasta deste arquivo."""
    for folder in (HERE / 'calc', HERE):
        if all((folder / name).is_file() for name in EXPECTED_SHA256):
            return folder
    raise SystemExit('Scripts de cálculo não encontrados: grace_classic.py, qtc.py e '
                     'sgarbossa.py devem estar ao lado de calc_server.py ou na pasta calc/.')


def check_integrity(folder: pathlib.Path) -> dict[str, str]:
    """Confere cada script com o SHA-256 esperado. Para o processo se houver diferença."""
    for name, digest in EXPECTED_SHA256.items():
        actual = hashlib.sha256((folder / name).read_bytes()).hexdigest()
        if actual != digest:
            raise SystemExit('Integridade: ' + name + ' difere do SHA-256 esperado. '
                             'Servidor não iniciado.')
    return dict(EXPECTED_SHA256)


CALC = find_calc_dir()
HASHES = check_integrity(CALC)
sys.path.insert(0, str(CALC))
import grace_classic  # noqa: E402
import qtc  # noqa: E402
import sgarbossa  # noqa: E402

for _module in (grace_classic, qtc, sgarbossa):
    if _module.SCRIPT_VERSION != SERVER_VERSION:
        raise SystemExit('Versão do script ' + _module.__name__ + ' (' + _module.SCRIPT_VERSION
                         + ') difere da versão do servidor (' + SERVER_VERSION + ').')

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from mcp.types import CallToolResult, TextContent, ToolAnnotations  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402

ORIGIN_LINE = ('Origem: calculado pela ferramenta de cálculo (servidor ' + SERVER_NAME + ' '
               + SERVER_VERSION + '). Colar o relato acima sem alteração.')
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                            idempotent_hint=True, open_world_hint=False)
NO_HEADER_CHECK = TransportSecuritySettings(enable_dns_rebinding_protection=False,
                                            allowed_hosts=[], allowed_origins=[])


def answer(run, dados: Any) -> CallToolResult:
    """Chama o script com o objeto recebido, sem converter tipos, e monta a resposta."""
    try:
        text_in = json.dumps(dados, ensure_ascii=False)
    except (TypeError, ValueError):
        text_in = 'null'
    out, code = run(text_in)
    if code == 0:
        text = '\n'.join(out['report_pt']) + '\n\n' + ORIGIN_LINE
    else:
        text = ('ENTRADA INVÁLIDA: nenhum resultado calculado.\nErro: ' + str(out.get('error'))
                + '\n' + str(out.get('message')))
    return CallToolResult(content=[TextContent(type='text', text=text)],
                          structured_content=out, is_error=False)


def build_server() -> MCPServer:
    """Monta um servidor MCP novo, com as quatro ferramentas."""
    server = MCPServer(
        SERVER_NAME,
        title='ECG MI / MR - contas',
        description='GRACE clássico por tabela, Sgarbossa clássico e modificado e QTc, '
                    'calculados pelos scripts do protocolo ECG MI / MR.',
        instructions=(
            'Ferramentas de cálculo do protocolo ECG MI / MR. Elas conferem a conta, não a '
            'medida, e não leem ECG. Passar somente valores informados pelo médico, '
            'impressos pelo aparelho ou lidos na imagem; dado ausente é omitido ou vai como '
            'null, nunca presumido. Colar o relato devolvido sem alteração. Se a resposta '
            'for ENTRADA INVÁLIDA, relatar o erro e não estimar o resultado.'),
        version=SERVER_VERSION,
        log_level='WARNING',
    )

    @server.tool(
        name='grace_classic', title='GRACE clássico por tabela', annotations=READ_ONLY,
        description=(
            'GRACE clássico de oito variáveis por tabela (nomograma). Não é GRACE 2.0 e não '
            'devolve percentual de mortalidade. Campos de "dados": age_years, '
            'heart_rate_bpm, sbp_mmhg, creatinine_mg_dl (números); killip ("I" a "IV" ou 1 '
            'a 4); cardiac_arrest_at_presentation, st_deviation, '
            'cardiac_biomarkers_elevated (true ou false). Campo desconhecido: omitir ou '
            'null, nunca zero nem false.'))
    def grace_tool(dados: dict[str, Any]) -> CallToolResult:
        return answer(grace_classic.run, dados)

    @server.tool(
        name='sgarbossa', title='Sgarbossa clássico e modificado', annotations=READ_ONLY,
        description=(
            'Critérios de Sgarbossa clássico e modificado (Smith) a partir de medidas. '
            'Campos de "dados": rhythm ("lbbb" ou "ventricular_paced"); measurement_source '
            '("manual" = médico, "device" = aparelho, "model_image" = lidas pelo modelo na '
            'imagem, "mixed" = médico e aparelho); leads: lista de objetos com lead (I, II, '
            'III, aVR, aVL, aVF, V1 a V6), qrs_polarity ("positive" ou "negative"), st_mm e '
            's_mm em milímetros ou st_mv e s_mv em milivolts (uma unidade por medida), e, '
            'opcional, measurement_reliable (false = não usar a derivação; omitir quando '
            'ninguém informou); context opcional: potassium_meq_l, heart_rate_bpm, '
            'dbp_mmhg, pulmonary_edema_ventilatory_support.'))
    def sgarbossa_tool(dados: dict[str, Any]) -> CallToolResult:
        return answer(sgarbossa.run, dados)

    @server.tool(
        name='qtc', title='QTc por quatro fórmulas', annotations=READ_ONLY,
        description=(
            'QTc por Bazett, Fridericia, Framingham e Hodges. Não mede o QT. Campos de '
            '"dados": qt_ms e um entre rr_ms e heart_rate_bpm. Para a classificação pelo '
            'limite de referência de adultos, informar também qrs_ms, sex ("male" ou '
            '"female") e qt_source ("device" = aparelho, "manual" = médico, "model_image" = '
            'lido pelo modelo na imagem). Sem esses campos, o relato diz que não há '
            'classificação e por quê; não classificar por conta própria.'))
    def qtc_tool(dados: dict[str, Any]) -> CallToolResult:
        return answer(qtc.run, dados)

    @server.tool(
        name='info', title='Versão e integridade do servidor', annotations=READ_ONLY,
        description='Versão do servidor e SHA-256 dos três scripts em uso. Não recebe dados.')
    def info_tool() -> dict[str, Any]:
        return {'server': SERVER_NAME, 'version': SERVER_VERSION, 'scripts_sha256': HASHES,
                'stores_data': False}

    @server.custom_route('/health', methods=['GET'])
    async def health(request):
        return JSONResponse({'status': 'ok', 'server': SERVER_NAME, 'version': SERVER_VERSION})

    return server


def build_app(transport_security: TransportSecuritySettings | None = NO_HEADER_CHECK):
    """Aplicação ASGI nova e sem estado. Usada por app.py, uma por requisição."""
    return build_server().streamable_http_app(stateless_http=True, json_response=True,
                                              transport_security=transport_security)


def security_settings(host: str):
    """Regras de cabeçalho Host para o modo de linha de comando."""
    allowed = [h.strip() for h in os.environ.get('ALLOWED_HOSTS', '').split(',') if h.strip()]
    if allowed:
        origins = [scheme + h for h in allowed for scheme in ('https://', 'http://')]
        return TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                         allowed_hosts=allowed, allowed_origins=origins)
    if host in ('127.0.0.1', 'localhost', '::1'):
        return None    # padrão do SDK: só aceita chamadas locais
    if os.environ.get('ALLOW_ANY_HOST') == '1':
        return NO_HEADER_CHECK
    raise SystemExit('Em endereço que não é local, defina ALLOWED_HOSTS com o nome público do '
                     'servidor (por exemplo calc.exemplo.org), ou ALLOW_ANY_HOST=1.')


def main() -> None:
    host = os.environ.get('HOST', '127.0.0.1')
    port = int(os.environ.get('PORT', '8000'))
    kwargs = {'host': host, 'port': port, 'stateless_http': True, 'json_response': True}
    security = security_settings(host)
    if security is not None:
        kwargs['transport_security'] = security
    build_server().run(transport='streamable-http', **kwargs)


if __name__ == '__main__':
    main()
