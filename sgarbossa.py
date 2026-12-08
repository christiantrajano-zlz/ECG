#!/usr/bin/env python3
"""Critérios de Sgarbossa clássico e modificado (Smith) a partir de MEDIDAS informadas.

Este script não lê o ECG. Ele aplica as regras publicadas a medidas que o médico
informou, que o aparelho imprimiu ou que o modelo leu em imagem com grade visível.
Ele confere a conta, não a medida.

Entrada (JSON):
{
  "rhythm": "lbbb" | "ventricular_paced",
  "leads": [
    {"lead": "V2",                       # I, II, III, aVR, aVL, aVF, V1-V6
     "qrs_polarity": "negative",         # deflexão predominante: "positive" | "negative"
     "st_mm": 2.5,                       # ponto J vs. segmento PR; + supra, - infra
     "s_mm": 14.0}                       # profundidade da onda S/QS em mm (>0); null se não medida
  ],
  "measurement_source": "manual",        # "manual" | "device" | "model_image" | "mixed"; opcional
  "context": {                           # opcional
    "potassium_meq_l": 4.2, "heart_rate_bpm": 96, "dbp_mmhg": 80,
    "pulmonary_edema_ventilatory_support": false}
}

Campos opcionais por derivação (v0.8-rc4):
- "st_mv" e "s_mv": a mesma medida em milivolts, no lugar de "st_mm" e "s_mm". O script
  converte com 1 mm = 0,1 mV, a calibração padrão em que os critérios são definidos.
  Não informar a mesma medida nas duas unidades.
- "measurement_reliable": false = não usar esta derivação; true = quem mediu declarou a
  medida confiável; ausente ou null = não informado (a derivação é usada e o script avisa).

Regras:
- Clássico (Sgarbossa 1996), pontuado, positivo com >= 3:
  C1 supra concordante >= 1 mm em derivação com QRS positivo ............ 5
  C2 infra de ST >= 1 mm em V1, V2 ou V3 ................................ 3
  C3 supra discordante >= 5 mm em derivação com QRS negativo ............ 2
- Modificado (Smith 2012), positivo com QUALQUER um:
  M1 = C1; M2 = infra concordante >= 1 mm em V1-V3 (QRS negativo);
  M3 supra discordante >= 1 mm com ST/S <= -0,25 na mesma derivação.
- Resultado negativo NÃO exclui oclusão coronariana aguda.
- A regra modificada não foi validada com potássio > 5,5 mEq/L, FC > 130/min,
  PAD > 120 mmHg ou edema pulmonar com suporte ventilatório.

Precisão (v0.8-rc2, achado QA-0801):
- Os limiares são comparados com os valores como foram informados. O script não
  arredonda a medida para a resolução do papel; quem mede é que arredonda.
- As medidas são lidas em unidades inteiras de 10^-9 mm. Essa resolução existe só para
  absorver ruído de ponto flutuante de quem calculou a entrada (0.9999999999999999 no
  lugar de 1) e é muito mais fina que qualquer medida de ECG. Depois da leitura, toda
  comparação é feita com inteiros, sem erro.
- A razão ST/S exibida é truncada na terceira casa, não arredondada: só aparece -0,25
  quando o critério foi de fato atendido.
- Onda S menor que 10^-9 mm é recusada (v0.8-rc3, achado QA-0802).

Avisos acrescentados na v0.8-rc3. Nenhum deles muda a classificação:
- Baixa voltagem: razão atendida em derivação com S <= 4 mm. Nessa faixa qualquer supra
  de 1 mm satisfaz a razão (1/4 = 0,25) e a regra deixa de ser proporcional.
- Derivação única: critério modificado positivo só pela razão, em uma derivação, com
  duas ou mais derivações avaliadas.
- Origem da medida: os critérios foram derivados e validados com medida manual de
  0,5 mm; medidas do aparelho devem ser declaradas em "measurement_source".

Acrescentado na v0.8-rc4. Nada disso muda a classificação:
- Origem "model_image": medidas lidas pelo modelo na imagem (achado QA-0804).
- Entrada em mV e confiabilidade opcional (achado QA-0803).
- "report_pt": relato pronto, em português, para ser colado sem alteração.
Fundamentação e referências: módulo 08.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from decimal import ROUND_HALF_EVEN, Decimal

SCRIPT_VERSION = 'v0.8-rc5'
MODEL = 'Sgarbossa_classic_and_Smith_modified_from_supplied_measurements'

STANDARD_LEADS = ('I', 'II', 'III', 'aVR', 'aVL', 'aVF', 'V1', 'V2', 'V3', 'V4', 'V5', 'V6')
_CANON = {name.upper(): name for name in STANDARD_LEADS}
ANTERIOR = ('V1', 'V2', 'V3')
RHYTHMS = ('lbbb', 'ventricular_paced')
LEAD_KEYS = {'lead', 'qrs_polarity', 'st_mm', 's_mm', 'st_mv', 's_mv', 'measurement_reliable'}
CONTEXT_KEYS = {'potassium_meq_l', 'heart_rate_bpm', 'dbp_mmhg',
                'pulmonary_edema_ventilatory_support'}

SOURCES = ('manual', 'device', 'model_image', 'mixed')
SOURCE_LABELS = {
    'manual': 'medidas do médico, feitas no traçado',
    'device': 'medidas do aparelho',
    'model_image': 'medidas lidas pelo modelo na imagem',
    'mixed': 'parte do médico, parte do aparelho',
    None: 'não informada',
}
RHYTHM_LABELS = {'lbbb': 'bloqueio de ramo esquerdo',
                 'ventricular_paced': 'ritmo ventricular estimulado'}
RESULT_LABELS = {
    'POSITIVO': 'POSITIVO',
    'NEGATIVO': 'NEGATIVO',
    'NEGATIVO_PARCIAL': 'NEGATIVO PARCIAL (nem todas as 12 derivações avaliadas)',
    'NAO_AVALIAVEL': 'NÃO AVALIÁVEL',
}

LOW_VOLTAGE_LEAD_NOTE = (
    'derivação de baixa voltagem (S <= 4 mm): aqui qualquer supra discordante de 1 mm ou '
    'mais atende à razão, e o resultado depende de uma medida de 1 mm. Confirmar que o QRS '
    'é predominantemente negativo nesta derivação; conferir ponto J, amplitude de S e '
    'calibração; procurar o critério em outras derivações; repetir o ECG.')
LOW_VOLTAGE_ONLY_NOTE = (
    'Positividade sustentada só por derivação de baixa voltagem. A baixa voltagem é mais '
    'frequente na oclusão (Dodd 2016), mas, nos estudos do critério de Barcelona, o desvio '
    'discordante de 1 mm em derivação de baixa voltagem foi a principal fonte de '
    'falso-positivo (Di Marco 2020; Lindow 2024). O aviso não rebaixa o resultado; '
    'correlacionar com a clínica e com ECG seriado.')
SINGLE_LEAD_NOTE = (
    'Critério proporcional em uma única derivação. A regra não exige mais, mas no estudo '
    'de derivação esse foi o padrão dos 12 falsos-positivos, e 17 das 26 oclusões positivas '
    'tinham o critério em duas ou mais (Smith 2012). Procurar confirmação em derivações '
    'contíguas e em ECG seriado.')
DEVICE_SOURCE_NOTE = (
    'Há medidas do aparelho. Os critérios foram derivados e validados com medida manual, '
    'com resolução de 0,5 mm (Smith 2012; Meyers 2015). A medida automática do ST tende a '
    'ser menor que a manual (Eskola 2005), e com medida automática a regra modificada teve '
    'sensibilidade de 60% e especificidade de 86% (Lindow 2024). Resultado negativo perto '
    'do limiar não tranquiliza; se o traçado permitir, conferir com medida manual no ponto '
    'J, em relação ao segmento PR.')
MODEL_IMAGE_NOTE = (
    'Medidas lidas pelo modelo na imagem. O programa confere a conta, não a medida. A '
    'leitura de amplitudes de ECG em imagem por modelos de uso geral não está validada, e '
    'os estudos publicados com esses modelos mostram erro frequente ao extrair achados da '
    'imagem. Conferir no traçado o ponto J, em relação ao segmento PR, e a onda S das '
    'derivações usadas. Resultado negativo obtido com medida lida pelo modelo não '
    'tranquiliza.')
SOURCE_MISSING_NOTE = (
    'Origem das medidas não informada. Dizer se são do médico (manuais, como nos estudos '
    'da regra), do aparelho ou lidas pelo modelo na imagem (campo "measurement_source").')
MV_NOTE = (
    'Valores informados em mV e convertidos pelo programa em: {leads}. Conversão: '
    '1 mm = 0,1 mV, a calibração padrão em que os critérios são definidos.')
RELIABILITY_NOTE = (
    'Confiabilidade da medida não informada em: {leads}. As medidas foram usadas como '
    'informadas.')

FIXED_WARNINGS = [
    'Resultado negativo não exclui oclusão coronariana aguda nem SCA.',
    'Com bloqueio de ramo ou ritmo estimulado e quadro altamente sugestivo de isquemia em '
    'curso, a diretriz ESC 2023 orienta conduzir como supra inequívoco de ST.',
    'Os critérios apoiam a suspeita; não autorizam fibrinólise isoladamente.',
    'Sensibilidade e especificidade publicadas são dos estudos, não desta ferramenta.',
]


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


_SCALE = 9                 # casas decimais da leitura: 10^-9 mm
_ONE_MM = 10 ** _SCALE     # 1 mm nessa unidade
_MM_PER_MV = 10            # calibração padrão: 10 mm/mV


def _dec(x) -> Decimal:
    """Valor decimal exato do número como foi informado."""
    return Decimal(repr(x)) if isinstance(x, float) else Decimal(x)


_MIN_S = Decimal(1).scaleb(-_SCALE)   # 10^-9 mm: menor onda S aceita
_LOW_VOLTAGE_S = 4 * _ONE_MM          # S <= 4 mm: 1 mm de supra já dá razão 0,25


def _units_dec(d: Decimal) -> int:
    return int(d.scaleb(_SCALE).to_integral_value(rounding=ROUND_HALF_EVEN))


def _units(x) -> int:
    """Medida em unidades inteiras de 10^-9 mm, a partir do decimal informado.

    repr() de um float devolve o decimal mais curto que o identifica, isto é, o número
    que foi digitado; a conversão não passa por multiplicação em ponto flutuante.
    """
    return _units_dec(_dec(x))


def _json_number(d: Decimal):
    """Decimal exato como número JSON: inteiro quando não há parte fracionária."""
    return int(d) if d == d.to_integral_value() else float(d)


def _fmt(d: Decimal, signed: bool = False) -> str:
    """Número em notação brasileira, sem zeros à direita."""
    text = format(d.normalize(), 'f')
    if signed and d > 0:
        text = '+' + text
    return text.replace('.', ',')


def _amplitude(item, base, lead, lo, hi, allow_none):
    """Lê base_mm ou base_mv. Devolve (valor em mm como Decimal ou None, mm original, mV original)."""
    mm = item.get(base + '_mm')
    mv = item.get(base + '_mv')
    if mm is not None and mv is not None:
        raise ValueError(base + '_mm and ' + base + '_mv both given (' + lead + '); provide one')
    if mv is not None:
        mv = _number(mv, base + '_mv (' + lead + ')', lo / _MM_PER_MV, hi / _MM_PER_MV)
        return _dec(mv) * _MM_PER_MV, None, mv
    mm = _number(mm, base + '_mm (' + lead + ')', lo, hi, allow_none=allow_none)
    return (None if mm is None else _dec(mm)), mm, None


def _lead_list(leads):
    return ', '.join(leads) if leads else 'nenhuma'


def evaluate(data: dict) -> dict:
    if not isinstance(data, dict):
        raise TypeError('Expected JSON object')
    unknown = set(data) - {'rhythm', 'leads', 'context', 'measurement_source'}
    if unknown:
        raise ValueError('Unexpected fields: ' + ','.join(sorted(unknown)))
    rhythm = data.get('rhythm')
    if rhythm not in RHYTHMS:
        raise ValueError('rhythm must be "lbbb" or "ventricular_paced"')
    leads = data.get('leads')
    if not isinstance(leads, list) or not leads:
        raise ValueError('leads must be a non-empty list')
    source = data.get('measurement_source')
    if source is not None and source not in SOURCES:
        raise ValueError('measurement_source must be "manual", "device", "model_image", '
                         '"mixed" or null')

    seen = set()
    per_lead = []
    lead_lines = []
    c1, c2, c3, m1, m2, m3 = [], [], [], [], [], []
    ratio_not_assessable = []
    low_voltage = []
    unreliable = []
    reliability_not_stated = []
    from_mv = []
    notes = []

    for item in leads:
        if not isinstance(item, dict):
            raise ValueError('each lead must be an object')
        extra = set(item) - LEAD_KEYS
        if extra:
            raise ValueError('Unexpected lead fields: ' + ','.join(sorted(extra)))
        raw = item.get('lead')
        if not isinstance(raw, str) or raw.strip().upper() not in _CANON:
            raise ValueError('lead must be one of ' + ', '.join(STANDARD_LEADS))
        lead = _CANON[raw.strip().upper()]
        if lead in seen:
            raise ValueError('duplicate lead: ' + lead)
        seen.add(lead)
        polarity = item.get('qrs_polarity')
        if polarity not in ('positive', 'negative'):
            raise ValueError('qrs_polarity must be "positive" or "negative" (' + lead + ')')
        reliable = item.get('measurement_reliable')
        if reliable is not None and type(reliable) is not bool:
            raise ValueError('measurement_reliable must be true, false or null (' + lead + ')')
        usable = reliable is not False
        st_d, st_mm_in, st_mv_in = _amplitude(item, 'st', lead, -30, 30, allow_none=not usable)
        s_d, s_mm_in, s_mv_in = _amplitude(item, 's', lead, 0, 80, allow_none=True)
        if s_d is not None and s_d < _MIN_S:
            raise ValueError('s_mm must be at least 1e-9 mm or null (' + lead + ')')

        entry = {'lead': lead, 'qrs_polarity': polarity,
                 'st_mm': st_mm_in if st_mv_in is None else _json_number(st_d),
                 's_mm': s_mm_in if s_mv_in is None else _json_number(s_d),
                 'measurement_reliable': reliable, 'findings': []}
        if st_mv_in is not None:
            entry['st_mv'] = st_mv_in
        if s_mv_in is not None:
            entry['s_mv'] = s_mv_in
        if st_mv_in is not None or s_mv_in is not None:
            from_mv.append(lead)
        if not usable:
            unreliable.append(lead)
            entry['findings'].append('medida não confiável: derivação não usada')
            per_lead.append(entry)
            continue
        if reliable is None:
            reliability_not_stated.append(lead)

        ratio_text = None
        st_u = _units_dec(st_d)
        if polarity == 'positive' and st_u >= _ONE_MM:
            c1.append(lead)
            m1.append(lead)
            entry['findings'].append('supra concordante >= 1 mm')
        if lead in ANTERIOR and st_u <= -_ONE_MM:
            c2.append(lead)
            entry['findings'].append('infra de ST >= 1 mm em V1-V3')
            if polarity == 'negative':
                m2.append(lead)
            else:
                notes.append(lead + ': infra com QRS positivo em V1-V3 é atípico para BRE; '
                             'conta no clássico, não no modificado. Rever a morfologia.')
        if polarity == 'negative' and st_u >= _ONE_MM:
            if st_u >= 5 * _ONE_MM:
                c3.append(lead)
                entry['findings'].append('supra discordante >= 5 mm')
            if s_d is None:
                ratio_not_assessable.append(lead)
                entry['findings'].append('supra discordante >= 1 mm; razão ST/S não '
                                         'avaliável sem a medida da onda S')
            else:
                s_u = _units_dec(s_d)
                # Truncada na terceira casa (divisão inteira): -0,25 só é exibido
                # quando 4*ST >= S.
                q = (1000 * st_u) // s_u
                entry['st_s_ratio'] = -q / 1000
                ratio_text = '-%d,%03d' % (q // 1000, q % 1000)
                if 4 * st_u >= s_u:
                    m3.append(lead)
                    entry['findings'].append('supra discordante com ST/S <= -0,25')
                    if s_u <= _LOW_VOLTAGE_S:
                        low_voltage.append(lead)
                        entry['low_voltage_s_le_4mm'] = True
                        notes.append(lead + ': ' + LOW_VOLTAGE_LEAD_NOTE)
                else:
                    entry['findings'].append('supra discordante com ST/S > -0,25 (não excessivo)')
        if not entry['findings']:
            entry['findings'].append('sem critério')
        per_lead.append(entry)

        parts = [lead + ': QRS ' + ('positivo' if polarity == 'positive' else 'negativo'),
                 'ST ' + _fmt(st_d, signed=True) + ' mm'
                 + ('' if st_mv_in is None
                    else ' (informado: ' + _fmt(_dec(st_mv_in), signed=True) + ' mV)'),
                 'S não medida' if s_d is None else
                 'S ' + _fmt(s_d) + ' mm'
                 + ('' if s_mv_in is None else ' (informado: ' + _fmt(_dec(s_mv_in)) + ' mV)')]
        if ratio_text is not None:
            parts.append('ST/S ' + ratio_text)
        parts.append('; '.join(entry['findings']))
        lead_lines.append('- ' + '; '.join(parts))

    evaluated = [e['lead'] for e in per_lead if e['measurement_reliable'] is not False]
    coverage_complete = all(lead in evaluated for lead in STANDARD_LEADS)

    classic_score = (5 if c1 else 0) + (3 if c2 else 0) + (2 if c3 else 0)
    classic_positive = classic_score >= 3

    def negative_label():
        if not evaluated:
            return 'NAO_AVALIAVEL'
        return 'NEGATIVO' if coverage_complete else 'NEGATIVO_PARCIAL'

    classic_result = 'POSITIVO' if classic_positive else negative_label()
    if m1 or m2 or m3:
        modified_result = 'POSITIVO'
    elif ratio_not_assessable:
        modified_result = 'NAO_AVALIAVEL'
    else:
        modified_result = negative_label()

    only_ratio = bool(m3) and not m1 and not m2
    low_voltage_only = only_ratio and all(lead in low_voltage for lead in m3)
    single_lead = only_ratio and len(m3) == 1 and len(evaluated) >= 2
    if low_voltage_only:
        notes.append(LOW_VOLTAGE_ONLY_NOTE)
    if single_lead:
        notes.append(SINGLE_LEAD_NOTE)
    if source in ('device', 'mixed'):
        notes.append(DEVICE_SOURCE_NOTE)
    elif source == 'model_image':
        notes.append(MODEL_IMAGE_NOTE)
    elif source is None:
        notes.append(SOURCE_MISSING_NOTE)
    if from_mv:
        notes.append(MV_NOTE.format(leads=', '.join(from_mv)))
    if reliability_not_stated:
        notes.append(RELIABILITY_NOTE.format(leads=', '.join(reliability_not_stated)))

    if not coverage_complete:
        notes.append('Nem todas as 12 derivações foram avaliadas com medida confiável; '
                     'resultado negativo vale só para as derivações avaliadas.')
    if ratio_not_assessable:
        notes.append('Há supra discordante >= 1 mm sem medida da onda S em: '
                     + ', '.join(ratio_not_assessable) + '. Medir S na mesma derivação.')
    if rhythm == 'ventricular_paced':
        notes.append('Ritmo ventricular estimulado: aplicação por extrapolação estudada no '
                     'PERFECT (Dodd 2021); exige cautela e correlação clínica.')

    context = data.get('context')
    not_validated = []
    if context is not None:
        if not isinstance(context, dict):
            raise ValueError('context must be an object')
        extra = set(context) - CONTEXT_KEYS
        if extra:
            raise ValueError('Unexpected context fields: ' + ','.join(sorted(extra)))
        k = _number(context.get('potassium_meq_l'), 'potassium_meq_l', 0.5, 15, allow_none=True)
        hr = _number(context.get('heart_rate_bpm'), 'heart_rate_bpm', 0, 300, allow_none=True)
        dbp = _number(context.get('dbp_mmhg'), 'dbp_mmhg', 0, 250, allow_none=True)
        edema = context.get('pulmonary_edema_ventilatory_support')
        if edema is not None and type(edema) is not bool:
            raise ValueError('pulmonary_edema_ventilatory_support must be true, false or null')
        if k is not None and k > 5.5:
            not_validated.append('potássio > 5,5 mEq/L')
        if hr is not None and hr > 130:
            not_validated.append('FC > 130/min')
        if dbp is not None and dbp > 120:
            not_validated.append('PAD > 120 mmHg')
        if edema is True:
            not_validated.append('edema pulmonar com suporte ventilatório')

    report = [
        'SGARBOSSA - resultado do programa (ECG MI / MR ' + SCRIPT_VERSION + ')',
        'Ritmo: ' + RHYTHM_LABELS[rhythm],
        'Origem das medidas: ' + SOURCE_LABELS[source],
        'Clássico: ' + str(classic_score) + ' ponto(s); positivo com 3 ou mais. Resultado: '
        + RESULT_LABELS[classic_result],
        '- supra concordante >= 1 mm (5 pontos): ' + _lead_list(c1),
        '- infra de ST >= 1 mm em V1-V3 (3 pontos): ' + _lead_list(c2),
        '- supra discordante >= 5 mm (2 pontos): ' + _lead_list(c3),
        'Modificado (Smith): positivo com qualquer critério. Resultado: '
        + RESULT_LABELS[modified_result],
        '- supra concordante >= 1 mm: ' + _lead_list(m1),
        '- infra concordante >= 1 mm em V1-V3: ' + _lead_list(m2),
        '- supra discordante >= 1 mm com ST/S <= -0,25: ' + _lead_list(m3),
        'Medidas usadas (' + str(len(evaluated)) + ' de 12 derivações):',
    ]
    report += lead_lines if lead_lines else ['- nenhuma']
    if unreliable:
        report.append('Derivações não usadas (medida não confiável): ' + ', '.join(unreliable))
    if not_validated:
        report.append('Contexto em que a regra modificada não foi validada: '
                      + '; '.join(not_validated))
    if notes:
        report.append('Notas:')
        report += ['- ' + n for n in notes]
    report.append('Avisos:')
    report += ['- ' + w for w in FIXED_WARNINGS]

    return {
        'model': MODEL,
        'script_version': SCRIPT_VERSION,
        'rhythm': rhythm,
        'classic': {
            'criteria': {
                'concordant_ste_ge_1mm_5pts': c1,
                'std_ge_1mm_v1_v3_3pts': c2,
                'discordant_ste_ge_5mm_2pts': c3,
            },
            'score': classic_score,
            'positive_threshold': 3,
            'result': classic_result,
        },
        'modified': {
            'criteria': {
                'concordant_ste_ge_1mm': m1,
                'concordant_std_ge_1mm_v1_v3': m2,
                'discordant_ste_ge_1mm_ratio_le_minus_0_25': m3,
            },
            'result': modified_result,
            'ratio_cautions': {
                'low_voltage_leads': low_voltage,
                'positive_only_by_low_voltage_leads': low_voltage_only,
                'ratio_in_single_lead_only': single_lead,
            },
        },
        'measurement_source': source,
        'leads_evaluated': evaluated,
        'leads_not_reliable': unreliable,
        'reliability_not_stated': reliability_not_stated,
        'converted_from_mv': from_mv,
        'coverage_complete_12_leads': coverage_complete,
        'per_lead': per_lead,
        'not_validated_context': not_validated,
        'notes': notes,
        'warnings': FIXED_WARNINGS,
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
    """Avalia uma string JSON. Devolve (saída, código): 0 em sucesso, 2 em entrada inválida."""
    try:
        data = json.loads(json_text, parse_constant=_reject_constant,
                          object_pairs_hook=_no_duplicates)
        return evaluate(data), 0
    except (ValueError, TypeError) as e:
        return {
            'model': MODEL,
            'script_version': SCRIPT_VERSION,
            'status': 'INVALID_INPUT',
            'error': str(e),
            'message': 'Entrada inválida: nenhum critério avaliado. Corrigir o dado; não estimar.',
        }, 2


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description='Sgarbossa clássico e modificado a partir de medidas informadas.')
    p.add_argument('json_data', help='objeto JSON em uma string')
    a = p.parse_args(argv)
    out, code = run(a.json_data)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return code


if __name__ == '__main__':
    sys.exit(main())
