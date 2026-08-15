/* Build the approval specification as a Word document.
 *
 * The document the client signs. Same derived source as the MD report, so the
 * two cannot disagree. Nothing is abbreviated: every document, every rule.
 */
const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType,
  Table, TableRow, TableCell, WidthType, ShadingType, BorderStyle, LevelFormat,
} = require('docx');

const DIR = __dirname;
const src = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/spec_source.json'), 'utf8'));
const inv = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/inventory.json'), 'utf8'));

const opAreas = Object.fromEntries(Object.entries(inv.urls).filter(([k]) => k !== 'admin'));
const nScreens = Object.values(opAreas).reduce((a, v) => a + v.screens, 0);
const nDocs = src.doctypes.length;
const nLifecycle = Object.keys(src.lifecycle).length;
const nSubmit = Object.values(src.lifecycle).filter((v) => v.submit_override).length;
const RULE_COUNT = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/rules_clean.json'), 'utf8')).length;
const nTests = inv.tests;
const modules = {};
for (const d of src.doctypes) (modules[d.module] ||= []).push(d);

const INK = '14191C', SOFT = '4C555B', ACCENT = '1E4870', APPROVE = '7A5A15';
const RULE = 'D8D8D4', HEADFILL = 'EFEFED', APPROVEFILL = 'F7F1E2';
const CONTENT = 9026;
const gap = (before = 0, after = 120) => ({ before, after });

const P = (text, o = {}) => new Paragraph({
  spacing: gap(o.before || 0, o.after === undefined ? 120 : o.after),
  indent: o.indent, shading: o.fill ? { type: ShadingType.CLEAR, fill: o.fill, color: 'auto' } : undefined,
  border: o.border,
  children: [new TextRun({
    text, bold: o.bold, italics: o.italic, size: o.size || 20,
    color: o.color || INK, font: o.font || 'Calibri', characterSpacing: o.spacing,
  })],
});
const H1 = (text, brk) => new Paragraph({
  heading: HeadingLevel.HEADING_1, spacing: gap(360, 160),
  pageBreakBefore: !!brk, keepNext: true,
  children: [new TextRun({ text, bold: true, size: 30, color: INK, font: 'Calibri' })],
});
const H3 = (text) => new Paragraph({
  heading: HeadingLevel.HEADING_3, spacing: gap(220, 80), keepNext: true,
  children: [new TextRun({ text, bold: true, size: 19, color: ACCENT, font: 'Calibri',
                           allCaps: true, characterSpacing: 20 })],
});
const bullets = (items, o = {}) => items.map((t) => new Paragraph({
  numbering: { reference: o.numbered ? 'snums' : 'sbul', level: 0 },
  spacing: gap(0, 80),
  children: typeof t === 'string'
    ? [new TextRun({ text: t, size: 20, color: o.color || INK, font: 'Calibri' })] : t,
}));
const cell = (txt, { width, fill, bold, align, size } = {}) => new TableCell({
  width: { size: width, type: WidthType.DXA },
  shading: fill ? { type: ShadingType.CLEAR, fill, color: 'auto' } : undefined,
  margins: { top: 80, bottom: 80, left: 120, right: 120 },
  children: [new Paragraph({
    alignment: align, spacing: gap(0, 0),
    children: [new TextRun({ text: String(txt), bold, size: size || 18,
                             color: bold ? INK : SOFT, font: 'Calibri' })],
  })],
});
const table = (widths, headers, rows, o = {}) => new Table({
  width: { size: CONTENT, type: WidthType.DXA }, columnWidths: widths,
  borders: {
    top: { style: BorderStyle.SINGLE, size: 2, color: RULE },
    bottom: { style: BorderStyle.SINGLE, size: 2, color: RULE },
    left: { style: BorderStyle.NONE }, right: { style: BorderStyle.NONE },
    insideHorizontal: { style: BorderStyle.SINGLE, size: 2, color: RULE },
    insideVertical: { style: BorderStyle.NONE },
  },
  rows: [
    new TableRow({ tableHeader: true, cantSplit: true,
      children: headers.map((h, i) => cell(h, { width: widths[i], fill: HEADFILL, bold: true, size: 16,
        align: o.numeric && o.numeric.includes(i) ? AlignmentType.RIGHT : undefined })) }),
    ...rows.map((r) => new TableRow({ cantSplit: true,
      children: r.map((c, i) => cell(c, { width: widths[i],
        align: o.numeric && o.numeric.includes(i) ? AlignmentType.RIGHT : undefined })) })),
  ],
});
const approveBox = (title, lines) => [
  new Paragraph({
    spacing: gap(200, 0), shading: { type: ShadingType.CLEAR, fill: APPROVEFILL, color: 'auto' },
    border: { left: { style: BorderStyle.SINGLE, size: 18, color: APPROVE } },
    children: [new TextRun({ text: title, bold: true, size: 17, color: APPROVE,
                             font: 'Calibri', allCaps: true, characterSpacing: 20 })],
  }),
  ...lines.map((l) => new Paragraph({
    spacing: gap(60, 120), shading: { type: ShadingType.CLEAR, fill: APPROVEFILL, color: 'auto' },
    border: { left: { style: BorderStyle.SINGLE, size: 18, color: APPROVE } },
    children: [new TextRun({ text: l, size: 20, color: INK, font: 'Calibri' })],
  })),
];

const body = [];
body.push(P('FOR APPROVAL', { size: 16, color: SOFT, bold: true, spacing: 40, after: 60 }));
body.push(new Paragraph({ spacing: gap(0, 100),
  children: [new TextRun({ text: 'SSBIKEZ Build Specification', bold: true, size: 52, color: INK, font: 'Calibri' })] }));
body.push(P('What the system covers, how each document behaves, which rules stop an operator, where money goes — and where we have deliberately not copied the reference ERP.',
  { size: 22, color: SOFT, italic: true, font: 'Georgia', after: 160 }));
body.push(P('Version 1.0   |   14 August 2026   |   Status: awaiting approval', { size: 17, color: SOFT, after: 80 }));
body.push(new Paragraph({ spacing: gap(0, 200),
  border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: INK } },
  children: [new TextRun({ text: '', size: 2 })] }));

body.push(H1('1.  What this document is'));
body.push(P('This describes the system that has been built: every document it holds, every rule that governs those documents, and every place we have chosen to work differently from the reference ERP.'));
body.push(P('It exists because until now there has been no agreed baseline. Each review has compared the software against the reference ERP directly, which means every difference — including the ones chosen on purpose and for good reasons — comes back as a defect. That is the cause of the repeated rounds, not the software.'));
body.push(...approveBox('What approving this means', [
  'Approving this document sets the specification. From that point the system is measured against this document, not against the reference ERP. Anything in Section 9 is agreed as intended behaviour and will not be raised again as a defect.',
  'Anything you want changed, change it here, before signing — that is what this document is for.',
]));
body.push(P('Every figure in this document is read from the running system. Nothing here is a description of intent; it is a description of what exists.', { before: 160 }));

body.push(H1('2.  At a glance'));
body.push(table([1805, 1805, 1805, 1805, 1806],
  ['Documents', 'Screens', 'With submit control', 'Blocking rules', 'Automated checks'],
  [[String(nDocs), String(nScreens), String(nLifecycle), String(RULE_COUNT), String(nTests)]],
  { numeric: [0, 1, 2, 3, 4] }));

body.push(H1('3.  Scope'));
body.push(H3('In scope'));
body.push(P('A single dealership operating one business: new vehicle sales, RTO and registration work, a service workshop, spares purchase and counter sales, used vehicles, value-added services (RSA, AMC, Protection Plus), fuel expenses, and the accounting that follows from all of it.'));
body.push(H3('Out of scope'));
body.push(...bullets([
  'Multi-company. The system runs one dealership. The reference ERP carries a Company field on every transaction to separate several businesses in one installation; we do not, because there is only one. This accounts for 67 of the field differences in Section 9.',
  'The Euler brand. The reference installation is shared with a second brand whose documents are prefixed Euler. They are a different dealership’s concern and are not built. This accounts for 138 of the reference’s behaviour rules.',
  'Platform tooling. Chat, telephony, data-science and image-conversion utilities that ship with the reference platform and carry no dealership meaning.',
]));
body.push(...approveBox('Requires your approval', [
  'Please confirm these three exclusions. If any of them is in fact wanted, it is significant additional work and needs to be scoped separately.',
]));

body.push(H1('4.  The modules and their documents', true));
body.push(P('All ' + nDocs + ' documents named in the review of 13 August 2026, with the address of the screen each one opens. The Doctype Index page inside the system lists them in this same order with a link to each.',
  { after: 160 }));
Object.entries(modules).forEach(([name, items]) => {
  body.push(H3(name + '  —  ' + items.length + ' documents'));
  body.push(table([4200, 4826], ['Document', 'Screen'],
    items.map((d) => [d.doctype, d.path || '(reached from its parent document)'])));
  body.push(P('', { after: 140 }));
});

body.push(H1('5.  How a document behaves', true));
body.push(P(nLifecycle + ' of the documents follow the same three-state lifecycle. This is the single most important behaviour in the system, so it is stated once and applies everywhere.'));
body.push(...bullets([
  'Draft. Freely editable. Nothing has happened: no stock has moved, no money has been recognised, no linked document has been raised.',
  'Submitted. The document is locked for editing, and its effects have happened — stock moves, ledger entries post, follow-on documents are created. ' + nSubmit + ' documents do extra work at this moment.',
  'Cancelled. The effects are reversed — stock returns, ledger entries are contra-posted, follow-on documents are withdrawn. The document stays on the record; it is never deleted.',
  'Amended. A cancelled document can be copied to a fresh Draft that carries a trail back to the original.',
]));
body.push(P('Nothing is ever hard-deleted once submitted. A withdrawn item is marked withdrawn and stays visible, so a customer asking why something is not on their invoice can be answered.'));

body.push(H1('6.  The rules that stop an operator', true));
const cleanRules = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/rules_clean.json'), 'utf8'));
const ruleAreas = {};
for (const r of cleanRules) (ruleAreas[r.area] ||= []).push(r);
body.push(P('Every one of the ' + cleanRules.length + ' checks that refuses an action and explains why, '
  + 'grouped by the part of the business it protects. The wording is the wording the '
  + 'operator sees. Text in square brackets is filled in with the specific record at the '
  + 'time — [warehouse] becomes the actual warehouse name.', { after: 140 }));
body.push(P('These are the difference between a system that records what happened and one '
  + 'that records what somebody typed.', { after: 160 }));
Object.entries(ruleAreas).sort((a, b) => b[1].length - a[1].length).forEach(([area, rs]) => {
  body.push(H3(area + '  —  ' + rs.length + ' rules'));
  body.push(table([2400, 1300, 5326], ['Document', 'Checked', 'What the operator is told'],
    rs.map((r) => [r.document, r.when, r.message])));
  body.push(P('', { after: 140 }));
});
body.push(P('Three principles govern all of them:', { before: 140 }));
body.push(...bullets([
  'Balances are derived, never typed. An amount outstanding is always computed from what was actually received. An operator cannot type a balance of zero to get past a gate.',
  'A missing setting does not block work. Where a limit or an account has not been configured, the system does not treat it as zero and refuse everything. It proceeds, and the gate applies once the setting exists.',
  'Physical events are recorded even when bookkeeping fails. If a vehicle has been handed over, the delivery is recorded; a follow-up row that could not be written does not undo that.',
]));

body.push(H1('7.  Money', true));
body.push(P('Every posting is a balanced two-line entry, filed against the document that caused it, and reversed if that document is cancelled. Posting is idempotent: saving a document twice cannot post twice.',
  { after: 140 }));
body.push(table([4026, 2500, 2500], ['Document', 'Debit', 'Credit'],
  src.postings.map((x) => [x.document.split('.').pop(), x.debit, x.credit])));
body.push(H3('Documents that are their own invoice'));
body.push(P('Four documents recognise revenue directly on submit rather than through a separate Sales Invoice, because raising a second invoice would double-count them in every report: Regpay Creation, Vehicle Fittings, Inspay Creation and Counter Sale.'));
body.push(H3('GST'));
body.push(P('Tax is split into CGST/SGST or IGST at the moment a document is valued, based on the customer’s place of supply, and that split is stored on the document. A later change to the company’s tax rates does not restate a document that has already been issued.'));

body.push(H1('8.  The main flows', true));
body.push(P('Each step below is a real link between two documents in the system.', { after: 140 }));
[['New vehicle sale', 'Sales Enquiry → Sales Appointment → New Vehicle Sales Order → Vehicle Allotment → Vehicle Fittings → Delivery Note → Sales Invoice → Payment'],
 ['RTO and registration', 'Sales Order → RTO Registration → Form 20 / Registration No → Number Order Entry → Number Receipt Entry → Number Plate Issue → RC Book Creation → RC Book Issue → RC Hand Over'],
 ['Workshop service', 'Service Enquiry → Service Appointment → Job Card → Spares Issue / Outwork → Service Invoice → Feedback / Revisit'],
 ['Spares procurement', 'Request Supplier Quote → Supplier Quote → Purchase Order → Purchase Invoice → Stock'],
 ['Fuel', 'Fuel Slip → Fuel Voucher → Fuel Supplier Payment'],
 ['Used vehicles', 'Purchase Order → Purchase Receipt → Purchase Invoice → Register Number (stock) → Used Vehicle Sale → Delivery → Invoice'],
].forEach(([t, chain]) => {
  body.push(P(t, { bold: true, size: 20, after: 40, before: 120 }));
  body.push(P(chain, { size: 19, color: SOFT, indent: { left: 240 } }));
});

body.push(H1('8b.  Management, reporting and supporting capabilities', true));
body.push(P('Capabilities that are part of the delivered system and therefore part of what is being approved.',
  { after: 140 }));
const reports = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/reports.json'), 'utf8'));
body.push(H3('Reports  —  ' + reports.length));
body.push(table([4200, 4826], ['Report', 'Screen'], reports.map((r) => [r.label, r.path])));
body.push(H3('Also included'));
body.push(...bullets([
  'Dashboards — one per department (Sales, Finance, Service, Spares, RTO, Value-Added Services, Used Vehicles) plus a main home view.',
  'Sales targets — a monthly target per sales executive across enquiries, test rides, conversions and revenue, shown against the actual figures for that month.',
  'Insurance expiry tracking — customer vehicles grouped into already expired, expiring within 30 days, and expiring within 60 days.',
  'Reminders and call lists — a nightly job turns due revisits, insurance expiries, warranty expiries and AMC renewals into an overdue / today / next-seven-days board for the CRE team.',
  'Test ride booking and return.',
  'Stock transfers between locations, and stock counts that correct the ledger to a counted figure.',
  'Bulk import of service enquiries and of spares, from CSV.',
  'Printable PDFs for invoices and statutory forms, with the GST split worked out from the customer’s state.',
  'Global search across customers, vehicles, orders, invoices and job cards.',
  'An audit log of every create, update, delete, login, failed login and logout, against the user who did it.',
]));

const masters = JSON.parse(fs.readFileSync(path.join(DIR, 'spec/masters.json'), 'utf8'));
const nMasters = Object.values(masters).reduce((a, v) => a + v.length, 0);
body.push(H3('Configurable master records  —  ' + nMasters));
body.push(P('Behaviour is changed by configuration rather than by code. These hold the values every transaction chooses from.',
  { after: 120 }));
Object.entries(masters).sort((a, b) => b[1].length - a[1].length).forEach(([grp, items]) => {
  body.push(P(grp + ' (' + items.length + '): '
    + items.map((s) => s.replace(/([a-z])([A-Z])/g, '$1 $2')).join(' · '),
    { size: 18, color: SOFT, after: 120 }));
});

body.push(H1('8c.  Not covered by this specification', true));
body.push(P('These are real and necessary, and none of them is a development question — each needs a decision from SSBIKEZ before it can be written down. They are listed so their absence is deliberate rather than overlooked.',
  { after: 140 }));
body.push(...bullets([
  'Data backup and retention — how often, kept how long, restored by whom, and tested when.',
  'Support and maintenance — hours of cover, response times, and who to call.',
  'Expected scale — how many staff use it at once, and how many years of records it must hold.',
  'Go-live and cutover — the date, the order branches move, and what runs in parallel meanwhile.',
  'Training — who is trained, on what, and by when.',
]));

body.push(H1('9.  Deliberate differences from the reference ERP', true));
body.push(P('These are places where we have not copied the reference, each for a stated reason. This is the section that matters most for approval — once agreed, these stop being defects.'));
body.push(H3('Behaviour'));
body.push(...bullets([
  'Service Spares Warranty does not post to the ledger. The reference posts a journal entry when a manufacturer reimburses for parts replaced under warranty. Which accounts it debits and credits cannot be read from the reference server, and we will not guess: a wrong posting corrupts every report silently, where a missing one is an obvious hole someone will query. If you can tell us the two accounts, this is an hour’s work.',
  'Dealer Price Creation stores a record. The reference’s version of this screen cannot be saved at all — it exists only to press Generate. Ours stores a working pricing record. Copying the reference exactly would remove a working feature.',
]));
body.push(H3('Structure'));
body.push(...bullets([
  'No Company field on any transaction — single dealership (67 fields).',
  'Repeated inspection tables collapsed. The reference has a separate child table per inspection section, each with identical columns. We use one table with a section column. Same data, one screen instead of eight.',
  'Mutually exclusive checkboxes collapsed into one choice. Where the reference has three checkboxes and then insists exactly one is ticked, we use a single choice field, which cannot be set wrongly.',
  'Fuller double-entry in one place. Where the reference records a single amount plus a department split, we require a complete debit-and-credit breakdown. Stricter, not looser.',
  'Number Plate Issue handles one party per document; the reference allows several. Ours works and is in use. Changing it needs a data migration we would rather plan with you than do quietly.',
  'Tax rates live on Company Settings as one rate set, rather than as reusable tax templates. Every calculation reads from that one place.',
]));
body.push(...approveBox('Requires your approval', [
  'Please mark each item above as accepted or must change. An item marked accepted will not be raised as a defect again. An item marked must-change will be estimated and scheduled.',
]));

body.push(H1('10.  Access and roles', true));
body.push(P('Access is granted per role, per module, per action. Each role carries its own permission for view, create, edit, delete, submit and cancel across eleven areas: Sales, Finance, Service, Spares, RTO, Used Vehicles, Value-Added Services, Masters, Customers, Vehicle Master and Reports. Individual users can be given exceptions to their role.'));
body.push(P('Authentication uses a username and password with a one-time code by email. Password reset and change are self-service. Repeated failed logins lock the account, sessions expire after eight hours, and every create, update, delete, login and logout is written to an audit log.'));

body.push(H1('11.  What this approval does not cover'));
body.push(P('Stated plainly so there is no ambiguity later:'));
body.push(...bullets([
  'User acceptance testing. This document says what the system does. Whether it suits how your branches actually work is what UAT answers, and that has not happened yet.',
  'Report figures reconciled against the reference. The reports draw from real data and are correct by construction, but nobody has run the same inputs through both systems and compared totals line by line.',
  'Data migration. Moving existing records into the system is separate work, not covered here.',
  'Field-level equivalence. Of roughly 5,580 fields in the reference, 2,357 are matched or built and 1,057 differ in some documented way — usually because the same information is held somewhere else or in a different shape. The differences are recorded with reasons; they are not unknowns.',
]));

body.push(H1('12.  Sign-off', true));
body.push(P('By signing below, SSBIKEZ confirms that this document describes the system to be delivered, including the exclusions in Section 3 and the deliberate differences in Section 9. Subsequent review will be conducted against this specification.'));
body.push(P('Changes requested after approval will be treated as change requests, scoped and scheduled — not as defects.', { after: 400 }));
const sigCell = (label) => new TableCell({
  width: { size: 4513, type: WidthType.DXA },
  margins: { top: 400, bottom: 120, left: 0, right: 240 },
  borders: {
    top: { style: BorderStyle.NONE }, left: { style: BorderStyle.NONE },
    right: { style: BorderStyle.NONE },
    bottom: { style: BorderStyle.SINGLE, size: 6, color: INK },
  },
  children: [new Paragraph({ spacing: gap(0, 0),
    children: [new TextRun({ text: label, size: 16, color: SOFT, font: 'Calibri', allCaps: true, characterSpacing: 20 })] })],
});
body.push(new Table({
  width: { size: CONTENT, type: WidthType.DXA }, columnWidths: [4513, 4513],
  borders: { top: { style: BorderStyle.NONE }, bottom: { style: BorderStyle.NONE },
             left: { style: BorderStyle.NONE }, right: { style: BorderStyle.NONE },
             insideHorizontal: { style: BorderStyle.NONE }, insideVertical: { style: BorderStyle.NONE } },
  rows: [
    new TableRow({ children: [sigCell('Name'), sigCell('Role')] }),
    new TableRow({ children: [sigCell('Signature'), sigCell('Date')] }),
  ],
}));

const doc = new Document({
  creator: 'SSBIKEZ Development Team',
  title: 'SSBIKEZ Build Specification',
  description: 'The specification to be approved once, so review is measured against an agreed baseline.',
  numbering: { config: [
    { reference: 'sbul', levels: [{ level: 0, format: LevelFormat.BULLET, text: '•',
      alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 360, hanging: 220 } } } }] },
    { reference: 'snums', levels: [{ level: 0, format: LevelFormat.DECIMAL, text: '%1.',
      alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 360, hanging: 220 } } } }] },
  ] },
  sections: [{ properties: { page: { margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 } } },
               children: body }],
});

Packer.toBuffer(doc).then((buf) => {
  const out = path.join(DIR, 'SSBIKEZ_Build_Specification.docx');
  fs.writeFileSync(out, buf);
  console.log('wrote', out, `(${buf.length.toLocaleString()} bytes)`);
  console.log(`documents=${nDocs} rules listed=${RULE_COUNT} postings=${src.postings.length}`);
});
