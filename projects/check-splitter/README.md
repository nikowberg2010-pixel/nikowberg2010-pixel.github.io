# Check Splitter

A Python and Flask app that splits a restaurant check fairly.

Features:
- Add or remove people.
- Itemized food with quantities.
- Tap names to choose who shared each item.
- Tax, tip percentage and discount split in proportion to what each person ordered.
- Optional round up tip: round the tip up to the next $1 or $5, with the extra amount shown.
- Choose who paid the whole check, or enter what each person already put
  down when payment was split across two cards or cash plus card. Settle up
  then uses the fewest payments it can, based on each net balance.
- Receipt sanity check: type in the printed receipt subtotal or total
  and the app flags any mismatch in exact cents, including a total taken
  before tip, zero priced items, and people sharing nothing.
- Optional card surcharge percent for places that charge extra for
  paying by card. It is charged on the total before the surcharge and
  split in proportion to what each person ordered, in exact cents.
- Tip fairness check: each person's proportional tip share compared
  with an even tip split, so it is clear who would subsidize whom if
  the tip were split evenly, plus who carries the largest share of
  the tip.
- Tip before or after tax check: the tip charged here is figured on
  the pre tax amount, and the app shows what the same percent on the
  post tax total would add, split per person in exact cents.
- Tip ladder: the standard 15, 18, 20 and 25 percent tips priced out
  per person and for the whole check, with the change from the tip
  currently chosen. The card surcharge is figured again on each
  rung, and every rung reconciles in exact cents.
- Whole dollar shares: each share rounded to whole dollars by largest
  remainder, so they add up to the check total rounded to the nearest
  dollar instead of drifting a dollar or two over or under. The small
  rounding difference against the real total is shown.
- Cash breakdown: each settle up payment broken into the fewest US
  bills and coins, in exact cents, with the combined pieces and total
  cash moved. It assumes exact change is on hand and never changes
  who owes what.
- Item sharing concentration: each subtotal split into solo items
  and shared items in exact cents, with the shared percent per
  person, the shared share of the whole food total, and who leans
  most on shared items. A high shared percent means that share
  depends most on the shared by taps being right.
- Effective tip rate: each person's tip as a percent of their own
  food subtotal, against the group rate, with who is above, below
  or at the group rate and the deviation in percentage points and
  exact cents. A discount makes the group rate on gross food lower
  than the percent chosen, and rounding the tip up makes it higher.
- Largest item burden: the biggest item on the check (quantity
  included), who carries it in exact cents, and how much of each
  sharer's own subtotal that one item is, naming who carries the
  most cents and who carries the heaviest share relative to
  their own order.
- All in item costs: what each item really cost the table after
  tax, tip, discount and card surcharge, spreading the grand
  total across items in proportion to menu totals in exact
  cents, with the overall markup percent, markup per food
  dollar, and each sharer's all in share of each item.
- Shared item split comparison: shared items are split evenly in
  the main shares, and the app also prices splitting each shared
  item in proportion to the sharers solo subtotals, as a rough
  proxy for order size, with tax, tip, discount and card surcharge
  reallocated on the new subtotals in exact cents to the same
  grand total. A sharer with no solo item pays nothing for shared
  items under that method, which is named plainly.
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

Version: 1.15.0

Changelog:
- 2026-12-23 (1.15.0): Added a shared item split comparison.
  Shared items are split evenly in the main shares, and this
  prices the alternative of splitting each shared item in
  proportion to the sharers solo subtotals, as a rough proxy for
  order size, then reallocating tax, discount, tip and card
  surcharge on the new subtotals. Every step uses largest
  remainder in exact cents, so the alternative subtotals add up
  to the food total and the alternative totals to the same grand
  total. On the default check the 19.50 of shared fries and sodas
  moves from 6.50 each to 6.78 for Niko, 7.39 for Alex and 5.33
  for Sam, and totals move to 29.14, 31.78 and 22.94 against the
  same 83.86 total, with Sam the biggest mover at 1.47 less. If
  none of an item sharers ordered anything solo, that item falls
  back to the even split, and a sharer with no solo item pays
  nothing for shared items under this method, which the readout
  names. Solo subtotal does not prove who ate more of a shared
  plate. It shows in the results and the CSV export, and it never
  changes what anyone owes. Tests: 33 passed.
- 2026-12-23 (1.14.0): Added all in item costs. The grand total
  is spread across the items in proportion to each item total,
  the same way tax, tip, discount and card surcharge are
  allocated to people, with leftover cents handed out by largest
  remainder so the all in item costs add back up to the grand
  total exactly. Each item shows menu total, all in total,
  markup amount and percent, and each sharer's all in share in
  exact cents, plus the overall markup percent and markup per
  food dollar. On the default check the markup is 25.2 percent
  (about 0.25 dollars extra per food dollar), so the 9.00 fries
  cost the table 11.27 all in and the 18.00 pasta 22.53, and
  the five all in costs add up to the 83.86 grand total. A
  discount bigger than tax, tip and surcharge combined makes
  the markup negative, which the readout shows honestly. It is
  an allocation, not a per item charge from the restaurant,
  rounding each item separately can put a person a cent from
  their exact share when item splits are added back up, and it
  shows in the results and the CSV export. It never changes
  what anyone owes. Tests: 31 passed.
- 2026-12-23 (1.13.0): Added a rounding cent audit (recorded
  here after the fact, it shipped in the previous run). Item
  splits and the proportional tax, tip, discount and card
  surcharge allocations are audited per person in fractions of
  a cent against the exact fractional share. On the default
  check Niko pays 0.22 cents extra from rounding, Alex saves
  0.52 cents and Sam pays 0.30 cents extra, and the nets add
  up to zero. It never changes what anyone owes.
- 2026-12-23 (1.12.0): Added a largest item burden readout. The
  largest item by total price, quantity included with the first
  one winning a tie, is split with the same exact cent divmod
  as the subtotal so burdens add back up to the item total.
  Each sharer's burden is rated as a percent of the item and
  of their own subtotal, with the item's percent of the whole
  food total, who carries the most cents, and who carries the
  heaviest share relative to their own order. On the default
  check the 18.00 Pasta is 26.9 percent of the 67.00 food
  total and 73.5 percent of Alex's 24.50 subtotal. It shows in
  the results and the CSV export, and it never changes what
  anyone owes.
- 2026-12-23 (1.11.0): Added an effective tip rate readout. Each
  person's tip is rated as a percent of their own food subtotal
  and compared with the group rate (total tip over total food),
  naming who is above, below or at the group rate, with the
  deviation in percentage points and in cents from the exact
  proportional amount. The deviation cents stay under a cent and
  add up to zero, which shows the proportional split keeps
  everyone on the group rate except for cent rounding. It also
  shows the group rate on the discounted base, so a discount
  lowering the rate on gross food, or a round up raising it, is
  visible instead of surprising. It shows in the results and the
  CSV export, and it never changes what anyone owes.
- 2026-12-23 (1.10.0): Added an item sharing concentration readout.
  Each person's subtotal is split into solo items (only them) and
  shared items (two or more people) with the same exact cent split
  as the subtotal itself, so the two parts always add back up. It
  shows the shared percent per person, the shared share of the
  whole food total, solo and shared item counts, and who leans
  most on shared items, in the results and the CSV export. It
  never changes what anyone owes.
- 2026-12-23 (1.9.0): Added a cash breakdown for settling in person.
  Each settle up payment is broken into the fewest US bills and coins
  with a greedy largest first pass in exact cents, with combined
  pieces across payments and total cash moved, in the results and the
  CSV export. It assumes exact change is available and never changes
  who owes what.
- 2026-12-23 (1.8.0): Added whole dollar shares. The grand total is
  rounded to the nearest dollar and whole dollars are handed out by
  largest remainder, so the shares add up to that rounded total
  exactly and nobody is off by a full dollar. Each person's
  difference from their exact share and the group rounding
  difference (at most 50 cents) are shown in the results and the CSV
  export. Exact cent shares and settle up payments never change.
- 2026-12-23 (1.7.0): Added a tip ladder. The standard 15, 18, 20 and
  25 percent tips are priced on the pre tax amount, per person and
  for the whole check, with each person's change from what they owe
  at the chosen tip. Ladder tips are the plain percent amounts before
  any round up, the card surcharge is figured again on each rung
  total, and every rung reconciles in exact cents. It shows in the
  results and the CSV export, and it never changes what anyone owes.
- 2026-12-23 (1.6.0): Added a tip before or after tax check. The tip
  charged is figured on the pre tax amount (items minus discount), and
  the same percent on the post tax total is shown beside it, with the
  tip on tax difference split per person in proportion to subtotal in
  exact cents. It shows in the results and the CSV export, and it never
  changes what anyone owes.
- 2026-12-23 (1.5.0): Added a tip fairness check. Each person's
  proportional tip share is compared with an even tip share in exact
  cents, with their share of the total tip, their effective tip percent
  of their own subtotal, and the largest tip payer named. It shows in
  the results and in the CSV export, and it never changes what anyone
  owes.
- 2026-12-23 (1.4.0): Added an optional card surcharge percent. The
  surcharge is charged on the check total before the surcharge itself
  and split in proportion to each person's subtotal, with rounding
  cents fixed on the largest shares so totals reconcile exactly. It
  shows per person, in the summary, and in the CSV export.
- 2026-12-23 (1.3.0): Added a receipt sanity check. Optional receipt
  subtotal and total are compared with the entered items in exact cents,
  a pre tip receipt total is named as such, and zero priced items and
  people sharing nothing are flagged. Shares never change to force a match.
- 2026-12-23 (1.2.0): Added split payment support. Enter what each person
  already paid and the app checks it adds up to the check total, shows each
  net balance, and settles up with a small number of payments instead of
  everyone paying one payer.
- 2026-12-23 (1.1.0): Added round up tip option (next $1 or $5). The summary
  shows the tip before rounding and the extra amount, and per person shares
  still add up exactly.
Dec 23 update: even split comparison showing what each person would pay split evenly and the difference itemizing makes.
Dec 23 update: receipt sanity check flags a printed receipt total that does not match the entered items, including a total taken before tip.
Dec 23 update: optional card surcharge percent, split proportionally in exact cents so the total still reconciles.
Dec 23 update: tip fairness check comparing each proportional tip share with an even tip split, naming the largest tip payer.
Dec 23 update: tip before or after tax check showing the tip on tax difference per person in exact cents.
Dec 23 update: tip ladder pricing the standard 15, 18, 20 and 25 percent tips per person in exact cents, with the card surcharge figured again on each rung.
Dec 23 update: whole dollar shares by largest remainder, adding up to the check total rounded to the nearest dollar, with the rounding difference shown.
Dec 23 update: cash breakdown giving the fewest US bills and coins for each settle up payment in exact cents.
Dec 23 update: item sharing concentration splitting each subtotal into solo and shared items in exact cents, naming who leans most on shared items.
Dec 23 update: effective tip rate per person against the group rate, with deviation in percentage points and exact cents, showing how a discount or a tip round up moves the rate actually paid.
Dec 23 update: largest item burden naming the biggest item on the check, who carries it in exact cents, and how much of each sharer's own subtotal that one item is.
Dec 23 update: rounding cent audit showing, per person in fractions of a cent, how item splits and the proportional tax, tip, discount and card surcharge allocations rounded against the exact fractional share, with nets adding up to zero.
Dec 23 update: all in item costs spreading the grand total across items in exact cents, so the 9 dollar fries show as 11.27 after tax and tip at a 25.2 percent markup on the default check. It is an allocation in proportion to menu totals, not a per item charge from the restaurant.
Dec 23 update: shared item split comparison pricing shared items in proportion to solo orders against the even split, in exact cents to the same grand total, with zero solo sharers named.
