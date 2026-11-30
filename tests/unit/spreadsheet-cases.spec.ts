import { readFileSync } from 'node:fs';
import path from 'node:path';
import { expect, test } from '@playwright/test';

// Corner cases priced by the pricing spreadsheet itself (tests/unit/spreadsheet-cases.json, made by
// scripts/spreadsheet_cases.py from the workbook's own formulas). The calculator must give the same
// numbers, to the cent, for every case.

type Case = { name: string; why: string; inputs: Record<string, unknown>; expected: Record<string, number | string> };
const cases = JSON.parse(readFileSync(path.join(__dirname, 'spreadsheet-cases.json'), 'utf8')) as { source: string; cases: Case[] };

const html = readFileSync(path.join(__dirname, '..', '..', 'content', 'calculator.html'), 'utf8');
const engineSrc = html.slice(html.indexOf('const Engine = (function'), html.indexOf('const Schema = (function'));
type Out = { customer: Record<string, any>; internal: Record<string, any> }; // eslint-disable-line @typescript-eslint/no-explicit-any
const Engine = new Function(`${engineSrc}; return Engine;`)() as { calculate: (raw: Record<string, unknown>, cfg: unknown) => Out };
const CONFIG = JSON.parse(html.match(/<script type="application\/json" id="grt-config">([\s\S]*?)<\/script>/)![1]).config;

// spreadsheet output → where the calculator keeps it
const PICK: Record<string, (r: Out) => number | string> = {
  trafficLightAlaCarte: (r) => r.customer.lines.trafficLightAlaCarte,
  trafficLightAfterBundle: (r) => r.customer.lines.trafficLightAfterBundle,
  commandCenter: (r) => r.customer.lines.commandCenter,
  premiumSupport: (r) => r.customer.lines.premiumSupport,
  customerSuccess: (r) => r.customer.lines.customerSuccess,
  inference: (r) => r.customer.lines.inference,
  annualRecurringPrice: (r) => r.customer.annualRecurringPrice,
  implementation: (r) => r.customer.implementation,
  totalMSRP: (r) => r.customer.totalMSRP,
  bundleDiscount: (r) => r.customer.discounts.bundle,
  earlyPayDiscount: (r) => r.customer.discounts.earlyPay,
  multiYearDiscount: (r) => r.customer.discounts.multiYear,
  maxVariableDiscountPct: (r) => r.internal.maxVariableDiscountPct,
  appliedVariableDiscountPct: (r) => r.internal.appliedVariableDiscountPct,
  additionalDiscount: (r) => r.customer.discounts.additional,
  finalPrice: (r) => r.customer.finalPrice,
  finalMarginPct: (r) => r.internal.finalMarginPct,
  maxDiscountMeetingTargetPct: (r) => r.internal.maxDiscountMeetingTargetPct,
  year1DueAtSigning: (r) => r.customer.year1DueAtSigning,
  recurringNet: (r) => r.internal.recurringNet,
  implementationNet: (r) => r.internal.implementationNet,
  pilotTotal: (r) => r.customer.pilot.total,
  pilotCredit: (r) => r.customer.pilot.creditApplied,
  annualCostToServe: (r) => r.internal.costs.annualCostToServe,
  dealStatus: (r) => r.internal.workbookDealStatus,
};

test('every spreadsheet output has a place in the calculator', () => {
  expect(Object.keys(cases.cases[0].expected).sort()).toEqual(Object.keys(PICK).sort());
});

for (const c of cases.cases) {
  test(`${c.name}: matches ${cases.source}`, () => {
    const r = Engine.calculate(c.inputs, CONFIG);
    for (const [key, want] of Object.entries(c.expected)) {
      const got = PICK[key](r);
      if (typeof want === 'string') expect(got, `${key} (${c.why})`).toBe(want);
      else expect(got as number, `${key} (${c.why})`).toBeCloseTo(want, 6);
    }
  });
}
