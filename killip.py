#!/usr/bin/env python3
"""Classe de Killip a partir dos achados de exame informados pelo médico.

Este script não examina o paciente. Ele aplica sempre a mesma regra aos achados
informados e diz o que falta quando a classe não pode ser definida.

Entrada (JSON), todos os campos opcionais; ausente ou null = não avaliado:
- "sbp_mmhg": PAS na apresentação, em mmHg (a mesma do GRACE);
- "hypoperfusion": true | false | null (hipoperfusão periférica);
- "hypoperfusion_signs": lista com "cold_clammy_skin", "cyanosis",
  "altered_mental_status", "oliguria" (só com "hypoperfusion": true);
- "shock_on_vasopressor": true | false | null (choque cardiogênico declarado pelo
  médico, em uso de vasopressor);
- "acute_pulmonary_edema": true | false | null (edema agudo de pulmão franco);
- "rales": "none" | "up_to_half" | "above_half" | null (estertores: ausentes; até a
  metade dos campos pulmonares; acima da metade);
- "s3_gallop": true | false | null (terceira bulha);
- "jugular_distension": true | false | null (turgência jugular).

Exemplo: {"sbp_mmhg": 126, "hypoperfusion": false, "acute_pulmonary_edema": false,
          "rales": "up_to_half", "s3_gallop": null, "jugular_distension": false}

Regra (padrão do protocolo ECG MI / MR, aprovado pelo autor em 08/12/2026), avaliada de
cima para baixo; vale a primeira que se aplicar:
- IV: PAS abaixo de 90 mmHg com sinal de hipoperfusão periférica, ou choque
  cardiogênico declarado pelo médico em uso de vasopressor;
- III: edema agudo de pulmão franco, ou estertores acima da metade dos campos;
- II: estertores até a metade dos campos, ou terceira bulha, ou turgência jugular;
- I: itens 1 a 4 (PAS, hipoperfusão, edema agudo, estertores) sem achado. Terceira
  bulha e turgência jugular não avaliadas não impedem a classe I; entram como ressalva.
- INCOMPLETO: quando um item não avaliado impede excluir uma classe mais alta. A classe
  I nunca é presumida.

Com PAS de 90 mmHg ou mais, a classe IV só entra por declaração de choque em uso de
vasopressor; nesse caso a hipoperfusão não avaliada não impede a classificação.

De onde vem a regra:
- Classes de Killip e Kimball (Am J Cardiol 1967;20:457-464): I, sem sinais de
  insuficiência cardíaca; II, estertores, terceira bulha e pressão venosa jugular
  elevada; III, edema agudo de pulmão; IV, choque cardiogênico ou hipotensão (PAS
  abaixo de 90 mmHg) com vasoconstrição periférica (oligúria, cianose, sudorese).
  Lidas em fonte secundária; o artigo original não foi lido.
- A metade dos campos pulmonares como divisa entre II e III vem de tabelas
  posteriores. Há estudo em SCA sem supra que usou um terço (Khot 2003).
- O item do vasopressor não está na descrição de 1967.
A regra é uma padronização para o programa, não uma norma da literatura.
"""
from __future__ import annotations

import argparse
import json
import math
import sys

SCRIPT_VERSION = 'v0.8-rc6'
MODEL = 'Killip_class_from_reported_findings_ECG_MI_MR_standard'

KEYS = {'sbp_mmhg', 'hypoperfusion', 'hypoperfusion_signs', 'shock_on_vasopressor',
        'acute_pulmonary_edema', 'rales', 's3_gallop', 'jugular_distension'}
BOOLEANS = ('hypoperfusion', 'shock_on_vasopressor', 'acute_pulmonary_edema',
            's3_gallop', 'jugular_distension')
SIGNS = {'cold_clammy_skin': 'pele fria e pegajosa ou sudorese fria',
         'cyanosis': 'cianose',
         'altered_mental_status': 'confusão ou rebaixamento',
         'oliguria': 'oligúria'}
RALES = {'none': 'ausentes', 'up_to_half': 'até a metade dos campos',
         'above_half': 'acima da metade dos campos'}
HYPOTENSION_BELOW = 90
ORDER = ('I', 'II', 'III', 'IV')

RULE = ('IV: PAS abaixo de 90 mmHg com sinal de hipoperfusão periférica, ou choque '
        'cardiogênico declarado em uso de vasopressor. III: edema agudo de pulmão franco '
        'ou estertores acima da metade dos campos. II: estertores até a metade dos campos, '
        'terceira bulha ou turgência jugular. I: itens 1 a 4 sem achado.')
SOURCES = ('Classes de Killip e Kimball, Am J Cardiol 1967;20:457-464 (lidas em fonte '
           'secundária); metade dos campos pulmonares conforme tabelas posteriores; padrão '
           'do protocolo ECG MI / MR aprovado em 08/12/2026.')
WARNING = ('O programa aplica a regra aos achados informados; não examina o paciente. A '
           'classe I nunca é presumida. Choque e edema agudo de pulmão são ameaça imediata: '
           'não esperar o cálculo.')
STANDARD_NOTE = ('Padronização do protocolo para dar medida ao que a descrição de 1967 deixa '
                 'em aberto; não é norma da literatura. A concordância entre examinadores '
                 'para estes achados não está estabelecida.')
MOMENT_NOTE = ('Classe referente ao exame informado. O GRACE é escore de admissão: usar o '
               'primeiro exame na apresentação e relatar reclassificações à parte.')

# Lista padrão de perguntas: o que procurar e relatar em cada item.
ITEMS = (
    ('sbp_mmhg', '1. PAS',
     'Pressão arterial sistólica na apresentação, em mmHg. Informar também se há choque '
     'cardiogênico em uso de vasopressor.'),
    ('hypoperfusion', '2. Hipoperfusão periférica',
     'Procurar pele fria e pegajosa ou sudorese fria, cianose, confusão ou rebaixamento, '
     'e oligúria, se houver medida. Responder sim, não ou não avaliado, e dizer quais sinais.'),
    ('acute_pulmonary_edema', '3. Edema agudo de pulmão franco',
     'Dispneia intensa em repouso, com ortopneia e estertores difusos. Responder sim, não '
     'ou não avaliado.'),
    ('rales', '4. Estertores pulmonares',
     'Ausculta posterior, da base ao ápice, dos dois lados. Responder ausentes, até a '
     'metade dos campos, acima da metade, ou não avaliado.'),
    ('s3_gallop', '5. Terceira bulha (B3)',
     'Ausculta no ápice. Responder presente, ausente ou não avaliada. Não avaliada não '
     'impede a classe I.'),
    ('jugular_distension', '6. Turgência jugular',
     'Paciente reclinado a 30 a 45 graus. Responder presente, ausente ou não avaliada. '
     'Não avaliada não impede a classe I.'),
)
ITEM_LABEL = {key: label for key, label, _ in ITEMS}


def _shown(x) -> str:
    return (repr(x) if isinstance(x, float) else str(x)).replace('.', ',')


def _tri(value, yes='sim', no='não', unknown='não avaliado') -> str:
    return unknown if value is None else (yes if value else no)


def classify(data: dict) -> dict:
    if not isinstance(data, dict):
        raise TypeError('Expected JSON object')
    unknown = set(data) - KEYS
    if unknown:
        raise ValueError('Unexpected fields: ' + ','.join(sorted(unknown)))

    sbp = data.get('sbp_mmhg')
    if sbp is not None:
        if isinstance(sbp, bool) or not isinstance(sbp, (int, float)):
            raise ValueError('sbp_mmhg must be a finite number or null')
        if not math.isfinite(sbp):
            raise ValueError('sbp_mmhg must be a finite number or null')
        if sbp < 0 or sbp > 350:
            raise ValueError('sbp_mmhg out of range')
    for key in BOOLEANS:
        if data.get(key) is not None and type(data[key]) is not bool:
            raise ValueError(key + ' must be true, false, or null')
    rales = data.get('rales')
    if rales is not None and (not isinstance(rales, str) or rales not in RALES):
        raise ValueError('rales must be "none", "up_to_half", "above_half" or null')
    hypo = data.get('hypoperfusion')
    signs = data.get('hypoperfusion_signs')
    if signs is None:
        signs = []
    if not isinstance(signs, list):
        raise ValueError('hypoperfusion_signs must be a list or null')
    for sign in signs:
        if not isinstance(sign, str) or sign not in SIGNS:
            raise ValueError('hypoperfusion_signs accepts only: ' + ', '.join(sorted(SIGNS)))
    if len(set(signs)) != len(signs):
        raise ValueError('hypoperfusion_signs has a repeated sign')
    if signs and hypo is not True:
        raise ValueError('hypoperfusion_signs informed without "hypoperfusion": true')
    declared = data.get('shock_on_vasopressor')
    ape = data.get('acute_pulmonary_edema')
    s3 = data.get('s3_gallop')
    jvd = data.get('jugular_distension')

    hypotension = None if sbp is None else sbp < HYPOTENSION_BELOW

    # Classe IV
    iv_met = declared is True or (hypotension is True and hypo is True)
    iv_excluded = (not iv_met) and (hypotension is False or hypo is False)
    # Classe III
    iii_met = ape is True or rales == 'above_half'
    iii_excluded = (not iii_met) and ape is False and rales in ('none', 'up_to_half')
    # Classe II
    ii_met = rales == 'up_to_half' or s3 is True or jvd is True
    ii_excluded = (not ii_met) and rales == 'none'

    defining = []
    if declared is True:
        defining.append('choque cardiogênico declarado pelo médico, em uso de vasopressor')
    if hypotension is True and hypo is True:
        defining.append('PAS abaixo de 90 mmHg com hipoperfusão periférica')
    iii_findings = []
    if ape is True:
        iii_findings.append('edema agudo de pulmão franco')
    if rales == 'above_half':
        iii_findings.append('estertores acima da metade dos campos')
    ii_findings = []
    if rales == 'up_to_half':
        ii_findings.append('estertores até a metade dos campos')
    if s3 is True:
        ii_findings.append('terceira bulha')
    if jvd is True:
        ii_findings.append('turgência jugular')

    cannot_exclude = []
    missing = []

    def need(*keys):
        for key in keys:
            if key not in missing:
                missing.append(key)

    if iv_met:
        killip, minimum = 'IV', 'IV'
    else:
        if not iv_excluded:
            cannot_exclude.append('IV')
            if sbp is None:
                need('sbp_mmhg')
            if hypo is None:
                need('hypoperfusion')
        if iii_met:
            minimum, defining = 'III', iii_findings
        else:
            if not iii_excluded:
                cannot_exclude.append('III')
                if ape is None:
                    need('acute_pulmonary_edema')
                if rales is None:
                    need('rales')
            if ii_met:
                minimum, defining = 'II', ii_findings
            else:
                minimum, defining = None, []
                if not ii_excluded:
                    cannot_exclude.append('II')
                    need('rales')
        if cannot_exclude:
            killip = None
        elif minimum is None:
            killip, minimum = 'I', 'I'
            defining = ['nenhum achado de insuficiência cardíaca nos itens avaliados; '
                        'classes II, III e IV excluídas pela regra']
        else:
            killip = minimum
    cannot_exclude.sort(key=ORDER.index)
    missing.sort(key=[k for k, _, _ in ITEMS].index)
    complete = killip is not None

    optional_open = [k for k in ('s3_gallop', 'jugular_distension') if data.get(k) is None]
    notes = []
    if declared is True:
        notes.append('Classe IV por declaração do médico (choque cardiogênico em uso de '
                     'vasopressor), situação que a descrição de 1967 não cobre.')
    if hypo is True and not signs:
        notes.append('Sinais de hipoperfusão não especificados.')
    if hypo is True and hypotension is False and not iv_met:
        notes.append('Hipoperfusão informada com PAS de 90 mmHg ou mais: não preenche a '
                     'classe IV por esta regra. Avaliar clinicamente; choque em uso de '
                     'vasopressor deve ser declarado.')
    if hypotension is True and hypo is False and not iv_met:
        notes.append('PAS abaixo de 90 mmHg sem hipoperfusão periférica: não preenche a '
                     'classe IV por esta regra.')
    if ape is True and rales == 'none':
        notes.append('Edema agudo de pulmão informado com estertores ausentes: conferir o dado.')
    if iv_excluded and sbp is None:
        notes.append('PAS não informada: a classe IV foi excluída porque não há '
                     'hipoperfusão periférica.')
    if iv_excluded and hypo is None:
        notes.append('Hipoperfusão não avaliada: a classe IV foi excluída porque a PAS é de '
                     '90 mmHg ou mais.')
    if killip == 'I' and optional_open:
        names = {'s3_gallop': 'terceira bulha', 'jugular_distension': 'turgência jugular'}
        text = ' e '.join(names[k] for k in optional_open)
        notes.append(text[0].upper() + text[1:]
                     + (' não avaliadas' if len(optional_open) == 2 else ' não avaliada')
                     + ': a classe I foi afirmada sem esse dado. Se houver achado, a classe '
                     'passa a II.')
    if not complete:
        notes.append('Com a classe incompleta, não informar Killip ao GRACE: o GRACE sai '
                     'incompleto, sem presumir classe.')
    notes.append(MOMENT_NOTE)
    notes.append(STANDARD_NOTE)

    # Lista padrão de perguntas para o que falta
    ask = list(missing)
    if not complete and minimum is None:
        # sem achado até aqui: B3 e turgência jugular ainda podem mudar a classe
        ask += [k for k in optional_open if k not in ask]
    checklist = [label + ': ' + guide for key, label, guide in ITEMS if key in ask] \
        if not complete else []

    if sbp is None:
        sbp_text = 'não informada'
    else:
        sbp_text = _shown(sbp) + ' mmHg (' + ('abaixo de 90' if hypotension else
                                             '90 ou mais') + ')'
    if hypo is True and signs:
        hypo_text = 'sim (' + '; '.join(SIGNS[s] for s in signs) + ')'
    else:
        hypo_text = _tri(hypo, unknown='não avaliada')
    report = ['KILLIP - resultado do programa (ECG MI / MR ' + SCRIPT_VERSION + ')']
    if complete:
        report.append('Situação: COMPLETO')
        report.append('Classe: ' + killip)
        report.append('Achado que definiu a classe: ' + '; '.join(defining))
    else:
        report.append('Situação: INCOMPLETO')
        if minimum is None:
            report.append('Classe: não definida. Nenhuma classe pode ser afirmada com os '
                          'achados informados.')
        else:
            report.append('Classe: não definida. Classe mínima pelos achados informados: '
                          + minimum + ' (' + '; '.join(defining) + ').')
        report.append('Não foi possível excluir: ' + ', '.join(cannot_exclude) + '.')
        report.append('Falta avaliar: '
                      + '; '.join(ITEM_LABEL[k].split('. ', 1)[1] for k in missing) + '.')
    report += [
        'Achados informados:',
        '- 1. PAS: ' + sbp_text,
        '- 2. Hipoperfusão periférica: ' + hypo_text,
        '- 3. Edema agudo de pulmão franco: ' + _tri(ape),
        '- 4. Estertores: ' + ('não avaliados' if rales is None else RALES[rales]),
        '- 5. Terceira bulha (B3): ' + _tri(s3, 'presente', 'ausente', 'não avaliada'),
        '- 6. Turgência jugular: ' + _tri(jvd, 'presente', 'ausente', 'não avaliada'),
        '- Choque cardiogênico em uso de vasopressor: '
        + _tri(declared, 'declarado pelo médico', 'não', 'não declarado'),
        'Regra: ' + RULE,
    ]
    if checklist:
        report.append('Perguntar ao médico (lista padrão; cada item aceita "não avaliado"):')
        report += ['- ' + line for line in checklist]
    report.append('Notas:')
    report += ['- ' + n for n in notes]
    report.append('Aviso: ' + WARNING)

    return {
        'model': MODEL,
        'script_version': SCRIPT_VERSION,
        'status': 'COMPLETE' if complete else 'INCOMPLETE',
        'killip_class': killip,
        'minimum_class': minimum,
        'cannot_exclude': cannot_exclude,
        'defining_findings': defining,
        'missing_items': missing,
        'optional_items_not_assessed': optional_open,
        'inputs': {'sbp_mmhg': sbp, 'hypoperfusion': hypo, 'hypoperfusion_signs': signs,
                   'shock_on_vasopressor': declared, 'acute_pulmonary_edema': ape,
                   'rales': rales, 's3_gallop': s3, 'jugular_distension': jvd},
        'checklist_pt': checklist,
        'rule': RULE,
        'sources': SOURCES,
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
    """Classifica a partir de uma string JSON. Devolve (saída, código): 0 ou 2 (entrada inválida)."""
    try:
        data = json.loads(json_text, parse_constant=_reject_constant,
                          object_pairs_hook=_no_duplicates)
        return classify(data), 0
    except (ValueError, TypeError) as e:
        return {
            'model': MODEL,
            'script_version': SCRIPT_VERSION,
            'status': 'INVALID_INPUT',
            'error': str(e),
            'message': 'Entrada inválida: nenhuma classe definida. Corrigir o dado; não estimar.',
        }, 2


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        description='Classe de Killip pelos achados informados; ausente ou null = não avaliado.')
    p.add_argument('json_data', help='objeto JSON em uma string')
    a = p.parse_args(argv)
    out, code = run(a.json_data)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return code


if __name__ == '__main__':
    sys.exit(main())
