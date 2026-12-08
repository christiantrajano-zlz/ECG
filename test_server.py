#!/usr/bin/env python3
"""Teste do servidor de cálculo: compara cada ferramenta com o script correspondente.

Uso: python3 test_server.py

Rodadas:
1. em memória;
2. por HTTP, com `python3 calc_server.py` (modo de linha de comando);
3. por HTTP, com `uvicorn app:app --lifespan off` (entrada de hospedagem, sem os eventos
   de partida que algumas plataformas não enviam);
4. chamando `app` direto, cada requisição em um laço de eventos novo (como em funções
   que são congeladas e reaproveitadas);
5. regra do cabeçalho Host com ALLOWED_HOSTS;
6. GET em /mcp na entrada de hospedagem: resposta 405 imediata, sem canal aberto.
"""
from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import calc_server as srv  # noqa: E402  (confere a integridade ao importar)
import grace_classic  # noqa: E402
import killip  # noqa: E402
import qtc  # noqa: E402
import sgarbossa  # noqa: E402
from mcp import Client  # noqa: E402

CASES = [
    ('grace_classic', grace_classic.run,
     {'age_years': 64, 'heart_rate_bpm': 88, 'sbp_mmhg': 135, 'creatinine_mg_dl': 0.9,
      'killip': 'I', 'cardiac_arrest_at_presentation': False, 'st_deviation': False,
      'cardiac_biomarkers_elevated': True}),
    ('grace_classic', grace_classic.run, {'age_years': 81, 'heart_rate_bpm': 120}),
    ('grace_classic', grace_classic.run,
     {'age_years': 77, 'heart_rate_bpm': 92, 'sbp_mmhg': 141, 'creatinine_mg_dl': 1.3,
      'killip': 'II', 'killip_source': 'program', 'cardiac_arrest_at_presentation': False,
      'st_deviation': True, 'cardiac_biomarkers_elevated': False}),
    ('grace_classic', grace_classic.run, {'age_years': 70, 'killip_source': 'program'}),  # inválido
    ('grace_classic', grace_classic.run, {'age_years': True}),                 # inválido
    ('killip', killip.run, {}),
    ('killip', killip.run,
     {'sbp_mmhg': 141, 'hypoperfusion': False, 'acute_pulmonary_edema': False,
      'rales': 'up_to_half', 'jugular_distension': True}),
    ('killip', killip.run,
     {'sbp_mmhg': 76, 'hypoperfusion': True,
      'hypoperfusion_signs': ['cold_clammy_skin', 'altered_mental_status']}),
    ('killip', killip.run, {'sbp_mmhg': 133, 'rales': 'none'}),
    ('killip', killip.run, {'sbp_mmhg': 108, 'shock_on_vasopressor': True}),
    ('killip', killip.run, {'rales': 'bases'}),                                # inválido
    ('killip', killip.run, {'hypoperfusion_signs': ['cyanosis']}),             # inválido
    ('grace_classic', grace_classic.run, {'creatinine_mg_dl': '1,2'}),         # inválido
    ('sgarbossa', sgarbossa.run,
     {'rhythm': 'lbbb', 'measurement_source': 'model_image', 'leads': [
         {'lead': 'V1', 'qrs_polarity': 'negative', 'st_mm': 2.5, 's_mm': 22},
         {'lead': 'V2', 'qrs_polarity': 'negative', 'st_mv': 0.45, 's_mv': 1.5},
         {'lead': 'V6', 'qrs_polarity': 'positive', 'st_mm': -1.5, 's_mm': None},
         {'lead': 'aVR', 'qrs_polarity': 'negative', 'measurement_reliable': False}]}),
    ('sgarbossa', sgarbossa.run,
     {'rhythm': 'ventricular_paced', 'measurement_source': 'device', 'leads': [
         {'lead': 'III', 'qrs_polarity': 'negative', 'st_mm': 1, 's_mm': 3,
          'measurement_reliable': True}]}),
    ('sgarbossa', sgarbossa.run, {'rhythm': 'sinus', 'leads': []}),            # inválido
    ('sgarbossa', sgarbossa.run,
     {'rhythm': 'lbbb', 'leads': [{'lead': 'V2', 'qrs_polarity': 'negative', 'st_mm': 3,
                                   'st_mv': 0.3, 's_mm': 10}]}),               # inválido
    ('qtc', qtc.run, {'qt_ms': 412, 'heart_rate_bpm': 54, 'qrs_ms': 132}),
    ('qtc', qtc.run, {'qt_ms': 380, 'heart_rate_bpm': 120, 'qrs_ms': 100, 'sex': 'male',
                      'qt_source': 'device'}),
    ('qtc', qtc.run, {'qt_ms': 360, 'rr_ms': 600, 'sex': 'female', 'qt_source': 'model_image'}),
    ('qtc', qtc.run, {'qt_ms': 400}),                                          # inválido
    ('qtc', qtc.run, {'qt_ms': 400, 'heart_rate_bpm': 70, 'sex': 'F'}),        # inválido
]


async def check(client, label):
    listed = await client.list_tools()
    names = sorted(t.name for t in listed.tools)
    assert names == ['grace_classic', 'info', 'killip', 'qtc', 'sgarbossa'], names
    for tool in listed.tools:
        a = tool.annotations
        assert a.read_only_hint is True and a.destructive_hint is False, tool.name
    for name, run, dados in CASES:
        expected, code = run(json.dumps(dados))
        result = await client.call_tool(name, {'dados': dados})
        assert result.is_error is not True, (name, dados)
        assert result.structured_content == expected, (label, name, dados)
        text = result.content[0].text
        if code == 0:
            assert text == '\n'.join(expected['report_pt']) + '\n\n' + srv.ORIGIN_LINE, \
                (label, name)
            assert text.endswith('(servidor ' + srv.SERVER_NAME + ' ' + srv.SERVER_VERSION + ').')
            assert 'Colar' not in srv.ORIGIN_LINE
        else:
            assert text.startswith('ENTRADA INVÁLIDA: nenhum resultado calculado.'), (label, name)
            assert 'report_pt' not in result.structured_content
    info = await client.call_tool('info', {})
    assert info.structured_content['scripts_sha256'] == srv.HASHES
    assert info.structured_content['version'] == srv.SERVER_VERSION
    assert sorted(info.structured_content['scripts_sha256']) == [
        'grace_classic.py', 'killip.py', 'qtc.py', 'sgarbossa.py']
    print(label + ': ' + str(len(CASES)) + ' casos iguais aos scripts; 5 ferramentas')


def free_port() -> int:
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class Running:
    """Sobe um processo servidor e espera /health responder."""

    def __init__(self, command, extra_env=None):
        self.port = free_port()
        env = dict(os.environ, HOST='127.0.0.1', PORT=str(self.port),
                   PYTHONDONTWRITEBYTECODE='1')
        env.pop('ALLOWED_HOSTS', None)
        env.update(extra_env or {})
        self.base = 'http://127.0.0.1:' + str(self.port)
        self.proc = subprocess.Popen([c.replace('{port}', str(self.port)) for c in command],
                                     cwd=HERE, env=env, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True)
        self.log = ''

    def __enter__(self):
        for _ in range(150):
            try:
                with urllib.request.urlopen(self.base + '/health', timeout=1) as r:
                    health = json.load(r)
                assert health == {'status': 'ok', 'server': srv.SERVER_NAME,
                                  'version': srv.SERVER_VERSION}, health
                return self
            except urllib.error.HTTPError:
                return self
            except OSError:
                if self.proc.poll() is not None:
                    raise SystemExit('servidor não iniciou:\n' + self.proc.stdout.read())
                time.sleep(0.1)
        raise SystemExit('servidor não respondeu em /health')

    def __exit__(self, *exc):
        self.proc.terminate()
        self.log = self.proc.communicate(timeout=10)[0]


def no_input_in_log(log, label):
    for marker in ('creatinine', 'qt_ms', 'st_mm', 'age_years', '"dados"'):
        assert marker not in log, label + ': o registro do servidor contém dado de entrada'


async def over_http(command, label, extra_env=None):
    with Running(command, extra_env) as running:
        async with Client(running.base + '/mcp') as client:
            await check(client, label)
    no_input_in_log(running.log, label)


def post(base, payload, host=None):
    headers = {'Content-Type': 'application/json',
               'Accept': 'application/json, text/event-stream'}
    if host:
        headers['Host'] = host
    req = urllib.request.Request(base + '/mcp', data=json.dumps(payload).encode(),
                                 headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


CALL = {'jsonrpc': '2.0', 'id': 7, 'method': 'tools/call',
        'params': {'name': 'qtc', 'arguments': {'dados': {
            'qt_ms': 380, 'heart_rate_bpm': 120, 'qrs_ms': 100, 'sex': 'male',
            'qt_source': 'device'}}}}


def host_rule():
    command = [sys.executable, '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1',
               '--port', '{port}', '--lifespan', 'off', '--log-level', 'warning']
    with Running(command, {'ALLOWED_HOSTS': 'calc.exemplo.org, outro.exemplo.org'}) as running:
        ok, body = post(running.base, CALL, host='calc.exemplo.org')
        bad, _ = post(running.base, CALL, host='invasor.exemplo.net')
        with_port, _ = post(running.base, CALL, host='outro.exemplo.org:443')
    assert ok == 200 and json.loads(body)['result']['structuredContent']['classification'] \
        == 'above_reference_limit', (ok, body[:200])
    assert bad == 421 and with_port == 200, (bad, with_port)
    print('cabeçalho Host: aceito na lista (200), recusado fora dela (421)')


def get_rule():
    command = [sys.executable, '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1',
               '--port', '{port}', '--lifespan', 'off', '--log-level', 'warning']
    with Running(command) as running:
        results = []
        for path in ('/mcp', '/mcp/'):
            req = urllib.request.Request(running.base + path,
                                         headers={'Accept': 'text/event-stream'})
            started = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    status, allow = r.status, r.headers.get('Allow')
            except urllib.error.HTTPError as e:
                status, allow = e.code, e.headers.get('Allow')
            results.append((path, status, allow, time.monotonic() - started))
        after, body = post(running.base, CALL)
        with urllib.request.urlopen(running.base + '/health', timeout=5) as r:
            health = r.status
    for path, status, allow, elapsed in results:
        assert status == 405 and allow == 'POST' and elapsed < 2, (path, status, allow, elapsed)
    assert after == 200 and 'structuredContent' in json.loads(body)['result'], (after, body[:200])
    assert health == 200, health
    print('GET em /mcp: 405 imediato; POST e /health seguem respondendo (200)')


async def asgi_call(app, payload):
    """Uma requisição POST /mcp entregue direto à aplicação ASGI."""
    body = json.dumps(payload).encode()
    scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.3'},
             'http_version': '1.1', 'method': 'POST', 'scheme': 'https', 'path': '/mcp',
             'raw_path': b'/mcp', 'query_string': b'', 'root_path': '',
             'headers': [(b'host', b'qualquer.exemplo.org'),
                         (b'content-type', b'application/json'),
                         (b'accept', b'application/json, text/event-stream'),
                         (b'content-length', str(len(body)).encode())],
             'client': ('203.0.113.9', 50000), 'server': ('qualquer.exemplo.org', 443)}
    delivered = False
    never = asyncio.Event()

    async def receive():
        nonlocal delivered
        if not delivered:
            delivered = True
            return {'type': 'http.request', 'body': body, 'more_body': False}
        await never.wait()

    out = {'status': None, 'body': b''}

    async def send(message):
        if message['type'] == 'http.response.start':
            out['status'] = message['status']
        elif message['type'] == 'http.response.body':
            out['body'] += message.get('body', b'')

    await app(scope, receive, send)
    return out['status'], out['body'].decode()


def fresh_loop_per_request():
    import app as entry
    expected, _ = qtc.run(json.dumps(CALL['params']['arguments']['dados']))
    for round_number in range(5):
        status, body = asyncio.run(asgi_call(entry.app, dict(CALL, id=round_number)))
        assert status == 200, (status, body[:300])
        result = json.loads(body)['result']
        assert result['structuredContent'] == expected, round_number

    async def burst():
        return await asyncio.gather(*[asgi_call(entry.app, dict(CALL, id=100 + i))
                                      for i in range(20)])
    for status, body in asyncio.run(burst()):
        assert status == 200 and json.loads(body)['result']['structuredContent'] == expected
    print('entrada de hospedagem: 5 requisições em laços de eventos separados e 20 '
          'simultâneas, iguais ao script')


if __name__ == '__main__':
    async def in_memory():
        async with Client(srv.build_server()) as client:
            await check(client, 'em memória')
    asyncio.run(in_memory())
    asyncio.run(over_http([sys.executable, 'calc_server.py'], 'HTTP, linha de comando'))
    asyncio.run(over_http([sys.executable, '-m', 'uvicorn', 'app:app', '--host', '127.0.0.1',
                           '--port', '{port}', '--lifespan', 'off', '--log-level', 'warning'],
                          'HTTP, entrada de hospedagem sem eventos de partida'))
    fresh_loop_per_request()
    host_rule()
    get_rule()
    print('OK')
