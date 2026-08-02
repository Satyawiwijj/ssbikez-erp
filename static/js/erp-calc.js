/*
 * Live line-item calculation for ERP forms.
 *
 * The server already computes every one of these figures on save --
 * VehicleSaleItem.save() does `amount = quantity * rate`, and the parent's
 * recompute_totals() sums them. Until now nothing did that in the browser, so
 * a user filling in a form saw no amount and no total until after they saved.
 * Every "amount calculation is not working" item in the corrections report is
 * that gap.
 *
 * This file deliberately mirrors the server's arithmetic rather than inventing
 * its own. If the two ever disagree the server wins on save, and the user sees
 * a number jump -- so the rules here are kept in step with the model methods
 * they shadow:
 *
 *      row amount   = quantity * rate - discount        (discount optional)
 *      row tax      = amount * (cgst + sgst + igst) / 100
 *      row total    = amount + tax
 *      grand total  = sum of row amounts (+ tax when a tax column exists)
 *
 * Declarative, so a template opts in without any page-specific script:
 *
 *      <table data-calc-table
 *             data-calc-total="#id_total_amount"      // header field to fill
 *             data-calc-tax-total="#id_gst_amount"    // optional
 *             data-calc-grand="#id_grand_total">      // optional
 *
 * Any Django formset table works: the fields are found by their name suffix
 * (`items-0-quantity` -> `quantity`), so no per-form wiring is needed.
 */
(function () {
  'use strict';

  var MONEY = 2;

  function suffix(name) {
    // "items-0-quantity" -> "quantity";  "quantity" -> "quantity"
    var parts = (name || '').split('-');
    return parts[parts.length - 1];
  }

  function num(el) {
    if (!el) return 0;
    var v = parseFloat(('value' in el ? el.value : el.textContent) || '0');
    return isNaN(v) ? 0 : v;
  }

  function fmt(n) {
    return (Math.round(n * 100) / 100).toFixed(MONEY);
  }

  /* Map a row's inputs by field-name suffix, so the same code serves every
     formset regardless of prefix. */
  function fieldsOf(row) {
    var out = {};
    row.querySelectorAll('input, select, textarea').forEach(function (el) {
      var key = suffix(el.getAttribute('name') || el.id);
      if (key) out[key] = el;
    });
    row.querySelectorAll('[data-calc-field]').forEach(function (el) {
      out[el.getAttribute('data-calc-field')] = el;
    });
    return out;
  }

  function writeTo(el, value) {
    if (!el) return;
    if ('value' in el && el.tagName !== 'TD') {
      // Never clobber what the user is actively typing into.
      if (document.activeElement === el) return;
      el.value = fmt(value);
    } else {
      el.textContent = fmt(value);
    }
  }

  function computeRow(row, readAmountFrom, tableRate) {
    var f = fieldsOf(row);
    if (tableRate === undefined) tableRate = null;

    /* Some documents do not derive the line value at all -- a delivery note's
       actual_amount is entered per row, and VehicleDelivery.recompute_totals()
       simply sums it. For those the table declares
       data-calc-row-amount="actual_amount" and this reads the figure instead
       of inventing one from rate. Deriving there would put a number on screen
       that the server would never save. */
    if (readAmountFrom) {
      if (!f[readAmountFrom]) return null;
      return { amount: num(f[readAmountFrom]), tax: 0, qty: 1 };
    }

    var qty = f.quantity ? num(f.quantity) : (f.qty ? num(f.qty) : null);
    var rate = f.rate ? num(f.rate) : (f.price ? num(f.price) : null);

    // A row with neither quantity nor rate is not a line item -- leave it be.
    if (qty === null && rate === null) return null;
    if (qty === null) qty = 1;
    if (rate === null) rate = 0;

    var amount = qty * rate;
    if (f.discount) amount -= num(f.discount);
    if (f.discount_amount) amount -= num(f.discount_amount);
    if (amount < 0) amount = 0;

    /* Tax percentage. A table-level rate wins over the per-row inputs, because
       some servers ignore the row values: PurchaseInvoiceItem.save() computes
       GST from CompanySettings.cgst_rate + sgst_rate and never reads the row's
       own sgst/cgst columns, even though the form shows them as editable. The
       screen has to follow the server, not the visible input, or the figures
       change on save. */
    var pct = tableRate;
    if (pct === null) {
      pct = 0;
      ['cgst', 'sgst', 'igst', 'gst', 'gst_percent', 'tax'].forEach(function (k) {
        if (f[k]) pct += num(f[k]);
      });
    }
    var tax = amount * pct / 100;

    // Per-component tax amounts, where the row carries them.
    if (f.cgst && f.cgst_amount) writeTo(f.cgst_amount, amount * num(f.cgst) / 100);
    if (f.sgst && f.sgst_amount) writeTo(f.sgst_amount, amount * num(f.sgst) / 100);
    if (f.igst && f.igst_amount) writeTo(f.igst_amount, amount * num(f.igst) / 100);

    writeTo(f.amount, amount);
    if (f.tax_display) writeTo(f.tax_display, tax);
    if (f.total) writeTo(f.total, amount + tax);
    if (f.total_amount) writeTo(f.total_amount, amount + tax);

    return { amount: amount, tax: tax, qty: qty };
  }

  function isDeleted(row) {
    var del = row.querySelector('input[name$="-DELETE"]');
    return !!(del && del.checked);
  }

  function recalcTable(table) {
    var totalAmount = 0, totalTax = 0, totalQty = 0;
    var readAmountFrom = table.getAttribute('data-calc-row-amount');
    var rateAttr = table.getAttribute('data-calc-tax-rate');
    var tableRate = rateAttr === null ? null : (parseFloat(rateAttr) || 0);
    table.querySelectorAll('tbody tr').forEach(function (row) {
      if (isDeleted(row)) return;
      var r = computeRow(row, readAmountFrom, tableRate);
      if (!r) return;
      totalAmount += r.amount;
      totalTax += r.tax;
      totalQty += r.qty;
    });

    var sel = function (attr) {
      var s = table.getAttribute(attr);
      return s ? document.querySelector(s) : null;
    };
    writeTo(sel('data-calc-total'), totalAmount);
    writeTo(sel('data-calc-tax-total'), totalTax);
    writeTo(sel('data-calc-grand'), totalAmount + totalTax);
    writeTo(sel('data-calc-qty-total'), totalQty);

    /* Header-level cascade, for documents whose parent re-derives tax and a
       payable from the line total. Mirrors Invoice.recompute_totals():

           subtotal     = sum of line totals
           gst_amount   = subtotal * gst_rate / 100     (0 when subtotal is 0)
           final_amount = subtotal + gst - header discount

       The GST rate comes from the template as data-calc-gst-rate, rendered
       from the same CompanySettings row the server reads, so the two cannot
       drift. */
    var subtotalEl = sel('data-calc-subtotal');
    if (subtotalEl) {
      var subtotal = totalAmount;
      writeTo(subtotalEl, subtotal);

      var rate = parseFloat(table.getAttribute('data-calc-gst-rate') || '0') || 0;
      var gst = subtotal > 0 ? subtotal * rate / 100 : 0;
      writeTo(sel('data-calc-gst'), gst);

      var discEl = sel('data-calc-discount');
      var discount = discEl ? num(discEl) : 0;
      writeTo(sel('data-calc-final'), subtotal + gst - discount);
    }

    // In-table footer displays, if the template provides them.
    writeTo(table.querySelector('[data-calc-display="amount"]'), totalAmount);
    writeTo(table.querySelector('[data-calc-display="tax"]'), totalTax);
    writeTo(table.querySelector('[data-calc-display="grand"]'), totalAmount + totalTax);
    writeTo(table.querySelector('[data-calc-display="qty"]'), totalQty);

    table.dispatchEvent(new CustomEvent('erp:recalculated', {
      bubbles: true,
      detail: { amount: totalAmount, tax: totalTax, quantity: totalQty }
    }));
  }

  function recalcAll() {
    document.querySelectorAll('[data-calc-table]').forEach(recalcTable);
  }

  function init() {
    var tables = document.querySelectorAll('[data-calc-table]');
    if (!tables.length) return;

    tables.forEach(function (table) {
      ['input', 'change'].forEach(function (evt) {
        table.addEventListener(evt, function (e) {
          if (e.target.closest('tbody tr')) recalcTable(table);
        });
      });
    });

    // Header-level fields that shift the payable without touching a line.
    document.querySelectorAll('[data-calc-watch]').forEach(function (el) {
      ['input', 'change'].forEach(function (evt) {
        el.addEventListener(evt, recalcAll);
      });
    });

    recalcAll();   // paint the figures for rows already on the page
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  window.ERPCalc = { recalcAll: recalcAll, recalcTable: recalcTable };
})();
