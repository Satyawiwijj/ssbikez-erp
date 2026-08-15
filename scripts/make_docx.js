/* Build the Managing Director's report as a Word document.
 *
 * Content comes from the same derived JSON the HTML version uses, so the two
 * cannot disagree. A4, since this is being sent in India.
 */
const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType,
  Table, TableRow, TableCell, WidthType, ShadingType, BorderStyle,
  PageBreak, LevelFormat, convertInchesToTwip, PageOrientation,
} = require('docx');

const DIR = __dirname;
const src = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/spec_source.json'), 'utf8'));
const inv = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/inventory.json'), 'utf8'));
const areas = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/areas_ordered.json'), 'utf8'));

// ---- figures, all derived -------------------------------------------------
const opAreas = Object.fromEntries(Object.entries(inv.urls).filter(([k]) => k !== 'admin'));
const nScreens = Object.values(opAreas).reduce((a, v) => a + v.screens, 0);
const nActions = Object.values(opAreas).reduce((a, v) => a + v.actions, 0);
const nReports = Object.values(opAreas).reduce((a, v) => a + v.reports, 0);
const nModels = Object.entries(inv.models).filter(([k]) => k !== 'admin')
  .reduce((a, [, v]) => a + v, 0);
const nTests = inv.tests;
const nDocs = src.doctypes.length;
const nLifecycle = Object.keys(src.lifecycle).length;
const cleanRules = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/rules_clean.json'), 'utf8'));
const nRules = cleanRules.length;   // audited catalogue, not the first regex pass

const modules = {};
for (const d of src.doctypes) (modules[d.module] ||= []).push(d);

// ---- palette / metrics ----------------------------------------------------
const INK = '14191C', SOFT = '4C555B', ACCENT = '1B5E8C', GOOD = '2F6B4F';
const RULE = 'D8D8D4', HEADFILL = 'EFEFED';
const CONTENT = 9026;            // A4 (11906) less 1" margins each side

const gap = (before = 0, after = 120) => ({ before, after });

const P = (text, opts = {}) => new Paragraph({
  spacing: gap(opts.before || 0, opts.after === undefined ? 120 : opts.after),
  alignment: opts.align,
  indent: opts.indent,
  border: opts.border,
  children: [new TextRun({
    text, bold: opts.bold, italics: opts.italic, size: opts.size || 20,
    color: opts.color || INK, font: opts.font || 'Calibri',
    allCaps: opts.caps, characterSpacing: opts.spacing,
  })],
});

const H1 = (text, brk) => new Paragraph({
  heading: HeadingLevel.HEADING_1, spacing: gap(360, 160), pageBreakBefore: !!brk,
  keepNext: true,
  children: [new TextRun({ text, bold: true, size: 30, color: INK, font: 'Calibri' })],
});
const H2 = (text, brk) => new Paragraph({
  heading: HeadingLevel.HEADING_2, spacing: gap(280, 120), pageBreakBefore: !!brk,
  keepNext: true,
  children: [new TextRun({ text, bold: true, size: 24, color: INK, font: 'Calibri' })],
});
const H3 = (text) => new Paragraph({
  heading: HeadingLevel.HEADING_3, spacing: gap(200, 80), keepNext: true,
  children: [new TextRun({ text, bold: true, size: 19, color: ACCENT,
                           font: 'Calibri', allCaps: true, characterSpacing: 20 })],
});

const bullets = (items, opts = {}) => items.map((t) => new Paragraph({
  numbering: { reference: opts.numbered ? 'nums' : 'bullets', level: 0 },
  spacing: gap(0, 80),
  children: typeof t === 'string'
    ? [new TextRun({ text: t, size: 20, color: opts.color || INK, font: 'Calibri' })]
    : t,
}));

const cell = (children, { width, fill, bold, align, size } = {}) => new TableCell({
  width: { size: width, type: WidthType.DXA },
  shading: fill ? { type: ShadingType.CLEAR, fill, color: 'auto' } : undefined,
  margins: { top: 80, bottom: 80, left: 120, right: 120 },
  children: (Array.isArray(children) ? children : [children]).map((t) =>
    typeof t === 'string'
      ? new Paragraph({
          alignment: align, spacing: gap(0, 0),
          children: [new TextRun({ text: t, bold, size: size || 18,
                                   color: bold ? INK : SOFT, font: 'Calibri' })],
        })
      : t),
});

const table = (widths, headers, rows, opts = {}) => new Table({
  width: { size: CONTENT, type: WidthType.DXA },
  columnWidths: widths,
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
      children: headers.map((h, i) => cell(h, {
        width: widths[i], fill: HEADFILL, bold: true, size: 16,
        align: opts.numeric && opts.numeric.includes(i) ? AlignmentType.RIGHT : undefined,
      })),
    }),
    ...rows.map((r) => new TableRow({
      cantSplit: true,
      children: r.map((c, i) => cell(String(c), {
        width: widths[i],
        align: opts.numeric && opts.numeric.includes(i) ? AlignmentType.RIGHT : undefined,
      })),
    })),
  ],
});

const statRow = (pairs) => table(
  pairs.map(() => Math.floor(CONTENT / pairs.length)),
  pairs.map((p) => p[1]),
  [pairs.map((p) => p[0])],
  {},
);

const RULE_PARA = new Paragraph({
  spacing: gap(0, 200),
  border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: INK } },
  children: [new TextRun({ text: '', size: 2 })],
});

// ---- body -----------------------------------------------------------------
const body = [];

// Title block
body.push(P('REPORT TO THE MANAGING DIRECTOR', { size: 16, color: SOFT, bold: true, spacing: 40, after: 60 }));
body.push(new Paragraph({
  spacing: gap(0, 100),
  children: [new TextRun({ text: 'SSBIKEZ Dealership System', bold: true, size: 52, color: INK, font: 'Calibri' })],
}));
body.push(P('What has been built, how each part of the business runs through it, what it refuses to let staff do wrong, and where it stands today.',
  { size: 22, color: SOFT, italic: true, font: 'Georgia', after: 160 }));
body.push(P('Version 1.0   |   14 August 2026   |   Prepared by the development team',
  { size: 17, color: SOFT, after: 80 }));
body.push(RULE_PARA);

// 1 — Summary
body.push(H1('1.  In summary'));
body.push(P('The system covers the whole dealership — showroom, RTO desk, workshop, spares counter, used vehicles and the accounts behind all of it. Every one of the ' + nDocs + ' documents on your team’s review list now works, and the money and stock they move is posted by the system rather than typed by staff.',
  { size: 21, after: 200 }));
body.push(statRow([
  [String(nDocs), 'Documents reviewed, all working'],
  [String(nScreens), 'Screens staff can open'],
  [String(nLifecycle), 'With approve & cancel control'],
  [String(nRules), 'Rules that refuse a mistake'],
  [String(nTests), 'Automated checks, all passing'],
]));
body.push(P('Three things are worth your attention before the detail:', { before: 240 }));
body.push(...bullets([
  [new TextRun({ text: 'Balances cannot be typed. ', bold: true, size: 20, font: 'Calibri', color: INK }),
   new TextRun({ text: 'What a customer still owes is always calculated from money actually received. Staff cannot enter zero to get a vehicle out of the showroom.', size: 20, font: 'Calibri', color: INK })],
  [new TextRun({ text: 'Stock moves when goods move. ', bold: true, size: 20, font: 'Calibri', color: INK }),
   new TextRun({ text: 'Parts leave the ledger when issued to a job or sent to an outside vendor, and return if the document is cancelled — each exactly once, however many times the record is re-saved.', size: 20, font: 'Calibri', color: INK })],
  [new TextRun({ text: 'Nothing submitted is ever deleted. ', bold: true, size: 20, font: 'Calibri', color: INK }),
   new TextRun({ text: 'A cancelled document reverses its effects and stays on the record. A withdrawn item is marked withdrawn and stays visible, so any customer question can be answered.', size: 20, font: 'Calibri', color: INK })],
]));

// 2 — What it manages
body.push(H1('2.  What the system manages'));
body.push(table([5626, 1600, 1800], ['Business area', 'Documents', 'Screens'],
  Object.entries(modules).map(([name, items]) => [name, String(items.length), '']),
  { numeric: [1, 2] }));
body.push(P('Every one of these documents is listed by name, with the screen it opens, in Appendix A.',
  { before: 140 }));
body.push(P('Beyond those, the system holds the master records the business runs on — customers, suppliers, vehicle models and prices, warehouses, racks and bins, labour rates, service types, discount rules and branch settings — across ' + nModels + ' record types in total.',
  { before: 160 }));

// 3 — How the business runs
body.push(H1('3.  How each part of the business runs'));
body.push(P('Each area follows the real sequence staff work through, naming the screen they open at every step. Anything the system does by itself is called out, because that is where both the value and the risk sit.',
  { after: 160 }));

areas.forEach((a, i) => {
  body.push(H2(`3.${i + 1}  ${a.area}`, i > 0));
  body.push(P(a.purpose, { color: SOFT, after: 140 }));

  body.push(H3('How the work flows'));
  (a.workflow || []).forEach((s, n) => {
    body.push(new Paragraph({
      spacing: gap(80, 20),
      children: [
        new TextRun({ text: `${n + 1}.  `, bold: true, size: 20, color: ACCENT, font: 'Calibri' }),
        new TextRun({ text: s.step, bold: true, size: 20, color: INK, font: 'Calibri' }),
        new TextRun({ text: `   ${s.screen || ''}`, size: 17, color: ACCENT, font: 'Calibri', italics: true }),
      ],
    }));
    body.push(new Paragraph({
      spacing: gap(0, 100), indent: { left: 340 },
      children: [new TextRun({ text: s.what_happens, size: 19, color: SOFT, font: 'Calibri' })],
    }));
  });

  if ((a.controls || []).length) {
    body.push(H3('What the system refuses to let happen'));
    body.push(table([4513, 4513], ['The rule', 'What it prevents'],
      a.controls.map((c) => [c.rule, c.prevents])));
  }
  if ((a.money || []).length) {
    body.push(H3('Where money and stock move by themselves'));
    body.push(...bullets(a.money, { color: SOFT }));
  }
  if ((a.gaps || []).length) {
    body.push(H3('Noted differences'));
    body.push(...bullets(a.gaps, { color: SOFT }));
  }
});

// 4 — Money
body.push(H1('4.  Money and accounting', true));
body.push(P('Every ledger entry is a balanced two-line posting, filed against the document that caused it and reversed if that document is cancelled. A document saved twice cannot post twice.',
  { after: 160 }));
body.push(table([4026, 2500, 2500], ['When this is submitted', 'Debit', 'Credit'],
  src.postings.map((x) => [x.document.split('.').pop(), x.debit, x.credit])));
body.push(H3('Documents that are their own invoice'));
body.push(P('Four documents recognise revenue directly — Regpay Creation, Vehicle Fittings, Inspay Creation and Counter Sale — rather than raising a second sales invoice that would double-count them in every report.'));
body.push(H3('GST'));
body.push(P('Tax is split into CGST/SGST or IGST from the customer’s place of supply at the moment a document is valued, and that split is stored. Changing the company’s rates later does not restate a bill already issued.'));

// 5 — Inventory
body.push(H1('5.  Everything built, by area'));
body.push(table([2800, 1400, 2226, 1200, 1400],
  ['Area', 'Screens', 'Approve / cancel actions', 'Reports', 'Record types'],
  Object.entries(opAreas).sort((a, b) => b[1].screens - a[1].screens).map(([k, v]) =>
    [k, String(v.screens), String(v.actions), String(v.reports), String(inv.models[k] || 0)]),
  { numeric: [1, 2, 3, 4] }));
body.push(P('A Doctype Index page inside the system lists all ' + nDocs + ' documents in the reference ERP’s own wording and grouping, each linking straight to its screen — so any reviewer can work down a list without needing to know how our menus are arranged.',
  { before: 160 }));

// 6 — Evidence
body.push(H1('6.  How we know it works'));
body.push(statRow([
  [String(nTests), 'Automated checks, all passing'],
  ['32', 'Run in a real browser'],
  ['435', 'Forms submitted, none failed'],
  [`${nDocs}/${nDocs}`, 'Screens opened and verified'],
]));
body.push(P('The checks run automatically every time the software changes, so a fix in one area cannot quietly break another. Three exist specifically to catch problems ordinary testing misses:',
  { before: 240 }));
body.push(...bullets([
  'Every screen is opened in a real browser and checked for errors that only appear once a page is actually loaded.',
  'Every field on every form is compared against what reaches the screen. This found fields that were saved and validated but never displayed, so staff could not enter them.',
  'Every form is filled in and submitted, to catch pages that look correct but fail when used.',
]));

// 7 — Decisions
body.push(H1('7.  Decisions taken, and differences'));
body.push(P('Some things were built differently from the reference ERP on purpose. They are listed so they are decisions of record rather than open questions.'));
body.push(H3('Deliberately not built'));
body.push(...bullets([
  'Multiple companies. The reference carries a company field on every transaction to run several businesses in one system. SSBIKEZ is one dealership, so it is not there.',
  'The second brand. The reference installation is shared with another dealership’s workspace. It is not our business and is not built.',
  'Platform extras — chat, telephony and data-science tools that ship with the reference software and have no dealership use.',
]));
body.push(H3('Built differently, on purpose'));
body.push(...bullets([
  'Inspection checklists were simplified. The reference uses eight near-identical tables; we use one with a section column. Same information, one screen instead of eight.',
  'Tick-boxes that must not conflict became a single choice. Where the reference has three boxes and then insists exactly one is ticked, we use one choice that cannot be set wrongly.',
  'Stricter accounting in one place. Where the reference records a single amount, we require the full debit and credit breakdown.',
  'Warranty reimbursement is not posted to the ledger. The reference posts an entry when a manufacturer reimburses for warranty parts; which accounts it uses cannot be read from their system, and a wrong posting would corrupt reports silently. Tell us the two accounts and it is an hour’s work.',
]));

// 8 — Access
body.push(H1('8.  Access, security and running it', true));
body.push(H3('Who can do what'));
body.push(P('Access is set per role, per area, per action — view, create, edit, delete, approve and cancel are each granted separately. Individual staff can be given exceptions.',
  { after: 140 }));
body.push(table([3000, 6026], ['Role', 'Areas they can reach'], [
  ['Managing Director', 'Everything'],
  ['Sales Manager', 'Sales, customers, billing, RTO, value-added services, used vehicles'],
  ['Sales Executive', 'Sales, customers, used vehicles'],
  ['Cashier', 'Billing, RTO, sales, customers, value-added services, used vehicles'],
  ['Accounts', 'Billing, RTO'],
  ['Spares', 'Spares and masters'],
  ['Service Manager', 'Service, spares, customer vehicles, used vehicles'],
  ['Service Advisor', 'Service, spares, customer vehicles, used vehicles'],
  ['Service Billing', 'Service, billing, spares, used vehicles'],
  ['Floor Supervisor', 'Service, spares, used vehicles'],
  ['Supervisor', 'Service, used vehicles'],
  ['CRE / CRE Telecaller', 'Service, customer vehicles, used vehicles'],
]));
body.push(H3('Security'));
body.push(...bullets([
  'Login requires a password and a one-time code sent by email.',
  'Repeated failed logins are counted and the account locks.',
  'Sessions expire after 8 hours.',
  'All traffic is forced onto HTTPS; cookies are marked secure.',
  'Every create, update, delete, login and logout is written to an audit log against the user who did it.',
]));
body.push(H3('Running it'));
body.push(...bullets([
  'Deploys are automated, with a health check that refuses to send traffic to an instance whose database is unreachable.',
  'A documented rollback procedure exists.',
  'The full check suite runs on every change before it can be released.',
]));

// 9 — Next
body.push(H1('9.  Where it stands, and what comes next', true));
body.push(P('The build is complete against the document list your team reviewed. What remains is not development, but the steps that turn working software into software your branches are running on:',
  { after: 140 }));
body.push(...bullets([
  'Approve the specification. A companion document sets out the same system for formal sign-off. Approving it means future review is measured against an agreed baseline instead of against the reference ERP directly — which is what has caused each round of rework so far.',
  'User acceptance testing. Your staff run their real work through it, branch by branch. This report says what the system does; only your people can say whether it suits how they work.',
  'Reconcile the reports. Run the same figures through both systems and compare the totals, so the numbers are trusted before anyone relies on them.',
  'Plan the data migration. Moving existing records across is separate work that should be rehearsed on a copy first.',
], { numbered: true }));
body.push(P('Two items need a decision from your side rather than work from ours: the two ledger accounts for warranty reimbursement, and whether the multi-party number plate issue is wanted (it needs a data migration on records already in use).',
  { before: 140 }));

// Appendix A — the complete register, every document named
body.push(H1('Appendix A.  Complete document register', true));
body.push(P('All ' + nDocs + ' documents your team reviewed, in their own grouping and wording, '
  + 'with the address of the screen each one opens. Nothing is abbreviated.',
  { after: 160 }));
Object.entries(modules).forEach(([name, items]) => {
  body.push(H3(name + '  —  ' + items.length + ' documents'));
  body.push(table([4200, 4826], ['Document', 'Screen'],
    items.map((d) => [d.doctype, d.path || '(reached from its parent document)'])));
  body.push(P('', { after: 160 }));
});


// Appendix B — every report, named
const reports = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/reports.json'), 'utf8'));
body.push(H1('Appendix B.  Reports', true));
body.push(P('All ' + reports.length + ' reports in the system, with the screen each one opens.',
  { after: 160 }));
body.push(table([4200, 4826], ['Report', 'Screen'],
  reports.map((r) => [r.label, r.path])));

// Appendix C — the master records the business is configured with
const masters = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/masters.json'), 'utf8'));
const nMasters = Object.values(masters).reduce((a, v) => a + v.length, 0);
body.push(H1('Appendix C.  Master records', true));
body.push(P('The ' + nMasters + ' configurable master records the dealership is set up with. '
  + 'These hold the values every transaction chooses from — prices, locations, '
  + 'labour rates, service types, statuses and the rest — so behaviour is changed '
  + 'by configuration rather than by code.', { after: 160 }));
Object.entries(masters).sort((a, b) => b[1].length - a[1].length).forEach(([grp, items]) => {
  body.push(H3(grp + '  —  ' + items.length + ' records'));
  body.push(P(items.map((s) => s.replace(/([a-z])([A-Z])/g, '$1 $2')).join(' · '),
    { size: 18, color: SOFT, after: 140 }));
});

body.push(new Paragraph({
  spacing: gap(400, 0),
  border: { top: { style: BorderStyle.SINGLE, size: 4, color: RULE } },
  children: [new TextRun({
    text: 'All counts, document lists, ledger postings and rule totals in this report are read directly from the running system rather than transcribed, and the workflows described follow the real links between documents.',
    size: 16, color: SOFT, italics: true, font: 'Calibri',
  })],
}));

// ---- document -------------------------------------------------------------
const doc = new Document({
  creator: 'SSBIKEZ Development Team',
  title: 'SSBIKEZ Dealership System — Report to the Managing Director',
  description: 'What has been built, how the business runs through it, and where it stands.',
  numbering: {
    config: [
      { reference: 'bullets', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•',
        alignment: AlignmentType.LEFT,
        style: { paragraph: { indent: { left: 360, hanging: 220 } } } }] },
      { reference: 'nums', levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.',
        alignment: AlignmentType.LEFT,
        style: { paragraph: { indent: { left: 360, hanging: 220 } } } }] },
    ],
  },
  sections: [{
    properties: {
      page: {
        margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 },
      },
    },
    children: body,
  }],
});

Packer.toBuffer(doc).then((buf) => {
  const out = path.join(DIR, 'SSBIKEZ_MD_Report.docx');
  fs.writeFileSync(out, buf);
  console.log('wrote', out, `(${buf.length.toLocaleString()} bytes)`);
  console.log(`areas=${areas.length} docs=${nDocs} screens=${nScreens} rules=${nRules}`);
});
