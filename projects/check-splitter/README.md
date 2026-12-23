# Check Splitter

A Python and Flask app that splits a restaurant check fairly.

Features:
- Add or remove people.
- Itemized food with quantities.
- Tap names to choose who shared each item.
- Tax, tip percentage and discount split in proportion to what each person ordered.
- Optional round up tip: round the tip up to the next $1 or $5, with the extra amount shown.
- Choose who paid the whole check.
- Exact cent rounding, so the split always adds up to the real total.
- Settle up list, copyable group chat summary and CSV export.

Run on Windows by double clicking `run_windows.bat`, then open
http://127.0.0.1:5003 if the browser does not open.

Make it yours:
1. Use it with friends after a real meal and fix anything that feels slow.
2. Add Venmo usernames next to each payment.
3. Add receipt photo upload later.

Resume bullet after you use and change it: Built a Python check splitting app
with itemized shared items, proportional tax and tip allocation, exact cent
rounding and settle up payments.

Version: 1.1.0

Changelog:
- 2026-12-23 (1.1.0): Added round up tip option (next $1 or $5). The summary
  shows the tip before rounding and the extra amount, and per person shares
  still add up exactly.
