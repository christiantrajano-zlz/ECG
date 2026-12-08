#!/usr/bin/env python3
"""GRACE clássico de oito variáveis por tabela (nomograma). NÃO é GRACE 2.0.

Pontos: nomograma de Granger et al., Arch Intern Med 2003;163:2345-2353, como
reproduzido na diretriz AHA/ACC de SCA sem supra (2014) e no Anexo 1 do
protocolo brasileiro de síndromes coronarianas agudas.

Regras desta implementação (ECG MI / MR v0.8):
- O escore só é final quando as OITO variáveis são explícitas. Com faltantes,
  devolve um subtotal, que é um limite inferior matemático.
- Não calcula percentual de mortalidade.
- Faixas contíguas com o limite inferior incluído, porque o nomograma impresso
  se sobrepõe em 80 mmHg, 50 bpm e 30 anos e deixa 4,0 mg/dL sem faixa:
  80 mmHg -> 53; 50 bpm -> 3; 30 anos -> 8; 4,0 mg/dL -> 28.
- Zero é aceito como no nomograma: FC = 0 cai em "<=50" (0 ponto) e PAS = 0 cai
  em "<=80" (58 pontos). O resultado traz um aviso se não houver parada informada.
- Guardas de digitação (NÃO fazem parte do GRACE): idade 18-125 anos, FC <= 300,
  PAS <= 350, creatinina <= 30 mg/dL. Valores não finitos (NaN, infinito) e
  chaves duplicadas no JSON são recusados.

Acrescentado na v0.8-rc4, sem mudar nenhum ponto nem estrato:
- "report_pt": relato pronto, em português, para ser colado sem alteração;
- o aviso fixo passou para o português.

Acrescentado na v0.8-rc6, sem mudar nenhum ponto nem estrato:
- "killip_source" (opcional): "physician" (classe informada pelo médico) ou "program"
  (classe devolvida por scripts/killip.py). Só muda a linha do Killip no relato.
"""
from __future__ import annotations

import argparse
import json
import math
import sys

SCRIPT_VERSION = 'v0.8-rc6'
MODEL = 'classical_GRACE_8_variable_points_NOT_GRACE_2_0'

FIELDS = (
    'age_years', 'heart_rate_bpm', 'sbp_mmhg', 'creatinine_mg_dl',
    'killip', 'cardiac_arrest_at_presentation', 'st_deviation',
    'cardiac_biomarkers_elevated',
)
NUMERIC = ('age_years', 'heart_rate_bpm', 'sbp_mmhg', 'creatinine_mg_dl')
OPTIONAL = ('killip_source',)
KILLIP_SOURCES = {'physician': 'informado pelo médico',
                  'program': 'classificado pelo programa de Killip'}

WARNING = ('Não infere OMI nem artéria culpada. Variável faltante não vale zero. '
           'Não atrasar o atendimento de emergência.')

LABELS = {
    'age_years': ('Idade', ' anos'),
    'heart_rate_bpm': ('FC', ' bpm'),
    'sbp_mmhg': ('PAS', ' mmHg'),
    'creatinine_mg_dl': ('Creatinina', ' mg/dL'),
    'killip': ('Killip', ''),
    'cardiac_arrest_at_presentation': ('Parada cardíaca na apresentação', ''),
    'st_deviation': ('Desvio de ST', ''),
    'cardiac_biomarkers_elevated': ('Marcador cardíaco elevado', ''),
}
RISK_LABELS = {
    'low': 'BAIXO (até 108)',
    'intermediate': 'INTERMEDIÁRIO (109 a 140)',
    'high': 'ALTO (acima de 140)',
    'certainly_high_if_completed': 'necessariamente ALTO se completado (subtotal acima de 140)',
    'undetermined': 'INDETERMINADO (faltam variáveis)',
}
RISK_MEANING = ('estrato de mortalidade hospitalar em SCA sem supra de ST '
                '(escore de admissão); não é percentual individual')


def _shown(key, val) -> str:
    """Valor informado, como aparece no relato."""
    if key == 'killip':
        arabic = {'1': 'I', '2': 'II', '3': 'III', '4': 'IV'}
        text = str(val).strip().upper()
        return arabic.get(text, text)
    if isinstance(val, bool):
        return 'sim' if val else 'não'
    return (repr(val) if isinstance(val, float) else str(val)).replace('.', ',')


def _age(age: float) -> int:
    if age < 18 or age > 125:
        raise ValueError('age_years out of validated adult context')
    for limit, pts in [(30, 0), (40, 8), (50, 25), (60, 41), (70, 58), (80, 75), (90, 91)]:
        if age < limit:
            return pts
    return 100


def _hr(hr: float) -> int:
    if hr < 0 or hr > 300:
        raise ValueError('heart_rate_bpm out of range')
    for limit, pts in [(50, 0), (70, 3), (90, 9), (110, 15), (150, 24), (200, 38)]:
        if hr < limit:
            return pts
    return 46


def _sbp(sbp: float) -> int:
    if sbp < 0 or sbp > 350:
        raise ValueError('sbp_mmhg out of range')
    for limit, pts in [(80, 58), (100, 53), (120, 43), (140, 34), (160, 24), (200, 10)]:
        if sbp < limit:
            return pts
    return 0


def _creat(c: float) -> int:
    if c < 0 or c > 30:
        raise ValueError('creatinine_mg_dl out of range')
    for limit, pts in [(0.4, 1), (0.8, 4), (1.2, 7), (1.6, 10), (2.0, 13), (4.0, 21)]:
        if c < limit:
            return pts
    return 28


def _killip(killip) -> int:
    vals = {'I': 0, 'II': 20, 'III': 39, 'IV': 59}
    arabic = {'1': 'I', '2': 'II', '3': 'III', '4': 'IV'}
    if isinstance(killip, bool):
        raise ValueError('killip must be I, II, III, IV (or 1-4), or null')
    if isinstance(killip, int):
        killip = str(killip)
    if not isinstance(killip, str):
        raise ValueError('killip must be I, II, III, IV (or 1-4), or null')
    key = killip.strip().upper()
    key = arabic.get(key, key)
    if key not in vals:
        raise ValueError('killip must be I, II, III, IV (or 1-4), or null')
    return vals[key]


def _boolean(b, pts: int, name: str) -> int:
    if type(b) is not bool:
        raise ValueError(name + ' must be true, false, or null')
    return pts if b else 0


def calculate(data: dict) -> dict:
    if not isinstance(data, dict):
        raise TypeError('Expected JSON object')
    unknown = set(data) - set(FIELDS) - set(OPTIONAL)
    if unknown:
        raise ValueError('Unexpected fields: ' + ','.join(sorted(unknown)))
    funcs = {
        'age_years': _age, 'heart_rate_bpm': _hr, 'sbp_mmhg': _sbp,
        'creatinine_mg_dl': _creat, 'killip': _killip,
        'cardiac_arrest_at_presentation':
            lambda x: _boolean(x, 39, 'cardiac_arrest_at_presentation'),
        'st_deviation': lambda x: _boolean(x, 28, 'st_deviation'),
        'cardiac_biomarkers_elevated':
            lambda x: _boolean(x, 14, 'cardiac_biomarkers_elevated'),
    }
    source = data.get('killip_source')
    if source is not None:
        if not isinstance(source, str) or source not in KILLIP_SOURCES:
            raise ValueError('killip_source must be "physician", "program" or null')
        if data.get('killip') is None:
            raise ValueError('killip_source informed without killip')
    points = {}
    missing = []
    for key in FIELDS:
        val = data.get(key)
        if val is None:
            missing.append(key)
            continue
        if key in NUMERIC:
            if isinstance(val, bool) or not isinstance(val, (float, int)):
                raise ValueError(key + ' must be a finite number or null')
            if not math.isfinite(val):
                raise ValueError(key + ' must be a finite number or null')
        points[key] = funcs[key](val)

    notes = []
    arrest = data.get('cardiac_arrest_at_presentation')
    for key, label in (('heart_rate_bpm', 'FC'), ('sbp_mmhg', 'PAS')):
        if key in points and data[key] == 0 and arrest is not True:
            notes.append(label + ' = 0 informada sem parada cardíaca na apresentação: '
                         'conferir o dado antes de usar o escore.')

    lower = sum(points.values())
    total = None if missing else lower
    if total is None:
        risk = 'certainly_high_if_completed' if lower > 140 else 'undetermined'
    else:
        risk = 'low' if total <= 108 else ('intermediate' if total <= 140 else 'high')
    report = ['GRACE CLÁSSICO POR TABELA - resultado do programa (ECG MI / MR '
              + SCRIPT_VERSION + ')']
    if missing:
        report.append('Situação: INCOMPLETO (' + str(len(points)) + ' de 8 variáveis); faltam: '
                      + ', '.join(LABELS[k][0] for k in missing))
    else:
        report.append('Situação: COMPLETO (8 de 8 variáveis)')
    report.append('Parcelas:')
    for key in FIELDS:
        label, unit = LABELS[key]
        if key in points:
            origin = (' (' + KILLIP_SOURCES[source] + ')'
                      if key == 'killip' and source is not None else '')
            report.append('- ' + label + ': ' + _shown(key, data[key]) + unit + origin
                          + ' -> ' + str(points[key]))
        else:
            report.append('- ' + label + ': não informado')
    if total is None:
        report.append('Subtotal documentado (limite inferior): ' + str(lower)
                      + ' pontos. Total não calculado.')
    else:
        report.append('Total: ' + str(total) + ' pontos')
    report.append('Estrato: ' + RISK_LABELS[risk])
    report.append('Significado: ' + RISK_MEANING + '.')
    report.append('Não é GRACE 2.0. Sem percentual de mortalidade.')
    if notes:
        report.append('Notas de entrada:')
        report += ['- ' + n for n in notes]
    report.append('Aviso: ' + WARNING)

    return {
        'model': MODEL,
        'script_version': SCRIPT_VERSION,
        'status': 'INCOMPLETE' if missing else 'COMPLETE',
        'component_points': points,
        'killip_source': source,
        'missing': missing,
        'documented_subtotal_lower_bound': lower,
        'total_score': total,
        'risk_class': risk,
        'risk_class_meaning': RISK_MEANING,
        'mortality_probability': None,
        'input_notes': notes,
        'warning': WARNING,
        'report_pt': report,
    }


def _reject_constant(name):
    raise ValueError('non-finite JSON constant not allowed: ' + name)


def _no_duplicates(pairs):
    d = {}
    for k, v in pairs:
        if k in d:
            raise ValueError('duplicate key: ' + k)
        d[k] = v
    return d


def run(json_text: str):
    """Calcula a partir de uma string JSON. Devolve (saída, código): 0 ou 2 (entrada inválida)."""
    try:
        data = json.loads(json_text, parse_constant=_reject_constant,
                          object_pairs_hook=_no_duplicates)
        return calculate(data), 0
    except (ValueError, TypeError) as e:
        return {
            'model': MODEL,
            'script_version': SCRIPT_VERSION,
            'status': 'INVALID_INPUT',
            'error': str(e),
            'message': 'Entrada inválida: nenhum escore calculado. Corrigir o dado; não estimar.',
        }, 2


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description='GRACE clássico por tabela; campos ausentes ou null = desconhecidos.')
    p.add_argument('json_data', help='objeto JSON em uma string')
    a = p.parse_args(argv)
    out, code = run(a.json_data)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return code


if __name__ == '__main__':
    sys.exit(main())
