"""Corner cases for the pricing calculator, priced by the pricing spreadsheet itself.

    python3 scripts/spreadsheet_cases.py "path/to/GRT_Pricing_Model_OCT 2026 v14.xlsx"

For each case below, this puts the inputs into the workbook's Calculator tab, works out its
formulas (scripts/xlsx_formulas.py, no Excel needed) and writes what the spreadsheet says to
tests/unit/spreadsheet-cases.json. tests/unit/spreadsheet-cases.spec.ts then checks that the
calculator gives the same numbers. It also checks every Assumptions rate against the
calculator's config and stops if they differ.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from xlsx_formulas import Workbook, check_saved_values  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = ['codeAi', 'shadow', 'drift', 'content', 'creative', 'aiq']  # Calculator rows 15-20 and 120-125
ALL = MODULES


def case(name, why, band, modules=(), cc='N', seats=0, location='US', term='1-Year', early='N',
         discount=0, pilot=(), credit='Y', on_prem='N', scoped=0):
    return {'name': name, 'why': why, 'inputs': {
        'band': band, 'location': location, 'term': term, 'seats': seats,
        'modules': {m: 'Y' if m in modules else 'N' for m in MODULES},
        'commandCenter': cc, 'onPrem': on_prem, 'scopedOnPremPrice': scoped, 'earlyPay': early,
        'variableDiscountPct': discount, 'pilot': {m: 'Y' if m in pilot else 'N' for m in MODULES},
        'pilotCredit': credit}}


# Implementation curve (8812.48 x seats^0.3) reaches the 450,000 cap at about 494,500 seats.
CASES = [
    # ---- each band, smallest and largest quote
    case('Micro, one module', 'Smallest real quote: one module, no Command Center', 'Micro', ['shadow']),
    case('Micro, nothing selected', 'No modules and no Command Center: only Customer Success is left', 'Micro'),
    case('Micro, full suite + CC', 'Every module (25% suite discount) and Command Center', 'Micro', ALL, 'Y'),
    case('SMB, full suite + CC', 'Every module and Command Center', 'SMB', ALL, 'Y'),
    case('Mid-Market, full suite + CC', 'Last band without premium support (0%)', 'Mid-Market', ALL, 'Y'),
    case('Corporate, full suite + CC', 'First band with 10% premium support', 'Corporate', ALL, 'Y'),
    case('Mid-Market, CC only', 'Command Center with no Traffic Light modules', 'Mid-Market', [], 'Y'),
    case('SMB, Code + AI only', 'Code + AI bills on developer seats (25% of employees)', 'SMB', ['codeAi']),
    # ---- bundle discount, one step per module count (0%, 5%, 10%, 15%, 20%, 25%)
    *[case(f'Corporate, {n} module{"s" if n > 1 else ""}', f'Bundle discount step for {n} module{"s" if n > 1 else ""}',
           'Corporate', MODULES[:n], 'Y') for n in range(1, 7)],
    # ---- Enterprise seat curve
    case('Enterprise, 1,000 seats', 'Smallest Enterprise deal (band starts at 1,000)', 'Enterprise', ['shadow', 'drift'], 'Y', 1000),
    case('Enterprise, 1 seat', 'Below the band: the spreadsheet still prices it on the curve', 'Enterprise', ['shadow'], 'Y', 1),
    case('Enterprise, 2,500 seats', 'The Enterprise headcount on the Assumptions tab', 'Enterprise', ['shadow', 'drift', 'codeAi'], 'Y', 2500),
    case('Enterprise, 5,000 seats, CC only', 'The example saved in the spreadsheet: below the margin floor, Deal Review', 'Enterprise', [], 'Y', 5000),
    case('Enterprise, 15,000 seats', 'Calibration point of the Enterprise cost and inference curves', 'Enterprise', ALL, 'Y', 15000),
    case('Enterprise, 494,000 seats', 'Just under the 450,000 implementation cap', 'Enterprise', ['shadow'], 'Y', 494000),
    case('Enterprise, 495,000 seats', 'Just over the implementation cap: implementation is held at 450,000', 'Enterprise', ['shadow'], 'Y', 495000),
    case('Enterprise, 10,000,000 seats', 'Largest seat count the calculator accepts', 'Enterprise', ALL, 'Y', 10000000),
    case('Enterprise, Code + AI only', 'Developer seats on the Enterprise curve', 'Enterprise', ['codeAi'], 'N', 20000),
    case('Enterprise, no CC', 'Without Command Center: no implementation, no runtime cost', 'Enterprise', ['shadow', 'drift'], 'N', 8000),
    # ---- term and Early Pay
    case('2-Year term', '5% multi-year discount', 'Mid-Market', ['shadow', 'drift'], 'Y', term='2-Year'),
    case('3+ Year term', '7.5% multi-year discount', 'Mid-Market', ['shadow', 'drift'], 'Y', term='3+ Year'),
    case('Early Pay', '5% Early Pay discount', 'Mid-Market', ['shadow', 'drift'], 'Y', early='Y'),
    case('Early Pay + 3+ Year', 'Both discounts stacked (Early Pay first, then multi-year)', 'Mid-Market', ['shadow', 'drift'], 'Y', term='3+ Year', early='Y'),
    # ---- additional discount and the margin floor
    case('Discount 7%', 'The standard additional discount', 'SMB', ['shadow', 'drift', 'codeAi'], 'Y', discount=7),
    case('Discount 20%', 'The rep limit', 'SMB', ['shadow', 'drift', 'codeAi'], 'Y', discount=20),
    case('Discount 60%', 'Large, but still inside what the margin floor allows', 'SMB', ['shadow', 'drift', 'codeAi'], 'Y', discount=60),
    case('Discount 80%', 'Above what the margin floor allows (about 72% here): held at the maximum, Deal Review', 'SMB', ['shadow', 'drift', 'codeAi'], 'Y', discount=80),
    case('Discount 100%', 'Largest discount the calculator accepts', 'Corporate', ALL, 'Y', discount=100),
    case('Every discount at once', 'Bundle, Early Pay, 3+ Year and 15% additional together', 'Corporate', ALL, 'Y', term='3+ Year', early='Y', discount=15),
    case('Below the floor before discounts', 'No discount can be given: the price is already under the margin floor', 'Enterprise', [], 'Y', 8000, discount=5),
    # ---- buyer location (margin target 60% US, 40% AUS and LATAM)
    case('Australia', 'Same deal as US: price is the same, the margin target is 40%', 'Mid-Market', ['shadow', 'drift'], 'Y', location='AUS'),
    case('Mexico (LATAM)', 'Same deal as US: price is the same, the margin target is 40%', 'Mid-Market', ['shadow', 'drift'], 'Y', location='LATAM'),
    case('Australia, Enterprise, discounted', 'Enterprise curve with a discount in Australia', 'Enterprise', ['shadow', 'drift'], 'Y', 3000, location='AUS', term='2-Year', discount=10),
    # ---- pilot and the credit toward Year 1
    case('Pilot, one module, credited', 'Pilot fee credited toward Year 1', 'SMB', ['shadow', 'drift'], 'Y', pilot=['shadow']),
    case('Pilot, one module, not credited', 'Pilot paid separately: Year 1 is not reduced', 'SMB', ['shadow', 'drift'], 'Y', pilot=['shadow'], credit='N'),
    case('Pilot, all six modules', 'Largest pilot: 6 x the per-module fee', 'Corporate', ALL, 'Y', pilot=ALL),
    case('Pilot bigger than the price', 'Credit is capped at the final price', 'Micro', [], 'N', pilot=ALL),
    case('Pilot of a module not bought', 'The spreadsheet prices the pilot either way', 'Mid-Market', ['shadow'], 'Y', pilot=['drift']),
    case('Pilot with every discount', 'Credit comes off the fully discounted Year 1', 'Corporate', ['shadow', 'drift'], 'Y', term='3+ Year', early='Y', discount=7, pilot=['shadow', 'drift']),
    # ---- on-prem / dedicated tenant
    case('On-prem, not yet scoped', 'On-prem picked with no scoped price yet', 'Corporate', ['shadow', 'drift'], 'Y', on_prem='Y'),
    case('On-prem, scoped at 50,000', 'Scoped price is added and counts toward inference', 'Corporate', ['shadow', 'drift'], 'Y', on_prem='Y', scoped=50000),
    case('On-prem, Enterprise, scoped', 'Scoped price on an Enterprise deal (inference stays on the curve)', 'Enterprise', ['shadow'], 'Y', 12000, on_prem='Y', scoped=120000),
]

# What the spreadsheet says, cell by cell (Calculator tab)
OUTPUTS = {
    'trafficLightAlaCarte': 'C21', 'trafficLightAfterBundle': 'C22', 'commandCenter': 'C24',
    'premiumSupport': 'C25', 'customerSuccess': 'C26', 'inference': 'C27', 'annualRecurringPrice': 'C30',
    'implementation': 'C31', 'totalMSRP': 'C72', 'bundleDiscount': 'C75', 'earlyPayDiscount': 'C79',
    'multiYearDiscount': 'C82', 'maxVariableDiscountPct': 'C89', 'appliedVariableDiscountPct': 'C91',
    'additionalDiscount': 'C92', 'finalPrice': 'C93', 'finalMarginPct': 'C94', 'maxDiscountMeetingTargetPct': 'C97',
    'year1DueAtSigning': 'C98', 'recurringNet': 'C110', 'implementationNet': 'C111', 'pilotTotal': 'C128',
    'pilotCredit': 'C127', 'annualCostToServe': 'C44', 'dealStatus': 'C99',
}


def price(book, inp):
    book.reset()
    s = lambda ref, v: book.set('Calculator', ref, v)
    s('C6', inp['band']); s('C7', inp['location']); s('D8', float(inp['seats'])); s('C23', inp['commandCenter'])
    s('C28', inp['onPrem']); s('C29', float(inp['scopedOnPremPrice'])); s('C78', inp['earlyPay']); s('C81', inp['term'])
    s('C90', inp['variableDiscountPct'] / 100); s('C126', inp['pilotCredit'])
    for i, m in enumerate(MODULES):
        s(f'E{15 + i}', inp['modules'][m]); s(f'E{120 + i}', inp['pilot'][m])
    return {k: book.get('Calculator', ref) for k, ref in OUTPUTS.items()}


def rate_differences(book, cfg):
    """Every Assumptions rate the Calculator tab uses, against the calculator's config."""
    V = lambda r: book.get('Assumptions', r)
    tiers, cols = cfg['tiers'], 'CDEFG'
    rows = {'governedEmployees': 7, 'workflows': 9, 'seatRate.codeAi': 13, 'seatRate.shadow': 14, 'seatRate.drift': 15,
            'seatRate.content': 16, 'seatRate.creative': 17, 'seatRate.aiq': 18, 'pilotFeePerModule': 20,
            'commandCenterMonthly': 33, 'implementation': 34, 'premiumSupportPct': 35, 'cac': 38, 'usageIntensity': 58,
            'csHoursPerMonth': 59, 'supportTicketsPerMonth': 60, 'hostingBaselinePerYear': 61,
            'securityAuditPerYear': 62, 'implementationHours': 63}
    pairs = []
    for path, r in rows.items():
        obj = cfg['tier']
        for k in path.split('.'):
            obj = obj[k]
        pairs += [(f'{path} ({t}), Assumptions row {r}', obj[t], V(f'{cols[i]}{r}')) for i, t in enumerate(tiers)]
    pairs += [(f'bundle discount, {i + 1} modules', cfg['bundleDiscountByModuleCount'][i], V(f'C{26 + i}')) for i in range(6)]
    u = cfg['unitCosts']
    pairs += [(k, u[k], V(f'C{r}')) for k, r in [('inferencePerSeatMonth', 42), ('cloudPerSeatMonth', 43), ('dataPerSeatMonth', 44),
              ('licensesPerSeatMonth', 45), ('commandCenterRuntimePerWorkflowMonth', 48), ('csCostPerHour', 49),
              ('supportCostPerTicket', 50), ('implementationCostPerHour', 51), ('rdPctOfRecurring', 52),
              ('gaPctOfRecurring', 53), ('retainedLifeYears', 54)]]
    pairs.append(('modulesInSuite', cfg['modulesInSuite'], V('C19')))
    e = cfg['enterprise']
    for k, r in [('commandCenter', 96), ('trafficLight', 98), ('inferenceCost', 100), ('inferenceCharge', 102),
                 ('techSupportCost', 104), ('hostingSecurityCost', 106), ('implementation', 108), ('csHours', 120)]:
        pairs += [(f'Enterprise {k} coefficient', e[k]['coefficient'], V(f'C{r}')), (f'Enterprise {k} exponent', e[k]['exponent'], V(f'C{r + 1}'))]
    pairs.append(('Enterprise implementation cap', e['implementationCap'], V('C119')))
    p = cfg['policy']
    pairs += [('minimum margin', p['minimumMargin'], V('C110')), ('margin target US', p['marginTarget']['US'], V('C111')),
              ('margin target AUS', p['marginTarget']['AUS'], V('C112')), ('margin target LATAM', p['marginTarget']['LATAM'], V('C113')),
              ('Early Pay discount', p['earlyPayDiscount'], V('C114')), ('2-Year discount', p['multiYearDiscount']['2-Year'], V('C115')),
              ('3+ Year discount', p['multiYearDiscount']['3+ Year'], V('C116')), ('inference % of ARR', p['inferencePctOfArr'], V('C117')),
              ('on-prem cost per seat', p['onPremCostPerSeatYear'], V('C118'))]
    pairs.append(('developer seat ratio', cfg['devSeatRatio'], 0.25))  # Calculator!C10 is C9*0.25
    diffs = [(n, a, x) for n, a, x in pairs if not isinstance(x, (int, float)) or abs(float(a) - float(x)) > 1e-9]
    return len(pairs), diffs


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    book = Workbook(path)
    n, bad = check_saved_values(book, 'Calculator')
    if bad:
        sys.exit(f'The formula reader disagrees with Excel on {len(bad)} of {n} cells, e.g. {bad[:3]}')
    html = open(os.path.join(ROOT, 'content', 'calculator.html'), encoding='utf-8').read()
    cfg = json.loads(re.search(r'id="grt-config">(.*?)</script>', html, re.S).group(1))['config']
    compared, diffs = rate_differences(book, cfg)
    if diffs:
        print(f'{len(diffs)} of {compared} rates differ between the spreadsheet and the calculator:')
        for name, app, sheet in diffs:
            print(f'  {name}: calculator {app}, spreadsheet {sheet}')
        sys.exit(1)
    out = {
        'source': os.path.basename(path),
        'note': 'Generated by scripts/spreadsheet_cases.py from the spreadsheet\'s own formulas. Do not edit by hand.',
        'ratesCompared': compared,
        'cases': [{**c, 'expected': price(book, c['inputs'])} for c in CASES],
    }
    dest = os.path.join(ROOT, 'tests', 'unit', 'spreadsheet-cases.json')
    with open(dest, 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=1)
        f.write('\n')
    print(f'Formula reader matches Excel on all {n} saved cells; all {compared} rates match the calculator.')
    print(f'Wrote {len(CASES)} cases to {os.path.relpath(dest, ROOT)}')


if __name__ == '__main__':
    main()
