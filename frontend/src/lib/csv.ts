/**
 * Minimal CSV parse and serialise for the bulk-check flow (P14).
 *
 * Hand-rolled rather than adding a dependency: the input is a short stock list a
 * pharmacist exported from a till system, and the whole grammar we need is
 * quoted fields, escaped quotes, and commas. Anything more exotic is a row the
 * user should see flagged rather than silently reinterpreted.
 */

/** Split one line, honouring "quoted, fields" and "" escapes. */
function splitLine(line: string): string[] {
  const cells: string[] = [];
  let cell = '';
  let inQuotes = false;

  for (let i = 0; i < line.length; i += 1) {
    const char = line[i];
    if (inQuotes) {
      if (char === '"') {
        if (line[i + 1] === '"') {
          cell += '"';
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        cell += char;
      }
    } else if (char === '"') {
      inQuotes = true;
    } else if (char === ',') {
      cells.push(cell);
      cell = '';
    } else {
      cell += char;
    }
  }
  cells.push(cell);
  return cells.map((value) => value.trim());
}

export interface ParsedCsv {
  headers: string[];
  rows: string[][];
}

export function parseCsv(text: string): ParsedCsv {
  const lines = text
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .filter((line) => line.trim() !== '');
  if (lines.length === 0) return { headers: [], rows: [] };

  const [headerLine, ...rest] = lines;
  return {
    headers: splitLine(headerLine ?? ''),
    rows: rest.map(splitLine),
  };
}

// A text cell starting with one of these is run as a formula by Excel/Sheets —
// `=HYPERLINK(...)` typed into an inventory name would execute on export.
const FORMULA_START = /^[=+\-@\t\r]/;

export function toCsv(headers: string[], rows: (string | number | null)[][]): string {
  const escape = (value: string | number | null) => {
    const text = String(value ?? '');
    const safe = typeof value === 'string' && FORMULA_START.test(text) ? `'${text}` : text;
    return `"${safe.replace(/"/g, '""')}"`;
  };
  return [headers.map(escape).join(','), ...rows.map((row) => row.map(escape).join(','))].join(
    '\n',
  );
}

/** Trigger a client-side download. No server round trip needed. */
export function downloadCsv(filename: string, contents: string): void {
  const blob = new Blob([contents], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

/** Column names we recognise, so a till-system export usually maps itself. */
export const COLUMN_ALIASES: Record<string, string[]> = {
  batchNumber: ['batch', 'batch number', 'batch_no', 'batch no', 'b.no', 'bno', 'lot'],
  drugName: ['drug', 'medicine', 'drug name', 'medicine name', 'product', 'item'],
  manufacturer: ['manufacturer', 'mfg', 'company', 'made by', 'marketer'],
  quantity: ['quantity', 'qty', 'units', 'stock'],
};

/** Best-effort header match. Anything unmatched is left for the user to map. */
export function guessMapping(headers: string[]): Record<string, number> {
  const mapping: Record<string, number> = {};
  headers.forEach((header, index) => {
    const normalised = header.toLowerCase().trim();
    for (const [field, aliases] of Object.entries(COLUMN_ALIASES)) {
      if (mapping[field] === undefined && aliases.includes(normalised)) {
        mapping[field] = index;
      }
    }
  });
  return mapping;
}
