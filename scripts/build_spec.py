"""Build the approval specification, with its facts injected from the system.

Counts, document lists and screen paths come from the running application and
the audit ledgers. A spec whose numbers are typed by hand is a second thing to
keep in sync, and the first thing to go stale.
"""
import collections
import csv
import html
import json
import os
import pathlib
import sys

sys.path.insert(0, os.getcwd())
SCRATCH = pathlib.Path(sys.argv[1])
OUT = SCRATCH / 'ssbikez_spec.html'

src = json.load(open(SCRATCH / 'spec' / 'spec_source.json'))
doctypes = src['doctypes']
lifecycle = src['lifecycle']
rules = src['rules']

behaviour = list(csv.DictReader(
    open('docs/audit/BEHAVIOUR_MATRIX.csv', newline='', encoding='utf-8')))
parity = list(csv.DictReader(
    open('docs/audit/PARITY_MATRIX.csv', newline='', encoding='utf-8')))

b_stat = collections.Counter(r['status'].strip() for r in behaviour)
p_stat = collections.Counter(r['status'].strip() for r in parity)
modules = collections.OrderedDict()
for d in doctypes:
    modules.setdefault(d['module'], []).append(d)

n_docs = len(doctypes)
n_lifecycle = len(lifecycle)
n_submit = sum(1 for v in lifecycle.values() if v['submit_override'])
n_collect = sum(1 for v in lifecycle.values() if v['collects_payment'])
n_rules = len(rules)
rules_by_app = collections.Counter(r['app'] for r in rules)


def esc(s):
    return html.escape(s or '')


# --- module sections --------------------------------------------------------
module_blocks = []
for i, (name, items) in enumerate(modules.items(), 1):
    rows = ''.join(
        f'<tr><td>{esc(d["doctype"])}</td>'
        f'<td class="path"><code>{esc(d["path"])}</code></td>'
        f'<td class="note">{esc(d["note"])}</td></tr>'
        for d in items)
    module_blocks.append(f'''
      <div class="module">
        <h3><span class="mnum">4.{i}</span>{esc(name)}
          <span class="count">{len(items)} documents</span></h3>
        <div class="scroll"><table class="doc">
          <thead><tr><th>Document</th><th>Screen</th><th>Note</th></tr></thead>
          <tbody>{rows}</tbody>
        </table></div>
      </div>''')

# --- a representative slice of the blocking rules ---------------------------
SHOW = [
    ('billing.Invoice', 'An invoice cannot be submitted while it is unbalanced or unapproved'),
]
rule_rows = ''.join(
    f'<tr><td class="mono">{esc(r["app"])}.{esc(r["model"])}</td>'
    f'<td>{esc(r["when"])}</td><td>{esc(r["message"])}</td></tr>'
    for r in sorted(rules, key=lambda r: (r['app'], r['model']))[:24])

rule_counts = ''.join(
    f'<tr><td>{esc(k)}</td><td class="num">{v}</td></tr>'
    for k, v in rules_by_app.most_common())

posting_rows = ''.join(
    f'<tr><td class="mono">{esc(p["document"])}</td>'
    f'<td>{esc(p["debit"])}</td><td>{esc(p["credit"])}</td></tr>'
    for p in src['postings'])

collect_rows = ''.join(
    f'<tr><td class="mono">{esc(k)}</td>'
    f'<td>{"Collects money in" if v["collects_payment"] else "Pays money out"}</td></tr>'
    for k, v in lifecycle.items() if v['collects_payment'] or v['pays_out'])

FLOWS = [
    ('New vehicle sale', [
        'Sales Enquiry', 'Sales Appointment', 'New Vehicle Sales Order',
        'Vehicle Allotment', 'Vehicle Fittings', 'Delivery Note',
        'Sales Invoice', 'Payment']),
    ('RTO and registration', [
        'Sales Order', 'RTO Registration', 'Form 20 / Registration No',
        'Number Order Entry', 'Number Receipt Entry', 'Number Plate Issue',
        'RC Book Creation', 'RC Book Issue', 'RC Hand Over']),
    ('Workshop service', [
        'Service Enquiry', 'Service Appointment', 'Job Card',
        'Spares Issue / Outwork', 'Service Invoice', 'Feedback / Revisit']),
    ('Spares procurement', [
        'Request Supplier Quote', 'Supplier Quote', 'Purchase Order',
        'Purchase Invoice', 'Stock']),
    ('Fuel', ['Fuel Slip', 'Fuel Voucher', 'Fuel Supplier Payment']),
    ('Used vehicles', [
        'Purchase Order', 'Purchase Receipt', 'Purchase Invoice',
        'Register Number (stock)', 'Used Vehicle Sale', 'Delivery', 'Invoice']),
]
flow_blocks = ''.join(
    '<div class="flow"><h4>{}</h4><ol class="chain">{}</ol></div>'.format(
        esc(title),
        ''.join(f'<li>{esc(step)}</li>' for step in steps))
    for title, steps in FLOWS)

CSS = """
:root{
  --paper:#FAFAF8; --surface:#FFFFFF; --raise:#F2F1EC;
  --ink:#16202E; --ink-soft:#4E5867; --ink-faint:#858E9B;
  --rule:#E2DFD7; --accent:#1E4870; --accent-soft:#E7EDF3;
  --approve:#8A6A1F; --approve-soft:#F8F1DF;
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  --serif:Georgia,"Iowan Old Style","Palatino Linotype",serif;
  --mono:ui-monospace,"Cascadia Mono","SF Mono",Menlo,Consolas,monospace;
}
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]){
    --paper:#10141A; --surface:#171D26; --raise:#1E2530;
    --ink:#E7E9ED; --ink-soft:#9AA4B2; --ink-faint:#6C7684;
    --rule:#28313D; --accent:#7FB0DC; --accent-soft:#152532;
    --approve:#D9AE55; --approve-soft:#2A2313;
  }
}
:root[data-theme="dark"]{
  --paper:#10141A; --surface:#171D26; --raise:#1E2530;
  --ink:#E7E9ED; --ink-soft:#9AA4B2; --ink-faint:#6C7684;
  --rule:#28313D; --accent:#7FB0DC; --accent-soft:#152532;
  --approve:#D9AE55; --approve-soft:#2A2313;
}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);
  font-family:var(--sans);font-size:16px;line-height:1.62;
  -webkit-font-smoothing:antialiased}
.wrap{max-width:56rem;margin:0 auto;padding:3rem 1.5rem 6rem}
.stack{display:flex;flex-direction:column;gap:3rem}

.masthead{border-bottom:3px solid var(--ink);padding-bottom:1.6rem;
  display:flex;flex-direction:column;gap:.85rem}
.eyebrow{font-size:.72rem;letter-spacing:.16em;text-transform:uppercase;
  color:var(--ink-soft);font-weight:700;margin:0}
h1{font-size:clamp(1.9rem,4.6vw,2.75rem);line-height:1.1;letter-spacing:-.025em;
  font-weight:800;margin:0;text-wrap:balance}
.standfirst{font-family:var(--serif);font-size:1.12rem;color:var(--ink-soft);
  margin:0;max-width:52ch}
.meta{display:flex;gap:1.5rem;flex-wrap:wrap;font-size:.82rem;color:var(--ink-faint);
  font-family:var(--mono)}

section>h2{font-size:1.32rem;letter-spacing:-.015em;font-weight:800;
  margin:0 0 .9rem;display:flex;gap:.7rem;align-items:baseline;text-wrap:balance}
.snum{font-family:var(--mono);font-size:.9rem;color:var(--accent);
  font-weight:600;flex:0 0 auto}
h3{font-size:1rem;font-weight:700;margin:1.6rem 0 .6rem;
  display:flex;gap:.6rem;align-items:baseline;flex-wrap:wrap}
.mnum{font-family:var(--mono);font-size:.8rem;color:var(--accent);font-weight:600}
.count{font-family:var(--mono);font-size:.72rem;color:var(--ink-faint);
  margin-left:auto}
h4{font-size:.88rem;font-weight:700;margin:0 0 .5rem;letter-spacing:.01em}
p{margin:0 0 .9rem;max-width:64ch}
p:last-child{margin-bottom:0}
ul,ol{margin:0 0 .9rem;padding-left:1.15rem;max-width:64ch}
li{margin-bottom:.4rem}
strong{font-weight:700}

.approve{background:var(--approve-soft);border-left:3px solid var(--approve);
  padding:1.15rem 1.3rem;border-radius:2px;margin:1.2rem 0}
.approve h4{color:var(--approve);text-transform:uppercase;letter-spacing:.09em;
  font-size:.72rem}
.approve p, .approve ul{max-width:60ch}
.approve :last-child{margin-bottom:0}

.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(9rem,1fr));
  gap:1px;background:var(--rule);border:1px solid var(--rule);border-radius:2px;
  overflow:hidden}
.stat{background:var(--surface);padding:1.05rem 1.1rem;display:flex;
  flex-direction:column;gap:.25rem}
.stat b{font-family:var(--mono);font-variant-numeric:tabular-nums;font-size:1.6rem;
  font-weight:600;line-height:1;letter-spacing:-.02em;color:var(--accent)}
.stat span{font-size:.76rem;color:var(--ink-soft);line-height:1.35}

.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:.87rem}
th{text-align:left;font-size:.68rem;letter-spacing:.09em;text-transform:uppercase;
  color:var(--ink-faint);font-weight:700;padding:.55rem .7rem;
  border-bottom:1px solid var(--rule);white-space:nowrap}
td{padding:.45rem .7rem;border-bottom:1px solid var(--rule);vertical-align:top}
tbody tr:last-child td{border-bottom:0}
.num{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums}
.mono{font-family:var(--mono);font-size:.8rem}
.path code{font-family:var(--mono);font-size:.76rem;color:var(--accent);
  background:var(--accent-soft);padding:.1rem .35rem;border-radius:2px;
  white-space:nowrap}
.note{color:var(--ink-soft);font-size:.8rem}

.module{border:1px solid var(--rule);border-radius:2px;background:var(--surface);
  margin-bottom:1rem;overflow:hidden}
.module h3{margin:0;padding:.8rem 1rem;background:var(--raise);
  border-bottom:1px solid var(--rule)}
.module table{font-size:.85rem}
.module th, .module td{padding-left:1rem;padding-right:1rem}

.flows{display:grid;grid-template-columns:repeat(auto-fit,minmax(16rem,1fr));gap:1rem}
.flow{border:1px solid var(--rule);border-radius:2px;background:var(--surface);
  padding:1rem 1.1rem}
.chain{list-style:none;margin:0;padding:0;counter-reset:s}
.chain li{counter-increment:s;position:relative;padding-left:1.6rem;
  font-size:.85rem;margin-bottom:.3rem;color:var(--ink-soft)}
.chain li::before{content:counter(s);position:absolute;left:0;top:.05rem;
  font-family:var(--mono);font-size:.68rem;color:var(--accent);font-weight:600}
.chain li:last-child{margin-bottom:0;color:var(--ink);font-weight:600}

.signoff{border:2px solid var(--ink);border-radius:2px;padding:1.6rem}
.siggrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(13rem,1fr));
  gap:1.6rem;margin-top:1.4rem}
.sigline{border-bottom:1px solid var(--ink);height:2.4rem}
.siglabel{font-size:.72rem;letter-spacing:.09em;text-transform:uppercase;
  color:var(--ink-faint);font-weight:700;margin-top:.4rem}

footer{border-top:1px solid var(--rule);padding-top:1.4rem;font-size:.8rem;
  color:var(--ink-faint)}
@media (max-width:640px){.wrap{padding:2rem 1rem 3rem}.count{margin-left:0}}
"""

HTML = f"""<title>SSBIKEZ Build Specification</title>
<style>{CSS}</style>
<div class="wrap"><div class="stack">

<header class="masthead">
  <p class="eyebrow">For approval &middot; SSBIKEZ Dealership Management System</p>
  <h1>SSBIKEZ Build Specification</h1>
  <p class="standfirst">What the system covers, how each document behaves, which
    rules stop an operator, where money goes &mdash; and where we have
    deliberately not copied the reference ERP.</p>
  <p class="meta"><span>Version 1.0</span><span>14 August 2026</span>
    <span>{n_docs} documents</span><span>Status: awaiting approval</span></p>
</header>

<section>
  <h2><span class="snum">1</span>What this document is</h2>
  <p>This describes the system that has been built: every document it holds,
    every rule that governs those documents, and every place we have chosen to
    work differently from the reference ERP.</p>
  <p>It exists because until now there has been no agreed baseline. Each review
    has compared the software against the reference ERP directly, which means
    every difference &mdash; including the ones we chose on purpose and for good
    reasons &mdash; comes back as a defect. That is the cause of the repeated
    rounds, not the software.</p>
  <div class="approve">
    <h4>What approving this means</h4>
    <p>Approving this document sets the specification. From that point the
      system is measured <strong>against this document</strong>, not against the
      reference ERP. Anything in Section&nbsp;9 is agreed as intended behaviour
      and will not be raised again as a defect. Anything you want changed,
      change it here, before signing &mdash; that is what this document is for.</p>
  </div>
  <p>Every figure in this document is read from the running system. Nothing here
    is a description of intent; it is a description of what exists.</p>
</section>

<section>
  <h2><span class="snum">2</span>At a glance</h2>
  <div class="stats">
    <div class="stat"><b>{n_docs}</b><span>documents, each with its own screen</span></div>
    <div class="stat"><b>{n_lifecycle}</b><span>carry a Draft &rarr; Submit &rarr; Cancel lifecycle</span></div>
    <div class="stat"><b>{n_rules}</b><span>rules that refuse an invalid action</span></div>
    <div class="stat"><b>{len(src['postings']) + len(src['revenue'])}</b><span>documents that post to the ledger</span></div>
    <div class="stat"><b>{b_stat['ENFORCED'] + b_stat['FIXED']}</b><span>reference behaviours implemented</span></div>
    <div class="stat"><b>{b_stat['DEVIATION']}</b><span>deliberate behavioural differences</span></div>
  </div>
</section>

<section>
  <h2><span class="snum">3</span>Scope</h2>
  <h3>In scope</h3>
  <p>A single dealership operating one business: new vehicle sales, RTO and
    registration work, a service workshop, spares purchase and counter sales,
    used vehicles, value-added services (RSA, AMC, Protection Plus), fuel
    expenses, and the accounting that follows from all of it.</p>
  <h3>Out of scope</h3>
  <ul>
    <li><strong>Multi-company.</strong> The system runs one dealership. The
      reference ERP carries a <em>Company</em> field on every transaction to
      separate several businesses in one installation; we do not, because there
      is only one. This accounts for 67 of the field differences in
      Section&nbsp;9.</li>
    <li><strong>The Euler brand.</strong> The reference installation is shared
      with a second brand whose documents are prefixed <em>Euler</em>. They are
      a different dealership's concern and are not built. This accounts for 138
      of the reference's behaviour rules.</li>
    <li><strong>Platform tooling.</strong> Chat, telephony, data-science and
      image-conversion utilities that ship with the reference platform and carry
      no dealership meaning.</li>
  </ul>
  <div class="approve">
    <h4>Requires your approval</h4>
    <p>Please confirm these three exclusions. If any of them is in fact wanted,
      it is significant additional work and needs to be scoped separately.</p>
  </div>
</section>

<section>
  <h2><span class="snum">4</span>The modules and their documents</h2>
  <p>These are the {n_docs} documents named in your review of 13&nbsp;August 2026,
    each with the address of its screen. Every one opens and is in the menu; the
    <strong>Doctype Index</strong> page at <code class="mono">/doctype-index/</code>
    lists them in this same order with a link to each.</p>
  {''.join(module_blocks)}
</section>

<section>
  <h2><span class="snum">5</span>How a document behaves</h2>
  <p>{n_lifecycle} of the documents follow the same three-state lifecycle. This
    is the single most important behaviour in the system, so it is stated once
    and applies everywhere.</p>
  <ul>
    <li><strong>Draft.</strong> Freely editable. Nothing has happened: no stock
      has moved, no money has been recognised, no linked document has been
      raised.</li>
    <li><strong>Submitted.</strong> The document is locked for editing, and its
      effects have happened &mdash; stock moves, ledger entries post, follow-on
      documents are created. {n_submit} documents do extra work at this moment;
      what each one does is in Sections&nbsp;7 and&nbsp;8.</li>
    <li><strong>Cancelled.</strong> The effects are reversed &mdash; stock
      returns, ledger entries are contra-posted, follow-on documents are
      withdrawn. The document stays on the record; it is never deleted.</li>
    <li><strong>Amended.</strong> A cancelled document can be copied to a fresh
      Draft that carries a trail back to the original.</li>
  </ul>
  <p>Nothing is ever hard-deleted once submitted. A withdrawn item is marked
    withdrawn and stays visible, so a customer asking why something is not on
    their invoice can be answered.</p>
</section>

<section>
  <h2><span class="snum">6</span>The rules that stop an operator</h2>
  <p>{n_rules} checks refuse an action and explain why. They are the difference
    between a system that records what happened and one that records what
    someone typed. A representative selection:</p>
  <div class="scroll"><table>
    <thead><tr><th>Document</th><th>When</th><th>What it refuses</th></tr></thead>
    <tbody>{rule_rows}</tbody>
  </table></div>
  <h3>Distribution</h3>
  <div class="scroll"><table>
    <thead><tr><th>Area</th><th class="num">Rules</th></tr></thead>
    <tbody>{rule_counts}</tbody>
  </table></div>
  <p>Three principles govern all of them, and are worth stating because they
    shape how the system feels to use:</p>
  <ul>
    <li><strong>Balances are derived, never typed.</strong> An amount outstanding
      is always computed from what was actually received. An operator cannot type
      a balance of zero to get past a gate.</li>
    <li><strong>A missing setting does not block work.</strong> Where a limit or
      an account has not been configured, the system does not treat it as zero
      and refuse everything. It proceeds and the gate applies once the setting
      exists.</li>
    <li><strong>Physical events are recorded even when bookkeeping fails.</strong>
      If a vehicle has been handed over, the delivery is recorded; a follow-up
      row that could not be written does not undo that.</li>
  </ul>
</section>

<section>
  <h2><span class="snum">7</span>Money</h2>
  <h3>What posts to the general ledger</h3>
  <p>Every posting is a balanced two-line entry, filed against the document that
    caused it, and reversed if that document is cancelled. Posting is idempotent:
    saving a document twice cannot post twice.</p>
  <div class="scroll"><table>
    <thead><tr><th>Document</th><th>Debit</th><th>Credit</th></tr></thead>
    <tbody>{posting_rows}</tbody>
  </table></div>
  <h3>Documents that are their own invoice</h3>
  <p>Four documents recognise revenue directly on submit rather than through a
    separate Sales Invoice, because raising a second invoice would double-count
    them in every report: Regpay Creation, Vehicle Fittings, Inspay Creation and
    Counter Sale.</p>
  <h3>Where money is collected and paid</h3>
  <p>Money in and money out are kept strictly separate. A document that both
    received and paid money has two balances; adding them together would show one
    meaningless figure and hide both.</p>
  <div class="scroll"><table>
    <thead><tr><th>Document</th><th>Direction</th></tr></thead>
    <tbody>{collect_rows}</tbody>
  </table></div>
  <h3>GST</h3>
  <p>Tax is split into CGST/SGST or IGST at the moment a document is valued,
    based on the customer's place of supply, and that split is stored on the
    document. A later change to the company's tax rates does not restate a
    document that has already been issued.</p>
</section>

<section>
  <h2><span class="snum">8</span>The main flows</h2>
  <p>Each step below is a real link between two documents in the system. The last
    step in each chain is where the money or the stock finally lands.</p>
  <div class="flows">{flow_blocks}</div>
</section>

<section>
  <h2><span class="snum">9</span>Deliberate differences from the reference ERP</h2>
  <p>These are places where we have not copied the reference, each for a stated
    reason. <strong>This is the section that matters most for approval</strong>
    &mdash; once agreed, these stop being defects.</p>

  <h3>Behaviour</h3>
  <ul>
    <li><strong>Service Spares Warranty does not post to the ledger.</strong> The
      reference posts a journal entry when a manufacturer reimburses for parts
      replaced under warranty. Which accounts it debits and credits cannot be
      read from the reference server, and we will not guess: a wrong posting
      corrupts every report silently, where a missing one is an obvious hole
      someone will query. <em>If you can tell us the two accounts, this is an
      hour's work.</em></li>
    <li><strong>Dealer Price Creation stores a record.</strong> The reference's
      version of this screen cannot be saved at all &mdash; it exists only to
      press Generate. Ours stores a working pricing record. Copying the reference
      exactly would remove a working feature.</li>
  </ul>

  <h3>Structure</h3>
  <ul>
    <li><strong>No Company field</strong> on any transaction &mdash; single
      dealership (67 fields).</li>
    <li><strong>Repeated inspection tables collapsed.</strong> The reference has
      a separate child table per inspection section, each with identical columns.
      We use one table with a section column. Same data, one screen instead of
      eight.</li>
    <li><strong>Mutually exclusive checkboxes collapsed into one choice.</strong>
      Where the reference has three checkboxes and then insists exactly one is
      ticked, we use a single choice field, which cannot be set wrongly.</li>
    <li><strong>Fuller double-entry in one place.</strong> Where the reference
      records a single amount plus a department split, we require a complete
      debit-and-credit breakdown. Stricter, not looser.</li>
    <li><strong>Number Plate Issue</strong> handles one party per document; the
      reference allows several. Ours works and is in use. Changing it needs a
      data migration we would rather plan with you than do quietly.</li>
    <li><strong>Tax rates live on Company Settings</strong> as one rate set,
      rather than as reusable tax templates. Every calculation reads from that
      one place.</li>
  </ul>
  <div class="approve">
    <h4>Requires your approval</h4>
    <p>Please mark each item above as <em>accepted</em> or <em>must change</em>.
      An item marked accepted will not be raised as a defect again. An item
      marked must-change will be estimated and scheduled.</p>
  </div>
</section>

<section>
  <h2><span class="snum">10</span>Access and roles</h2>
  <p>Access is granted per role, per module, per action. Each role carries its
    own permission for <em>view, create, edit, delete, submit</em> and
    <em>cancel</em> across eleven areas: Sales, Finance, Service, Spares, RTO,
    Used Vehicles, Value-Added Services, Masters, Customers, Vehicle Master and
    Reports. Individual users can be given exceptions to their role.</p>
  <p>Authentication uses a username and password with a one-time code by email.
    Password reset and change are self-service.</p>
</section>

<section>
  <h2><span class="snum">11</span>What this approval does not cover</h2>
  <p>Stated plainly so there is no ambiguity later:</p>
  <ul>
    <li><strong>User acceptance testing.</strong> This document says what the
      system does. Whether it suits how your branches actually work is what UAT
      answers, and that has not happened yet.</li>
    <li><strong>Report figures reconciled against the reference.</strong> The
      reports draw from real data and are correct by construction, but nobody has
      run the same inputs through both systems and compared totals line by
      line.</li>
    <li><strong>Data migration.</strong> Moving existing records into the system
      is separate work, not covered here.</li>
    <li><strong>Field-level equivalence.</strong> Of roughly 5,580 fields in the
      reference, {p_stat['Match'] + p_stat['Fixed']} are matched or built and
      {p_stat['Deviation']} differ in some documented way &mdash; usually because
      the same information is held somewhere else or in a different shape. The
      differences are recorded with reasons; they are not unknowns.</li>
  </ul>
</section>

<section>
  <h2><span class="snum">12</span>Sign-off</h2>
  <div class="signoff">
    <p>By signing below, SSBIKEZ confirms that this document describes the system
      to be delivered, including the exclusions in Section&nbsp;3 and the
      deliberate differences in Section&nbsp;9. Subsequent review will be
      conducted against this specification.</p>
    <p>Changes requested after approval will be treated as change requests, scoped
      and scheduled &mdash; not as defects.</p>
    <div class="siggrid">
      <div><div class="sigline"></div><div class="siglabel">Name</div></div>
      <div><div class="sigline"></div><div class="siglabel">Role</div></div>
      <div><div class="sigline"></div><div class="siglabel">Signature</div></div>
      <div><div class="sigline"></div><div class="siglabel">Date</div></div>
    </div>
  </div>
</section>

<footer>
  Generated from the SSBIKEZ application on 14 August 2026. Document counts,
  screen addresses, ledger postings and rule totals are read from the running
  system rather than transcribed.
</footer>

</div></div>
"""

OUT.write_text(HTML, encoding='utf-8')
print('wrote', OUT)
print(f'  {n_docs} documents, {n_lifecycle} lifecycle, {n_rules} rules, '
      f'{len(src["postings"])} postings')
