/* Form-to-table reference: every form in the system and the database table it writes.
 *
 * Derived from Django's own metadata -- each form knows its model, each model
 * knows its table -- so it cannot drift from the database.
 */
const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType,
  Table, TableRow, TableCell, WidthType, ShadingType, BorderStyle, LevelFormat,
} = require('docx');

const DIR = __dirname;
const rows = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/forms_tables.json'), 'utf8'));

const byModule = {};
for (const r of rows) (byModule[r.module] ||= []).push(r);
const nForms = rows.filter((r) => r.kind === 'Form').length;
const nSets = rows.length - nForms;
const nTables = new Set(rows.map((r) => r.table)).size;

const INK = '14191C', SOFT = '4C555B', ACCENT = '1E4870', MONOC = '2A4A63';
const RULE = 'D8D8D4', HEADFILL = 'EFEFED', SETFILL = 'F6F7F9';
const CONTENT = 9026;
const gap = (before = 0, after = 120) => ({ before, after });

const P = (text, o = {}) => new Paragraph({
  spacing: gap(o.before || 0, o.after === undefined ? 120 : o.after),
  children: [new TextRun({
    text, bold: o.bold, italics: o.italic, size: o.size || 20,
    color: o.color || INK, font: o.font || 'Calibri', characterSpacing: o.spacing,
  })],
});
const H1 = (text, brk) => new Paragraph({
  heading: HeadingLevel.HEADING_1, spacing: gap(340, 150),
  pageBreakBefore: !!brk, keepNext: true,
  children: [new TextRun({ text, bold: true, size: 30, color: INK, font: 'Calibri' })],
});
const H2 = (text, brk) => new Paragraph({
  heading: HeadingLevel.HEADING_2, spacing: gap(300, 100),
  pageBreakBefore: !!brk, keepNext: true,
  children: [new TextRun({ text, bold: true, size: 23, color: INK, font: 'Calibri' })],
});
const bullets = (items) => items.map((t) => new Paragraph({
  numbering: { reference: 'fbul', level: 0 }, spacing: gap(0, 80),
  children: [new TextRun({ text: t, size: 20, color: INK, font: 'Calibri' })],
}));

const cell = (txt, { width, fill, bold, mono, align, size } = {}) => new TableCell({
  width: { size: width, type: WidthType.DXA },
  shading: fill ? { type: ShadingType.CLEAR, fill, color: 'auto' } : undefined,
  margins: { top: 70, bottom: 70, left: 120, right: 120 },
  children: [new Paragraph({
    alignment: align, spacing: gap(0, 0),
    children: [new TextRun({
      text: String(txt), bold, size: size || (mono ? 16 : 18),
      color: bold ? INK : (mono ? MONOC : SOFT),
      font: mono ? 'Consolas' : 'Calibri',
    })],
  })],
});

const WIDTHS = [2950, 1150, 4926];
const moduleTable = (items) => new Table({
  width: { size: CONTENT, type: WidthType.DXA }, columnWidths: WIDTHS,
  borders: {
    top: { style: BorderStyle.SINGLE, size: 2, color: RULE },
    bottom: { style: BorderStyle.SINGLE, size: 2, color: RULE },
    left: { style: BorderStyle.NONE }, right: { style: BorderStyle.NONE },
    insideHorizontal: { style: BorderStyle.SINGLE, size: 2, color: RULE },
    insideVertical: { style: BorderStyle.NONE },
  },
  rows: [
    new TableRow({
      tableHeader: true, cantSplit: true,
      children: [
        cell('Form', { width: WIDTHS[0], fill: HEADFILL, bold: true, size: 16 }),
        cell('Type', { width: WIDTHS[1], fill: HEADFILL, bold: true, size: 16 }),
        cell('Database table', { width: WIDTHS[2], fill: HEADFILL, bold: true, size: 16 }),
      ],
    }),
    ...items.map((r) => new TableRow({
      cantSplit: true,
      children: [
        cell(r.form, { width: WIDTHS[0], fill: r.kind === 'Form' ? undefined : SETFILL }),
        cell(r.kind, { width: WIDTHS[1], fill: r.kind === 'Form' ? undefined : SETFILL }),
        cell(r.table, { width: WIDTHS[2], mono: true,
                        fill: r.kind === 'Form' ? undefined : SETFILL }),
      ],
    })),
  ],
});

const body = [];
body.push(P('TECHNICAL REFERENCE', { size: 16, color: SOFT, bold: true, spacing: 40, after: 60 }));
body.push(new Paragraph({
  spacing: gap(0, 100),
  children: [new TextRun({ text: 'Forms and Database Tables', bold: true, size: 48, color: INK, font: 'Calibri' })],
}));
body.push(P('Every form in the SSBIKEZ system, grouped by module, with the database table each one writes to.',
  { size: 21, color: SOFT, italic: true, font: 'Georgia', after: 160 }));
body.push(P('Version 1.0   |   14 August 2026   |   Companion to the Build Specification',
  { size: 17, color: SOFT, after: 80 }));
body.push(new Paragraph({
  spacing: gap(0, 200),
  border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: INK } },
  children: [new TextRun({ text: '', size: 2 })],
}));

body.push(H1('How to read this'));
body.push(P('One section per module. Within each, every form is listed with the table it writes.'));
body.push(...bullets([
  'Form — a screen an operator fills in and saves.',
  'Line items — the repeating rows inside a screen, such as the parts on an invoice. These write to their own table and are shaded so they are easy to tell apart.',
  'Database table — the physical table name, as it appears in the database.',
]));
body.push(P('A table appearing against more than one form is normal and expected: a create screen and an edit screen write the same table, and some tables are reached from more than one place in the business.',
  { before: 120 }));
body.push(P('This is generated from the system’s own definitions — each form declares its record, and each record declares its table — so it cannot drift from the database it describes.',
  { before: 120, italic: true, color: SOFT }));

body.push(H1('Summary'));
body.push(new Table({
  width: { size: CONTENT, type: WidthType.DXA },
  columnWidths: [3800, 1600, 1800, 1826],
  borders: {
    top: { style: BorderStyle.SINGLE, size: 2, color: RULE },
    bottom: { style: BorderStyle.SINGLE, size: 2, color: RULE },
    left: { style: BorderStyle.NONE }, right: { style: BorderStyle.NONE },
    insideHorizontal: { style: BorderStyle.SINGLE, size: 2, color: RULE },
    insideVertical: { style: BorderStyle.NONE },
  },
  rows: [
    new TableRow({
      tableHeader: true, cantSplit: true,
      children: ['Module', 'Forms', 'Line-item sets', 'Tables'].map((h, i) =>
        cell(h, { width: [3800, 1600, 1800, 1826][i], fill: HEADFILL, bold: true, size: 16,
                  align: i ? AlignmentType.RIGHT : undefined })),
    }),
    ...Object.entries(byModule)
      .sort((a, b) => b[1].length - a[1].length)
      .map(([mod, items]) => new TableRow({
        cantSplit: true,
        children: [
          cell(mod, { width: 3800 }),
          cell(String(items.filter((i) => i.kind === 'Form').length), { width: 1600, align: AlignmentType.RIGHT }),
          cell(String(items.filter((i) => i.kind !== 'Form').length), { width: 1800, align: AlignmentType.RIGHT }),
          cell(String(new Set(items.map((i) => i.table)).size), { width: 1826, align: AlignmentType.RIGHT }),
        ],
      })),
    new TableRow({
      cantSplit: true,
      children: [
        cell('Total', { width: 3800, fill: HEADFILL, bold: true }),
        cell(String(nForms), { width: 1600, fill: HEADFILL, bold: true, align: AlignmentType.RIGHT }),
        cell(String(nSets), { width: 1800, fill: HEADFILL, bold: true, align: AlignmentType.RIGHT }),
        cell(String(nTables), { width: 1826, fill: HEADFILL, bold: true, align: AlignmentType.RIGHT }),
      ],
    }),
  ],
}));

Object.entries(byModule).sort((a, b) => b[1].length - a[1].length)
  .forEach(([mod, items], i) => {
    body.push(H2(`${mod}`, true));
    body.push(P(`${items.filter((x) => x.kind === 'Form').length} forms · `
      + `${items.filter((x) => x.kind !== 'Form').length} line-item sets · `
      + `${new Set(items.map((x) => x.table)).size} tables`,
      { size: 18, color: SOFT, after: 140 }));
    body.push(moduleTable(items));
  });

const doc = new Document({
  creator: 'SSBIKEZ Development Team',
  title: 'SSBIKEZ — Forms and Database Tables',
  description: 'Every form in the system and the database table it writes to, by module.',
  numbering: {
    config: [{ reference: 'fbul', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•',
      alignment: AlignmentType.LEFT,
      style: { paragraph: { indent: { left: 360, hanging: 220 } } } }] }],
  },
  sections: [{
    properties: { page: { margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } } },
    children: body,
  }],
});

Packer.toBuffer(doc).then((buf) => {
  const out = path.join(DIR, 'SSBIKEZ_Forms_and_Tables.docx');
  fs.writeFileSync(out, buf);
  console.log('wrote', out, `(${buf.length.toLocaleString()} bytes)`);
  console.log(`modules=${Object.keys(byModule).length} forms=${nForms} lineItemSets=${nSets} tables=${nTables}`);
});
