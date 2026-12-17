import { describe, expect, it } from 'vitest';
import { toCsv } from './csv';

describe('toCsv', () => {
  it('neutralises spreadsheet formulas in text cells but leaves numbers alone', () => {
    const csv = toCsv(['name', 'qty'], [['=HYPERLINK("http://evil","x")', -5], ['Paracetamol', 10]]);
    expect(csv).toBe('"name","qty"\n"\'=HYPERLINK(""http://evil"",""x"")","-5"\n"Paracetamol","10"');
  });
});
