"""The three business areas the research workflow did not return.

Written from this session's own verified work: the models were read directly
while closing the behaviour deviations, and every document link named here
appears in the 56 foreign-key chains derived by scripts/derive_flows.py.
"""

AREAS = [
    {
        'area': 'New vehicle sales',
        'purpose': (
            'Everything from a walk-in enquiry to a delivered, invoiced and paid-for '
            'motorcycle: the order, the specific vehicle allotted to it, accessories '
            'fitted, any trade-in taken in part exchange, finance arranged through a '
            'financier, the delivery itself and the money collected against it.'),
        'workflow': [
            {'step': 'Log the enquiry', 'screen': 'Sales Enquiries',
             'what_happens': 'A prospect is recorded against a customer or as a bare lead. '
                             'Every status change writes a history row in the same database '
                             'transaction as the change, so an enquiry cannot move state '
                             'without a record of where it moved from.'},
            {'step': 'Book the appointment', 'screen': 'Sales Appointments',
             'what_happens': 'Booking a test ride or showroom visit moves the enquiry off '
                             'Open automatically, and raises the feedback form the follow-up '
                             'call will be recorded against. It never drags a converted or '
                             'lost enquiry backwards onto the chase list.'},
            {'step': 'Raise the sales order', 'screen': 'Orders',
             'what_happens': 'The order carries the vehicle, the price, the booking amount '
                             'and any discount. The total is cross-checked against the '
                             'approved customer price list where one exists for that model, '
                             'so a price cannot be quietly typed below the approved rate.'},
            {'step': 'Allot a specific vehicle', 'screen': 'Vehicle Allotments',
             'what_happens': 'A physical unit from stock is committed to this order. The '
                             'register now shows which chassis is promised to which customer, '
                             'and there is a register view listing every allotment.'},
            {'step': 'Add accessories and fittings', 'screen': 'Vehicle Fittings',
             'what_happens': 'Fitted parts are priced and, on submit, leave the godown stock '
                             'ledger and post their revenue. A fitting quoted and then '
                             'withdrawn is marked withdrawn rather than deleted, stays visible, '
                             'and is excluded from the totals — so a customer asking why '
                             'something is not on their bill can be answered.'},
            {'step': 'Take the trade-in', 'screen': 'Exchange Vehicles / Exchange Vehicle Dealer',
             'what_happens': 'A part-exchange vehicle is valued and recorded. It can then be '
                             'transferred on to a dealer, and the RC handed over, each as its '
                             'own submitted document.'},
            {'step': 'Arrange finance', 'screen': 'Loans / Sales Finance Entries',
             'what_happens': 'A loan records the financier, sanctioned amount and HP status. '
                             'It cannot be submitted unless that financier has a ledger '
                             'account, so money is never committed to a party the books '
                             'cannot post against. A Sales Finance Entry then settles a batch '
                             'of loans at once, writing back what the financier actually '
                             'disbursed and recognising the receipt.'},
            {'step': 'Deliver the vehicle', 'screen': 'Deliveries',
             'what_happens': 'Delivery is refused while a balance is outstanding, unless a '
                             'manager records an explicit override. It is also refused if '
                             'fittings on the delivery were never confirmed. On submit it '
                             'opens the first-service follow-up for the service department — '
                             'previously a delivered customer was never called.'},
            {'step': 'Invoice and collect', 'screen': 'Invoices / Collect Payment',
             'what_happens': 'The invoice posts to the ledger on submit and reverses on '
                             'cancel. Receipts can be taken against the invoice or against '
                             'other documents, and the outstanding balance is always computed '
                             'from receipts actually banked — never typed by the operator.'},
            {'step': 'Credit a return', 'screen': 'Sales Invoice Returns',
             'what_happens': 'A credit note against a submitted invoice posts the exact '
                             'mirror of the sale. A line cannot be credited beyond what was '
                             'invoiced, counted across all returns, so two half-returns '
                             'cannot become a double refund.'},
        ],
        'controls': [
            {'rule': 'A vehicle cannot be delivered while money is outstanding, unless a manager records an override on the document.',
             'prevents': 'Stock leaving the showroom against an unpaid balance, with no record of who authorised it.'},
            {'rule': 'A finance record cannot be submitted unless the financier has a ledger account.',
             'prevents': 'Committing to a financier the books cannot post against, leaving a receivable with nowhere to sit.'},
            {'rule': 'A credit note cannot return more of a line than was invoiced, counting returns already made.',
             'prevents': 'Refunding the same item twice through two partial credit notes.'},
            {'rule': 'The order total is cross-checked against the approved customer price list where one exists.',
             'prevents': 'A vehicle sold below the approved rate without anyone noticing.'},
            {'rule': 'A withdrawn fitting is disabled, never deleted, and excluded from totals.',
             'prevents': 'Losing the record of what was quoted, and continuing to charge for cancelled work.'},
        ],
        'money': [
            'Submitting a sales invoice posts Accounts Receivable up / Sales Revenue up, once; cancelling posts the exact mirror.',
            'Completing a receipt posts Cash (cash) or Bank (card, UPI, NEFT, cheque) up / Accounts Receivable down, and recomputes the invoice balance.',
            'Submitting Vehicle Fittings removes the parts from the godown ledger and recognises their revenue.',
            'A Sales Finance Entry writes the actually-disbursed amount onto each loan and posts the receipt.',
        ],
        'gaps': [],
    },
    {
        'area': 'RTO, registration and number plates',
        'purpose': (
            'Getting a sold vehicle legally on the road: the registration file, Form 20, '
            'the number plate from reservation through to fitting, the RC book, and both '
            'sides of the money — what the customer pays for registration and what is '
            'paid out to the RTO agent.'),
        'workflow': [
            {'step': 'Open the registration', 'screen': 'Registrations',
             'what_happens': 'A registration file is opened against the sales order, holding '
                             'the registration area and the documents required.'},
            {'step': 'Raise Form 20 and the registration number', 'screen': 'Form 20 Creation / Registration No Creation',
             'what_happens': 'The statutory forms are produced, with a print view for the '
                             'physical submission.'},
            {'step': 'Order the number', 'screen': 'Number Order Entry Creation',
             'what_happens': 'A number is taken from the register-number pool and ordered '
                             'through an agent against this sales order.'},
            {'step': 'Receive it and pay the agent', 'screen': 'Number Receipt Entry Creation',
             'what_happens': 'The receipt records the agent invoice and rate; the total is '
                             'derived from the rate plus company GST rather than typed. '
                             'Payment can then be collected against the document, with the '
                             'balance computed from what was actually received.'},
            {'step': 'Issue the plate', 'screen': 'Number Plate Issue',
             'what_happens': 'The plate is issued to the customer, and the number is marked '
                             'used in the pool — so the next operator cannot hand out the '
                             'same number. Cancelling releases it again. The same sales order '
                             'cannot appear twice in one issue batch.'},
            {'step': 'Create and issue the RC book', 'screen': 'RC Book Creation / RC Book Issue',
             'what_happens': 'The RC book is recorded when it arrives and issued when handed '
                             'over, each as its own submitted document.'},
            {'step': 'Hand over the RC', 'screen': 'RC Hand Over',
             'what_happens': 'The handover records that the customer physically has the book, '
                             'and the sales order itself now answers whether they do. '
                             'Cancelling a handover recomputes that from whichever handovers '
                             'still stand, rather than blindly toggling it off.'},
            {'step': 'Record income and expenses', 'screen': 'RTO Income / RTO Expenses Creation',
             'what_happens': 'Registration charges collected from the customer are recorded '
                             'as income; amounts paid out to RTO agents are recorded as '
                             'expenses, with the payable derived from disbursements actually '
                             'made rather than typed.'},
        ],
        'controls': [
            {'rule': 'A number marked used cannot be issued again; cancelling the issue releases it.',
             'prevents': 'Two customers being given the same registration number.'},
            {'rule': 'The same sales order cannot be listed twice in one plate-issue batch.',
             'prevents': 'Charging one customer twice for a single plate.'},
            {'rule': 'A number absent from the pool is ignored rather than created.',
             'prevents': 'Typing errors silently inventing registration numbers the RTO never allotted.'},
            {'rule': 'Money in and money out are tracked on separate balances that are never netted.',
             'prevents': 'A single meaningless figure that hides both what the customer owes and what the agent is owed.'},
        ],
        'money': [
            'Number Plate Issue posts Cash up / Sales Revenue up on submit.',
            'Regpay Creation raises its own sales invoice (RP-INV) rather than a second one, so it cannot be double-counted in reports.',
            'RTO Expenses payable is derived from supplier disbursements actually submitted.',
        ],
        'gaps': [
            'Number Plate Issue handles one party per document where the reference ERP allows several. '
            'Ours works and is in use; changing it needs a data migration that should be planned, not done quietly.',
        ],
    },
    {
        'area': 'Used (pre-owned) vehicles',
        'purpose': (
            'The second-hand side of the business, kept deliberately separate from new '
            'vehicles: buying vehicles in, holding them as identifiable stock, and '
            'selling, financing, delivering and invoicing them.'),
        'workflow': [
            {'step': 'Order and receive', 'screen': 'Used Vehicle Purchase Orders / Purchase Receipts',
             'what_happens': 'Vehicles are ordered from a supplier and received into a yard. '
                             'Submitting the receipt makes them available stock immediately — '
                             'a dealer who receives now and invoices later no longer has '
                             'vehicles invisible to the system in between.'},
            {'step': 'Invoice the purchase', 'screen': 'Used Vehicle Purchase Invoices',
             'what_happens': 'The supplier bill is recorded. It also creates stock if the '
                             'receipt step was skipped, so vehicles become sellable at '
                             'whichever document comes first.'},
            {'step': 'Hold as identifiable stock', 'screen': 'Register Numbers',
             'what_happens': 'Each physical vehicle is one register-number record, in one of '
                             'three states: Available, Reserved or Sold. A vehicle already '
                             'sold or reserved cannot be silently overwritten by a fresh '
                             'purchase of the same number.'},
            {'step': 'Sell it', 'screen': 'Used Vehicle Sales',
             'what_happens': 'The sale records the customer, the vehicle and the price. The '
                             'balance is derived from the sale amount less the advance and '
                             'less payments actually received.'},
            {'step': 'Finance, deliver and invoice', 'screen': 'Used Vehicle Delivery / Invoice',
             'what_happens': 'Delivery and invoicing are each refused while a balance remains, '
                             'unless a manager records an override. The balance they check is '
                             'the derived one, so entering zero by hand no longer opens the gate.'},
        ],
        'controls': [
            {'rule': 'A registration number already recorded as Sold or Reserved cannot be re-purchased over the top.',
             'prevents': 'Overwriting the record of a vehicle that has already been sold — silent data loss.'},
            {'rule': 'Delivery and invoicing are refused while the derived balance is above zero.',
             'prevents': 'A used vehicle leaving the yard against an unpaid balance on a self-declared figure.'},
            {'rule': 'A purchase-receipt line whose vehicle code matches no model is skipped, not guessed.',
             'prevents': 'A wrong vehicle model written onto a stock record, which is worse than a missing one.'},
            {'rule': 'A finance loan cannot be submitted without its ledger account, and a disbursement cannot exceed the outstanding balance on the sale.',
             'prevents': 'Paying out more than is actually owed on the vehicle.'},
        ],
        'money': [
            'The Used Vehicle Sales Finance Entry posts Bank up / Accounts Receivable down on submit.',
            'Sale, delivery and invoice balances are all derived from completed receipts, never typed.',
        ],
        'gaps': [],
    },
    {
        'area': 'Management oversight and reporting',
        'purpose': (
            'The layer that tells management what is happening rather than recording '
            'it: dashboards for each department, monthly targets against actuals, the '
            'renewal and follow-up lists that generate repeat business, and seventeen '
            'reports.'),
        'workflow': [
            {'step': 'Watch the day', 'screen': 'Dashboards (one per department)',
             'what_happens': 'Sales, Finance, Service, Spares, RTO, VAS and Used Vehicles '
                             'each have their own dashboard, plus a main home view.'},
            {'step': 'Set and track targets', 'screen': 'Sales Targets',
             'what_happens': 'A monthly target is set per sales executive across four '
                             'measures — enquiries, test rides, conversions and revenue — '
                             'and the detail page shows the actual figures for that month '
                             'beside them.'},
            {'step': 'Chase insurance renewals', 'screen': 'Insurance Expiry',
             'what_happens': 'Customer vehicles are grouped into already expired, expiring '
                             'within 30 days and expiring within 60 days, so renewals are '
                             'worked before they lapse rather than after.'},
            {'step': 'Work the call lists', 'screen': 'Service Reminders / Customer Calls / Follow-ups',
             'what_happens': 'A nightly job turns due revisits, insurance expiries, warranty '
                             'expiries and AMC renewals into reminders for the CRE team, '
                             'presented as an overdue / today / next-seven-days board.'},
            {'step': 'Read the numbers', 'screen': 'Reports',
             'what_happens': 'Seventeen reports across sales, service, spares, RTO, stock '
                             'and tax. Every one is listed by name in Appendix B.'},
            {'step': 'Find anything', 'screen': 'Global search',
             'what_happens': 'A single search box reaches customers, vehicles, orders, '
                             'invoices and job cards from any screen.'},
            {'step': 'See who did what', 'screen': 'Audit log',
             'what_happens': 'Every create, update, delete, login, failed login and logout '
                             'is recorded against the user who did it.'},
        ],
        'controls': [
            {'rule': 'A sales target must name a real month (1–12) and a year between 2000 and 2100.',
             'prevents': 'A saved target whose own page then fails to open — month 13 '
                         'previously produced a record that could never be corrected from '
                         'the screen.'},
        ],
        'money': [],
        'gaps': [],
    },
]
