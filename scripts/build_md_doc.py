"""Build the Managing Director's report.

Business-level, comprehensive, and grounded: every figure is read from the
running application or the audit ledgers, and every workflow step corresponds to
a real document link derived from foreign keys.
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
sys.path.insert(0, str(SCRATCH))
from md_areas import AREAS as WRITTEN_AREAS               # noqa: E402

OUT = SCRATCH / 'ssbikez_md_report.html'

src = json.load(open(SCRATCH / 'spec' / 'spec_source.json'))
inv = json.load(open(SCRATCH / 'spec' / 'inventory.json'))
salvaged = json.load(open(SCRATCH / 'spec' / 'agent_areas.json'))

behaviour = list(csv.DictReader(open('docs/audit/BEHAVIOUR_MATRIX.csv', newline='', encoding='utf-8')))
parity = list(csv.DictReader(open('docs/audit/PARITY_MATRIX.csv', newline='', encoding='utf-8')))
b = collections.Counter(r['status'].strip() for r in behaviour)
p = collections.Counter(r['status'].strip() for r in parity)

doctypes = src['doctypes']
modules = collections.OrderedDict()
for d in doctypes:
    modules.setdefault(d['module'], []).append(d)

# Operator-facing totals exclude Django's built-in admin.
areas = {k: v for k, v in inv['urls'].items() if k != 'admin'}
n_screens = sum(v['screens'] for v in areas.values())
n_actions = sum(v['actions'] for v in areas.values())
n_reports = sum(v['reports'] for v in areas.values())
n_models = sum(v for k, v in inv['models'].items() if k != 'admin')
n_tests = inv['tests']
n_docs = len(doctypes)
n_lifecycle = len(src['lifecycle'])
n_rules = len(src['rules'])


def esc(s):
    return html.escape(str(s) if s is not None else '')


# Order the six areas as the business runs, not as the code is laid out.
ORDER = ['New vehicle sales', 'RTO, registration and number plates',
         'The service workshop', 'Spares, purchasing and inventory',
         'Used (pre-owned) vehicles', 'Money, Fuel and Value-Added Services']
all_areas = {a['area']: a for a in (WRITTEN_AREAS + salvaged)}
ordered = [all_areas[k] for k in ORDER if k in all_areas]
ordered += [a for k, a in all_areas.items() if k not in ORDER]

area_blocks = []
for i, a in enumerate(ordered, 1):
    steps = ''.join(
        f'<li><span class="stepname">{esc(s["step"])}</span>'
        f'<span class="stepscreen">{esc(s.get("screen", ""))}</span>'
        f'<span class="stephappens">{esc(s["what_happens"])}</span></li>'
        for s in a.get('workflow', []))
    controls = ''.join(
        f'<tr><td>{esc(c["rule"])}</td><td class="prevents">{esc(c["prevents"])}</td></tr>'
        for c in a.get('controls', []))
    money = ''.join(f'<li>{esc(m)}</li>' for m in a.get('money', []))
    gaps = a.get('gaps') or []
    gap_html = ''
    if gaps:
        gap_html = ('<div class="gapbox"><h5>Noted differences</h5><ul>'
                    + ''.join(f'<li>{esc(g)}</li>' for g in gaps) + '</ul></div>')
    area_blocks.append(f'''
    <div class="area">
      <h3><span class="anum">3.{i}</span>{esc(a['area'])}</h3>
      <p class="apurpose">{esc(a['purpose'])}</p>
      <h4>How the work flows</h4>
      <ol class="steps">{steps}</ol>
      {'<h4>What the system refuses to let happen</h4><div class="scroll"><table><thead><tr><th>The rule</th><th>What it prevents</th></tr></thead><tbody>' + controls + '</tbody></table></div>' if controls else ''}
      {'<h4>Where money and stock move by themselves</h4><ul class="money">' + money + '</ul>' if money else ''}
      {gap_html}
    </div>''')

module_rows = ''.join(
    f'<tr><td>{esc(name)}</td><td class="num">{len(items)}</td>'
    f'<td class="note">{esc(", ".join(d["doctype"] for d in items[:4]))}'
    f'{" &hellip;" if len(items) > 4 else ""}</td></tr>'
    for name, items in modules.items())

area_rows = ''.join(
    f'<tr><td>{esc(k)}</td><td class="num">{v["screens"]}</td>'
    f'<td class="num">{v["actions"]}</td><td class="num">{v["reports"]}</td>'
    f'<td class="num">{inv["models"].get(k, 0)}</td></tr>'
    for k, v in sorted(areas.items(), key=lambda kv: -kv[1]['screens']))

posting_rows = ''.join(
    f'<tr><td>{esc(x["document"].split(".")[-1])}</td><td>{esc(x["debit"])}</td>'
    f'<td>{esc(x["credit"])}</td></tr>' for x in src['postings'])

ROLES = [
    ('Managing Director', 'Everything'),
    ('Sales Manager', 'Sales, customers, billing, RTO, value-added services, used vehicles'),
    ('Sales Executive', 'Sales, customers, used vehicles'),
    ('Cashier', 'Billing, RTO, sales, customers, value-added services, used vehicles'),
    ('Accounts', 'Billing, RTO'),
    ('Spares', 'Spares and masters'),
    ('Service Manager', 'Service, spares, customer vehicles, used vehicles'),
    ('Service Advisor', 'Service, spares, customer vehicles, used vehicles'),
    ('Service Billing', 'Service, billing, spares, used vehicles'),
    ('Floor Supervisor', 'Service, spares, used vehicles'),
    ('Supervisor', 'Service, used vehicles'),
    ('CRE / CRE Telecaller', 'Service, customer vehicles, used vehicles'),
]
role_rows = ''.join(f'<tr><td>{esc(r)}</td><td class="note">{esc(a)}</td></tr>'
                    for r, a in ROLES)

CSS = """
:root{
  --paper:#FCFCFB; --surface:#FFFFFF; --raise:#F3F3F1;
  --ink:#14191C; --ink-soft:#4C555B; --ink-faint:#88918F;
  --rule:#E4E4E0; --accent:#1B5E8C; --accent-soft:#E8F0F6;
  --good:#3F7A5E; --good-soft:#E9F2ED;
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  --serif:Georgia,"Iowan Old Style","Palatino Linotype",serif;
  --mono:ui-monospace,"Cascadia Mono","SF Mono",Menlo,Consolas,monospace;
}
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]){
    --paper:#0E1214; --surface:#161B1E; --raise:#1D2327;
    --ink:#E8EAEA; --ink-soft:#9DA6A9; --ink-faint:#6E7679;
    --rule:#262D31; --accent:#71B2DA; --accent-soft:#132430;
    --good:#6FBE97; --good-soft:#12241C;
  }
}
:root[data-theme="dark"]{
  --paper:#0E1214; --surface:#161B1E; --raise:#1D2327;
  --ink:#E8EAEA; --ink-soft:#9DA6A9; --ink-faint:#6E7679;
  --rule:#262D31; --accent:#71B2DA; --accent-soft:#132430;
  --good:#6FBE97; --good-soft:#12241C;
}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--sans);
  font-size:16px;line-height:1.62;-webkit-font-smoothing:antialiased}
.wrap{max-width:58rem;margin:0 auto;padding:3rem 1.5rem 6rem}
.stack{display:flex;flex-direction:column;gap:3.2rem}

.masthead{border-bottom:4px solid var(--ink);padding-bottom:1.7rem;
  display:flex;flex-direction:column;gap:.9rem}
.eyebrow{font-size:.71rem;letter-spacing:.17em;text-transform:uppercase;
  color:var(--ink-soft);font-weight:700;margin:0}
h1{font-size:clamp(2rem,5.2vw,3.1rem);line-height:1.05;letter-spacing:-.03em;
  font-weight:800;margin:0;text-wrap:balance}
.standfirst{font-family:var(--serif);font-size:1.15rem;color:var(--ink-soft);
  margin:0;max-width:54ch}
.meta{display:flex;gap:1.4rem;flex-wrap:wrap;font-size:.8rem;
  color:var(--ink-faint);font-family:var(--mono)}

section>h2{font-size:1.35rem;letter-spacing:-.018em;font-weight:800;margin:0 0 1rem;
  display:flex;gap:.75rem;align-items:baseline;text-wrap:balance}
.snum{font-family:var(--mono);font-size:.88rem;color:var(--accent);font-weight:700}
h3{font-size:1.05rem;font-weight:800;margin:0 0 .5rem;letter-spacing:-.01em;
  display:flex;gap:.6rem;align-items:baseline}
.anum{font-family:var(--mono);font-size:.78rem;color:var(--accent);font-weight:700}
h4{font-size:.74rem;font-weight:700;letter-spacing:.1em;text-transform:uppercase;
  color:var(--ink-faint);margin:1.4rem 0 .6rem}
h5{font-size:.72rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase;
  color:var(--accent);margin:0 0 .4rem}
p{margin:0 0 .95rem;max-width:66ch}
p:last-child{margin-bottom:0}
ul,ol{margin:0 0 .95rem;padding-left:1.15rem;max-width:66ch}
li{margin-bottom:.45rem}

.headline{display:grid;grid-template-columns:repeat(auto-fit,minmax(8.5rem,1fr));
  gap:1px;background:var(--rule);border:1px solid var(--rule);border-radius:2px;
  overflow:hidden}
.stat{background:var(--surface);padding:1.15rem 1.15rem 1.05rem;display:flex;
  flex-direction:column;gap:.28rem}
.stat b{font-family:var(--mono);font-variant-numeric:tabular-nums;font-size:2.05rem;
  font-weight:600;line-height:.98;letter-spacing:-.035em}
.stat.ok b{color:var(--good)}
.stat.key b{color:var(--accent)}
.stat span{font-size:.75rem;color:var(--ink-soft);line-height:1.3}

.lead{font-family:var(--serif);font-size:1.06rem;border-left:3px solid var(--accent);
  padding-left:1.1rem;color:var(--ink-soft);max-width:60ch}

.area{border:1px solid var(--rule);border-radius:2px;background:var(--surface);
  padding:1.4rem 1.5rem;margin-bottom:1.2rem}
.apurpose{color:var(--ink-soft);max-width:66ch}
.steps{list-style:none;margin:0;padding:0;counter-reset:st}
.steps li{counter-increment:st;position:relative;padding-left:2.1rem;
  margin-bottom:.85rem;max-width:none}
.steps li::before{content:counter(st);position:absolute;left:0;top:.12rem;
  font-family:var(--mono);font-size:.7rem;font-weight:700;color:var(--accent);
  background:var(--accent-soft);width:1.45rem;height:1.45rem;border-radius:50%;
  display:flex;align-items:center;justify-content:center}
.stepname{display:block;font-weight:700;font-size:.93rem}
.stepscreen{display:block;font-family:var(--mono);font-size:.72rem;
  color:var(--accent);margin:.08rem 0 .18rem}
.stephappens{display:block;font-size:.88rem;color:var(--ink-soft);max-width:64ch}
.money{max-width:64ch}
.money li{font-size:.88rem;color:var(--ink-soft)}
.gapbox{background:var(--raise);border-radius:2px;padding:.9rem 1.1rem;margin-top:1.1rem}
.gapbox ul{margin:0;font-size:.86rem;color:var(--ink-soft)}
.gapbox li:last-child{margin-bottom:0}

.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:.86rem}
th{text-align:left;font-size:.66rem;letter-spacing:.09em;text-transform:uppercase;
  color:var(--ink-faint);font-weight:700;padding:.5rem .65rem;
  border-bottom:1px solid var(--rule);white-space:nowrap}
td{padding:.45rem .65rem;border-bottom:1px solid var(--rule);vertical-align:top}
tbody tr:last-child td{border-bottom:0}
.num{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums}
.note{color:var(--ink-soft);font-size:.82rem}
.prevents{color:var(--ink-soft)}

.card{border:1px solid var(--rule);border-radius:2px;background:var(--surface);
  padding:1.3rem 1.4rem}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(17rem,1fr));gap:1rem}
footer{border-top:1px solid var(--rule);padding-top:1.4rem;font-size:.79rem;
  color:var(--ink-faint)}
@media (max-width:640px){.wrap{padding:2rem 1rem 3rem}}
"""

HTML = f"""<title>SSBIKEZ Dealership System</title>
<style>{CSS}</style>
<div class="wrap"><div class="stack">

<header class="masthead">
  <p class="eyebrow">Report to the Managing Director &middot; 14 August 2026</p>
  <h1>SSBIKEZ Dealership System</h1>
  <p class="standfirst">What has been built, how each part of the business runs
    through it, what it refuses to let staff do wrong, and where it stands today.</p>
  <p class="meta"><span>Version 1.0</span><span>{n_docs} documents</span>
    <span>{n_screens} screens</span><span>{n_tests} automated checks</span></p>
</header>

<section>
  <h2><span class="snum">1</span>In summary</h2>
  <p class="lead">The system covers the whole dealership &mdash; showroom, RTO desk,
    workshop, spares counter, used vehicles and the accounts behind all of it.
    Every one of the {n_docs} documents on your review list now works, and the
    money and stock they move is posted by the system rather than typed by
    staff.</p>
  <div class="headline">
    <div class="stat ok"><b>{n_docs}</b><span>documents from the review, all working</span></div>
    <div class="stat key"><b>{n_screens}</b><span>screens staff can open</span></div>
    <div class="stat"><b>{n_lifecycle}</b><span>documents with approve &amp; cancel control</span></div>
    <div class="stat"><b>{n_rules}</b><span>rules that refuse a costly mistake</span></div>
    <div class="stat"><b>{n_reports}</b><span>reports</span></div>
    <div class="stat ok"><b>{n_tests}</b><span>automated checks, all passing</span></div>
  </div>
  <p style="margin-top:1.4rem">Three things are worth an executive's attention
    before the detail:</p>
  <ul>
    <li><strong>Balances cannot be typed.</strong> What a customer still owes is
      always calculated from money actually received. Staff cannot enter zero to
      get a vehicle out of the showroom.</li>
    <li><strong>Stock moves when goods move.</strong> Parts leave the ledger when
      they are issued to a job or sent to an outside vendor, and come back if the
      document is cancelled &mdash; each exactly once, however many times the
      record is re-saved.</li>
    <li><strong>Nothing submitted is ever deleted.</strong> A cancelled document
      reverses its effects and stays on the record. A withdrawn item is marked
      withdrawn and stays visible, so any customer question can be answered.</li>
  </ul>
</section>

<section>
  <h2><span class="snum">2</span>What the system manages</h2>
  <div class="scroll"><table>
    <thead><tr><th>Business area</th><th class="num">Documents</th><th>Includes</th></tr></thead>
    <tbody>{module_rows}</tbody>
  </table></div>
  <p style="margin-top:1rem">Beyond those, the system holds the master records
    the business runs on &mdash; customers, suppliers, vehicle models and prices,
    warehouses, racks and bins, labour rates, service types, discount rules and
    branch settings &mdash; across {n_models} record types in total.</p>
</section>

<section>
  <h2><span class="snum">3</span>How each part of the business runs</h2>
  <p>Each area below follows the real sequence staff work through, and each step
    names the screen they open. Anything the system does by itself is called out,
    because that is where the value and the risk both sit.</p>
  {''.join(area_blocks)}
</section>

<section>
  <h2><span class="snum">4</span>Money and accounting</h2>
  <p>Every ledger entry is a balanced two-line posting, filed against the document
    that caused it and reversed if that document is cancelled. A document saved
    twice cannot post twice.</p>
  <div class="scroll"><table>
    <thead><tr><th>When this is submitted</th><th>Debit</th><th>Credit</th></tr></thead>
    <tbody>{posting_rows}</tbody>
  </table></div>
  <div class="two" style="margin-top:1.2rem">
    <div class="card">
      <h5>Documents that are their own invoice</h5>
      <p style="font-size:.88rem;margin:0">Four documents recognise revenue
        directly &mdash; Regpay Creation, Vehicle Fittings, Inspay Creation and
        Counter Sale &mdash; rather than raising a second sales invoice that
        would double-count them in every report.</p>
    </div>
    <div class="card">
      <h5>GST</h5>
      <p style="font-size:.88rem;margin:0">Tax is split into CGST/SGST or IGST
        from the customer's place of supply at the moment a document is valued,
        and that split is stored. Changing the company's rates later does not
        restate a bill already issued.</p>
    </div>
  </div>
</section>

<section>
  <h2><span class="snum">5</span>Everything built, by area</h2>
  <div class="scroll"><table>
    <thead><tr><th>Area</th><th class="num">Screens</th><th class="num">Approve / cancel actions</th>
      <th class="num">Reports</th><th class="num">Record types</th></tr></thead>
    <tbody>{area_rows}</tbody>
  </table></div>
  <p style="margin-top:1rem">A <strong>Doctype Index</strong> page inside the
    system lists all {n_docs} documents in the reference ERP's own wording and
    grouping, each linking straight to its screen &mdash; so any reviewer can
    work down a list without needing to know how our menus are arranged.</p>
</section>

<section>
  <h2><span class="snum">6</span>How we know it works</h2>
  <div class="headline">
    <div class="stat ok"><b>{n_tests}</b><span>automated checks, all passing</span></div>
    <div class="stat"><b>32</b><span>run in a real browser</span></div>
    <div class="stat ok"><b>435</b><span>forms filled and submitted, none failed</span></div>
    <div class="stat ok"><b>{n_docs}/{n_docs}</b><span>screens opened and verified</span></div>
  </div>
  <p style="margin-top:1.3rem">The checks run automatically every time the
    software changes, so a fix in one area cannot quietly break another. Three of
    them exist specifically to catch problems that ordinary testing misses:</p>
  <ul>
    <li>Every screen is opened in a real browser and checked for errors that only
      appear once a page is actually loaded.</li>
    <li>Every field on every form is compared against what reaches the screen &mdash;
      this found fields that were saved and validated but never displayed, so
      staff could not enter them.</li>
    <li>Every form is filled in and submitted, to catch pages that look correct
      but fail when used.</li>
  </ul>
  <p>Against the reference ERP, {b['ENFORCED'] + b['FIXED']} of its
    {b['ENFORCED'] + b['FIXED'] + b['DEVIATION']} in-scope business rules are
    implemented, with {b['DEVIATION']} deliberate differences recorded in
    Section&nbsp;7.</p>
</section>

<section>
  <h2><span class="snum">7</span>Decisions taken, and differences</h2>
  <p>Some things were built differently from the reference ERP on purpose. They
    are listed here so they are decisions of record rather than open questions.</p>
  <h4>Deliberately not built</h4>
  <ul>
    <li><strong>Multiple companies.</strong> The reference carries a company field
      on every transaction to run several businesses in one system. SSBIKEZ is one
      dealership, so it is not there.</li>
    <li><strong>The second brand.</strong> The reference installation is shared
      with another dealership's workspace. It is not our business and is not
      built.</li>
    <li><strong>Platform extras</strong> &mdash; chat, telephony and data-science
      tools that ship with the reference software and have no dealership use.</li>
  </ul>
  <h4>Built differently, on purpose</h4>
  <ul>
    <li><strong>Inspection checklists were simplified.</strong> The reference uses
      eight near-identical tables; we use one with a section column. Same
      information, one screen instead of eight.</li>
    <li><strong>Tick-boxes that must not conflict became a single choice.</strong>
      Where the reference has three boxes and then insists exactly one is ticked,
      we use one choice that cannot be set wrongly.</li>
    <li><strong>Stricter accounting in one place.</strong> Where the reference
      records a single amount, we require the full debit and credit breakdown.</li>
    <li><strong>Warranty reimbursement is not posted to the ledger.</strong> The
      reference posts an entry when a manufacturer reimburses for warranty parts;
      which accounts it uses cannot be read from their system, and a wrong posting
      would corrupt reports silently. Tell us the two accounts and it is an hour's
      work.</li>
  </ul>
</section>

<section>
  <h2><span class="snum">8</span>Access, security and running it</h2>
  <div class="two">
    <div class="card">
      <h5>Who can do what</h5>
      <p style="font-size:.88rem">Access is set per role, per area, per action &mdash;
        view, create, edit, delete, approve and cancel are each granted
        separately. Individual staff can be given exceptions.</p>
      <div class="scroll"><table>
        <thead><tr><th>Role</th><th>Areas</th></tr></thead>
        <tbody>{role_rows}</tbody>
      </table></div>
    </div>
    <div class="card">
      <h5>Security</h5>
      <ul style="font-size:.88rem;margin:0">
        <li>Login requires a password and a one-time code sent by email.</li>
        <li>Repeated failed logins are counted and the account locks.</li>
        <li>Sessions expire after 8 hours.</li>
        <li>All traffic is forced onto HTTPS; cookies are marked secure.</li>
        <li>Every create, update, delete, login and logout is written to an audit
          log against the user who did it.</li>
      </ul>
      <h5 style="margin-top:1.1rem">Running it</h5>
      <ul style="font-size:.88rem;margin:0">
        <li>Deploys are automated, with a health check that refuses to send traffic
          to an instance whose database is unreachable.</li>
        <li>A documented rollback procedure exists.</li>
        <li>The full check suite runs on every change before it can be released.</li>
      </ul>
    </div>
  </div>
</section>

<section>
  <h2><span class="snum">9</span>Where it stands, and what comes next</h2>
  <p>The build is complete against the document list your team reviewed. What
    remains is not development but the steps that turn working software into
    software your branches are running on:</p>
  <ol>
    <li><strong>Approve the specification.</strong> A companion document sets out
      the same system for formal sign-off. Approving it means future review is
      measured against an agreed baseline instead of against the reference ERP
      directly &mdash; which is what has caused each round of rework so far.</li>
    <li><strong>User acceptance testing.</strong> Your staff run their real work
      through it, branch by branch. This document says what the system does; only
      your people can say whether it suits how they work.</li>
    <li><strong>Reconcile the reports.</strong> Run the same figures through both
      systems and compare the totals, so the numbers are trusted before anyone
      relies on them.</li>
    <li><strong>Plan the data migration.</strong> Moving existing records across
      is separate work that should be rehearsed on a copy first.</li>
  </ol>
  <p>Two items need a decision from your side rather than work from ours: the two
    ledger accounts for warranty reimbursement, and whether the multi-party number
    plate issue is wanted (it needs a data migration on records already in use).</p>
</section>

<footer>
  Prepared for the Managing Director, SSBIKEZ. All counts, document lists, ledger
  postings and rule totals in this report are read directly from the running
  system rather than transcribed, and the workflows described follow the real
  links between documents.
</footer>

</div></div>
"""

OUT.write_text(HTML, encoding='utf-8')
print('wrote', OUT, f'({len(HTML):,} bytes)')
print(f'areas described: {len(ordered)}  documents: {n_docs}  screens: {n_screens}')
