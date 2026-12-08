#!/usr/bin/env python3
"""QT corrigido por quatro fórmulas, a partir de QT e de RR ou FC informados.

Este script não mede o QT. Ele só faz a conta, com RR em segundos.

Entrada (JSON): {"qt_ms": 360, "heart_rate_bpm": 100}
            ou  {"qt_ms": 360, "rr_ms": 600, "qrs_ms": 96,
                 "sex": "female", "qt_source": "device"}

Campos opcionais (v0.8-rc5), necessários para a classificação:
- "qrs_ms";
- "sex": "male" | "female";
- "qt_source": "device" (impresso pelo aparelho) | "manual" (medido pelo médico) |
  "model_image" (lido pelo modelo na imagem).

Fórmulas (QT em ms; RR em s; FC em bpm):
- Bazett:      QTc = QT / RR^(1/2)
- Fridericia:  QTc = QT / RR^(1/3)
- Framingham:  QTc = QT + 154 * (1 - RR)
- Hodges:      QTc = QT + 1,75 * (FC - 60)

Classificação (v0.8-rc5, aprovada pelo autor em 08/12/2026). Não é diagnóstico.
- Limite de referência de adultos: até 450 ms em homens e até 470 ms em mulheres
  (Diretriz da SBC sobre laudos eletrocardiográficos, 2022, seção 9.1.1.5).
- Fórmula: Bazett com FC de 60 a 90 bpm; fora dessa faixa, Framingham e Hodges, as
  fórmulas lineares que a mesma diretriz cita. Se as duas caírem em lados diferentes do
  limite, o resultado é "depende da fórmula".
- Alerta: QTc acima de 500 ms nas fórmulas usadas (AHA/ACCF 2010).
- A comparação usa o valor inteiro exibido, para que o relato seja coerente.
- Não há classificação quando falta o sexo, o QRS ou a origem do QT, quando o QRS é de
  120 ms ou mais, ou quando o QT foi lido pelo modelo na imagem.

Acrescentado na v0.8-rc4, sem mudar nenhuma fórmula:
- "qtc_ms_display": os quatro valores em milissegundos inteiros, arredondados pelo
  programa a partir do valor não arredondado (metade para cima);
- "report_pt": relato pronto, em português, para ser colado sem alteração.

Retirado na v0.8-rc6, sem mudar nenhuma fórmula nem a classificação:
- "qtc_ms" (os quatro valores com uma casa decimal) saiu da saída. Com ele, o mesmo
  número aparecia em duas formas, por exemplo 465 no relato e 465,1 em um cartão, e
  perto do limite as duas podiam parecer contraditórias. A saída traz só os inteiros,
  que são os usados na classificação. A função formulas() devolve os valores não
  arredondados para os testes.
"""
from __future__ import annotations

import argparse
import json
import math
import sys

SCRIPT_VERSION = 'v0.8-rc6'
MODEL = 'QTc_Bazett_Fridericia_Framingham_Hodges'
WARNING = ('O programa não mede o QT. A classificação, quando há, usa limites de referência '
           'de adultos e não é diagnóstico. QT medido em imagem sem grade visível não deve '
           'ser usado.')


def _shown(x) -> str:
    """Número com no máximo uma casa, em notação brasileira."""
    text = '%.1f' % x
    if text.endswith('.0'):
        text = text[:-2]
    return text.replace('.', ',')
KEYS = {'qt_ms', 'rr_ms', 'heart_rate_bpm', 'qrs_ms', 'sex', 'qt_source'}
SEXES = {'male': 'masculino', 'female': 'feminino'}
SEX_GROUP = {'male': 'homens', 'female': 'mulheres'}
QT_SOURCES = {'device': 'aparelho', 'manual': 'medida do médico',
              'model_image': 'lido pelo modelo na imagem'}
LIMIT_MS = {'male': 450, 'female': 470}   # SBC 2022, seção 9.1.1.5
ALERT_MS = 500                            # AHA/ACCF 2010
BAZETT_HR = (60, 90)                      # faixa de FC em que a SBC 2022 aceita Bazett
FORMULA_NAMES = {'bazett': 'Bazett', 'fridericia': 'Fridericia',
                 'framingham': 'Framingham', 'hodges': 'Hodges'}
SOURCES_TEXT = 'SBC 2022 (limites e fórmulas); AHA/ACCF 2010 (alerta de 500 ms)'
ALERT_TEXT = ('Alerta: QTc acima de 500 ms nas fórmulas usadas. A AHA/ACCF (2010) associa '
              'essa faixa a risco 2 a 3 vezes maior de torsades de pointes, com dados de QT '
              'longo congênito, e afirma que não há valor a partir do qual a arritmia seja '
              'certa.')


def _number(value, name, lo, hi, allow_none=False):
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + ' must be a finite number')
    if not math.isfinite(value):
        raise ValueError(name + ' must be a finite number')
    if value < lo or value > hi:
        raise ValueError(name + ' out of range')
    return value


def formulas(qt: float, rr: float, hr: float) -> dict:
    """QTc não arredondado, em ms. QT em ms; RR em s; FC em bpm."""
    return {
        'bazett': qt / math.sqrt(rr),
        'fridericia': qt / rr ** (1.0 / 3.0),
        'framingham': qt + 154.0 * (1.0 - rr),
        'hodges': qt + 1.75 * (hr - 60.0),
    }


def calculate(data: dict) -> dict:
    if not isinstance(data, dict):
        raise TypeError('Expected JSON object')
    unknown = set(data) - KEYS
    if unknown:
        raise ValueError('Unexpected fields: ' + ','.join(sorted(unknown)))
    qt = _number(data.get('qt_ms'), 'qt_ms', 100, 1000)
    rr_ms = _number(data.get('rr_ms'), 'rr_ms', 200, 3000, allow_none=True)
    hr = _number(data.get('heart_rate_bpm'), 'heart_rate_bpm', 20, 300, allow_none=True)
    qrs = _number(data.get('qrs_ms'), 'qrs_ms', 40, 400, allow_none=True)
    sex = data.get('sex')
    if sex is not None and (not isinstance(sex, str) or sex not in SEXES):
        raise ValueError('sex must be "male", "female" or null')
    qt_source = data.get('qt_source')
    if qt_source is not None and (not isinstance(qt_source, str) or qt_source not in QT_SOURCES):
        raise ValueError('qt_source must be "device", "manual", "model_image" or null')
    if rr_ms is None and hr is None:
        raise ValueError('provide rr_ms or heart_rate_bpm')
    if rr_ms is not None and hr is not None:
        if abs(60000.0 / hr - rr_ms) > 0.05 * rr_ms:
            raise ValueError('rr_ms and heart_rate_bpm disagree by more than 5%; provide one')
    if rr_ms is None:
        rr_ms = 60000.0 / hr
    if hr is None:
        hr = 60000.0 / rr_ms
    rr = rr_ms / 1000.0

    notes = []
    if hr < BAZETT_HR[0] or hr > BAZETT_HR[1]:
        notes.append('FC fora de 60-90 bpm: o Bazett corrige demais em FC alta e de menos em '
                     'FC baixa; a SBC 2022 indica fórmulas lineares (Framingham, Hodges). '
                     'Informar qual fórmula foi usada.')
    if qrs is not None and qrs >= 120:
        notes.append('QRS >= 120 ms prolonga o QT sem prolongar a repolarização; '
                     'interpretar com cautela (módulo 06).')
    notes.append('Em ritmo irregular, usar a média de vários ciclos.')

    raw = formulas(qt, rr, hr)
    display = {k: int(math.floor(v + 0.5)) for k, v in raw.items()}
    names = (('bazett', 'Bazett'), ('fridericia', 'Fridericia'),
             ('framingham', 'Framingham'), ('hodges', 'Hodges'))
    # Classificação (v0.8-rc5)
    used = ['bazett'] if BAZETT_HR[0] <= hr <= BAZETT_HR[1] else ['framingham', 'hodges']
    reasons = []
    if sex is None:
        reasons.append('sexo não informado')
    if qt_source is None:
        reasons.append('origem do QT não informada')
    elif qt_source == 'model_image':
        reasons.append('QT lido pelo modelo na imagem')
    if qrs is None:
        reasons.append('QRS não informado')
    elif qrs >= 120:
        reasons.append('QRS de 120 ms ou mais')

    def side(threshold):
        above = [display[f] > threshold for f in used]
        return True if all(above) else (False if not any(above) else 'formula_dependent')

    used_text = ' e '.join(FORMULA_NAMES[f] + ' ' + str(display[f]) for f in used)
    if reasons:
        classification, limit, alert = None, None, None
        class_lines = ['Classificação: nenhuma. Motivo: ' + '; '.join(reasons) + '.']
    else:
        limit = LIMIT_MS[sex]
        group = str(limit) + ' ms (' + SEX_GROUP[sex] + ')'
        where = side(limit)
        alert = side(ALERT_MS)
        if where is True:
            classification = 'above_reference_limit'
            verdict = 'ACIMA do limite de ' + group
        elif where is False:
            classification = 'within_reference_limit'
            verdict = 'DENTRO do limite de ' + group
        else:
            classification = 'formula_dependent'
            verdict = 'DEPENDE DA FÓRMULA; limite de ' + group
        class_lines = [
            'Classificação pelo limite de referência de adultos (SBC 2022): ' + verdict + '.',
            'Fórmulas usadas na classificação: ' + used_text + ', porque a FC está '
            + ('entre 60 e 90 bpm.' if used == ['bazett'] else
               'fora de 60 a 90 bpm (a SBC 2022 indica fórmulas lineares nesse caso).'),
            ALERT_TEXT if alert is True else
            ('Alerta de 500 ms: não atingido nas fórmulas usadas.' if alert is False else
             'Alerta de 500 ms: depende da fórmula.'),
            'Classificação por limite de referência; não é diagnóstico.',
        ]

    report = [
        'QTc - resultado do programa (ECG MI / MR ' + SCRIPT_VERSION + ')',
        'Entradas: QT ' + _shown(qt) + ' ms (origem: '
        + ('não informada' if qt_source is None else QT_SOURCES[qt_source]) + '); FC '
        + _shown(hr) + ' bpm; RR ' + _shown(rr_ms) + ' ms; QRS '
        + ('não informado' if qrs is None else _shown(qrs) + ' ms') + '; sexo '
        + ('não informado' if sex is None else SEXES[sex]),
        'QTc em ms, arredondado pelo programa: '
        + '; '.join(label + ' ' + str(display[key]) for key, label in names),
    ] + class_lines + ['Notas:']
    report += ['- ' + n for n in notes]
    report.append('Aviso: ' + WARNING)

    return {
        'model': MODEL,
        'script_version': SCRIPT_VERSION,
        'inputs': {'qt_ms': qt, 'rr_ms': round(rr_ms, 1),
                   'heart_rate_bpm': round(hr, 1), 'qrs_ms': qrs,
                   'sex': sex, 'qt_source': qt_source},
        'qtc_ms_display': display,
        'classification': classification,
        'classification_detail': {
            'reference_limit_ms': limit,
            'formulas_used': used,
            'alert_above_500_ms': alert,
            'not_classified_because': reasons,
            'sources': SOURCES_TEXT,
        },
        'notes': notes,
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
            'message': 'Entrada inválida: nenhum QTc calculado. Corrigir o dado; não estimar.',
        }, 2


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='QTc por Bazett, Fridericia, Framingham e Hodges.')
    p.add_argument('json_data', help='objeto JSON em uma string')
    a = p.parse_args(argv)
    out, code = run(a.json_data)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return code


if __name__ == '__main__':
    sys.exit(main())
