"""Check Splitter: split a restaurant bill fairly.

Run python app.py, then open http://127.0.0.1:5003
Supports itemized items, shared items, tax, tip, discount, who paid,
and the fewest payments needed to settle up. Money is calculated in cents
so totals always add up exactly.
"""
import csv, io, json, time, uuid
from pathlib import Path
from flask import Flask, jsonify, request, send_file
app=Flask(__name__)
DATA=Path(__file__).resolve().parent/'data'; DATA.mkdir(exist_ok=True)

def cents(value): return int(round(float(value)*100))
def money(c): return round(c/100,2)

def split_bill(data):
    if not all(isinstance(p,str) for p in data['people']): raise ValueError('Names must be text.')
    people=[p.strip() for p in data['people'] if p.strip()]
    if len(people)<2: raise ValueError('Add at least two people.')
    if len(set(people))!=len(people): raise ValueError('Each person needs a different name.')
    subtotal={p:0 for p in people}; item_rows=[]
    solo_subtotal={p:0 for p in people}; shared_subtotal={p:0 for p in people}
    for item in data.get('items',[]):
        price=cents(item['price']); qty=int(item.get('quantity',1)); total=price*qty
        if price<0: raise ValueError('Item prices cannot be negative.')
        if qty<1: raise ValueError('Item quantity must be at least 1.')
        raw_shared=item.get('shared_by',people)
        if any(p not in people for p in raw_shared): raise ValueError('An item is shared by someone who is not in the people list.')
        shared=list(dict.fromkeys(raw_shared)) or people
        share,extra=divmod(total,len(shared))
        for i,person in enumerate(shared):
            amount=share+(1 if i<extra else 0)
            subtotal[person]+=amount
            # Track solo versus shared cents with the same exact split,
            # so the two parts always add back up to the subtotal.
            if len(shared)==1: solo_subtotal[person]+=amount
            else: shared_subtotal[person]+=amount
        item_rows.append({'name':item.get('name','Item'),'quantity':qty,'price':money(price),
                          'total':money(total),'shared_by':shared})
    items_total=sum(subtotal.values())
    if items_total<=0: raise ValueError('Add at least one item with a price.')
    tax=cents(data.get('tax',0)); discount=min(cents(data.get('discount',0)),items_total)
    tip_percent=float(data.get('tip_percent',18))
    if tax<0 or discount<0: raise ValueError('Tax and discount cannot be negative.')
    if not 0<=tip_percent<=200: raise ValueError('Tip percent must be between 0 and 200.')
    surcharge_percent=float(data.get('card_surcharge_percent',0))
    if not 0<=surcharge_percent<=20: raise ValueError('Card surcharge percent must be between 0 and 20.')
    tip_base=items_total-discount
    tip_before_rounding=int(round(tip_base*tip_percent/100))
    # Round up tip option: 0 = off, 1 or 5 = round tip up to that dollar step.
    # The older boolean round_up_tip still works and means the $1 step.
    round_step=data.get('tip_round_up_dollars',1 if data.get('round_up_tip') else 0)
    if round_step not in (0,1,5): raise ValueError('Tip round up must be 0, 1 or 5 dollars.')
    step_cents=int(round_step)*100
    tip=tip_before_rounding
    if step_cents and tip%step_cents: tip+=step_cents-(tip%step_cents)
    # Allocate tax, discount and tip in proportion to each person's subtotal,
    # fixing rounding cents on the largest shares so the total is exact.
    def allocate(amount):
        raw={p:amount*subtotal[p]/items_total for p in people}
        out={p:int(raw[p]) for p in people}; left=amount-sum(out.values())
        for p in sorted(people,key=lambda p:raw[p]-out[p],reverse=True)[:left]: out[p]+=1
        return out
    tax_share,discount_share,tip_share=allocate(tax),allocate(discount),allocate(tip)
    # Card surcharge: some places add a percent for paying by card. It is
    # charged on the check total before the surcharge itself (items minus
    # discount, plus tax and tip), then split in proportion to each
    # person's subtotal like tax and tip. allocate() fixes rounding cents
    # on the largest shares, so surcharge shares add up to the surcharge
    # exactly and the grand total reconciles to the cent.
    pre_surcharge_total=items_total-discount+tax+tip
    surcharge=int(round(pre_surcharge_total*surcharge_percent/100))
    surcharge_share=allocate(surcharge)
    owed={p:subtotal[p]+tax_share[p]-discount_share[p]+tip_share[p]+surcharge_share[p] for p in people}
    payer=data.get('payer') if data.get('payer') in people else people[0]
    total=sum(owed.values())
    # Who actually put money down. Default is the single payer covering the
    # whole check. payments_made covers two cards, cash plus card, and so
    # on: a dict of person to amount already paid, which must add up to the
    # grand total exactly so nobody is quietly short or over.
    paid={p:0 for p in people}
    raw_paid=data.get('payments_made')
    if raw_paid:
        if not isinstance(raw_paid,dict): raise ValueError('Payments already made must list a person and an amount.')
        for name,amount in raw_paid.items():
            if name not in people: raise ValueError('A payment is listed for someone who is not in the people list.')
            if cents(amount)<0: raise ValueError('Payments already made cannot be negative.')
            paid[name]=cents(amount)
        if sum(paid.values())!=total:
            raise ValueError(f"Payments already made add up to ${money(sum(paid.values())):.2f}, "
                             f"but the check total is ${money(total):.2f}. They need to match.")
    else:
        paid[payer]=total
    # Net balance per person: positive means the group owes them back,
    # negative means they still owe. Settle with a greedy match of the
    # biggest debtor to the biggest creditor, which keeps the number of
    # payments small instead of everyone paying everyone.
    balances={p:paid[p]-owed[p] for p in people}
    debtors=sorted(([p,-b] for p,b in balances.items() if b<0),key=lambda x:-x[1])
    creditors=sorted(([p,b] for p,b in balances.items() if b>0),key=lambda x:-x[1])
    payments=[]; i=j=0
    while i<len(debtors) and j<len(creditors):
        amount=min(debtors[i][1],creditors[j][1])
        payments.append({'from':debtors[i][0],'to':creditors[j][0],'amount':money(amount)})
        debtors[i][1]-=amount; creditors[j][1]-=amount
        if debtors[i][1]==0: i+=1
        if creditors[j][1]==0: j+=1
    # Receipt sanity check. If the printed receipt subtotal or grand total
    # was typed in, compare it with what the entered items add up to, in
    # exact cents. A mismatch usually means a missed item, a quantity
    # typo, or a receipt total that was taken before tip. The check only
    # flags the difference, it never changes anyone's share to force a
    # match, because silently absorbing a gap would hide the real error.
    def receipt_check(field,computed_cents,label):
        if data.get(field) is None: return None
        entered=cents(data[field])
        if entered<0: raise ValueError(f'{label} cannot be negative.')
        diff=entered-computed_cents
        check={'entered':money(entered),'computed':money(computed_cents),
               'difference':money(diff),'matches':abs(diff)<=1}
        if check['matches']:
            check['note']=f'{label} matches the entered items.'
        elif field=='receipt_total' and abs(entered-(total-tip))<=1:
            check['note']=('That receipt total looks like the amount before tip. '
                           f'Adding the ${money(tip):.2f} tip gives the grand total.')
        elif diff>0:
            check['note']=(f'Receipt is ${money(diff):.2f} higher than the entered items. '
                           'Check for a missed item, a wrong quantity, or a fee not entered.')
        else:
            check['note']=(f'Receipt is ${money(-diff):.2f} lower than the entered items. '
                           'Check for a duplicated item, a wrong price, or a discount not entered.')
        return check
    warnings=[]
    for row in item_rows:
        if row['total']==0: warnings.append(f"Item '{row['name']}' has a zero price. Check it was not a typo.")
    for person in people:
        if subtotal[person]==0:
            warnings.append(f'{person} is not sharing any item, so their share is zero. '
                            'Check the shared by taps if that was not intended.')
    sanity={'receipt_subtotal':receipt_check('receipt_subtotal',items_total,'Receipt subtotal'),
            'receipt_total':receipt_check('receipt_total',total,'Receipt total'),
            'warnings':warnings}
    sanity['ok']=all(c is None or c['matches'] for c in
                     (sanity['receipt_subtotal'],sanity['receipt_total'])) and not warnings
    # Tip fairness check. Tip here is split in proportion to what each
    # person ordered, but at the table people often just split the tip
    # evenly, which quietly makes the person who ordered least cover part
    # of everyone else's tip when orders are uneven. This compares each
    # person's proportional tip share with an even tip share in exact
    # cents, and names who carries the largest share of the tip. It is a
    # readout only, it never changes what anyone owes.
    even_tip={p:tip//len(people)+(1 if i<tip%len(people) else 0)
              for i,p in enumerate(people)}
    largest_tip_payer=max(people,key=lambda p:tip_share[p])
    tip_fairness={
      'per_person':[{'name':p,'tip':money(tip_share[p]),
                     'even_tip_share':money(even_tip[p]),
                     'tip_minus_even_tip':money(tip_share[p]-even_tip[p]),
                     'share_of_tip_percent':(round(100*tip_share[p]/tip,1)
                                             if tip>0 else 0.0),
                     'effective_tip_percent_of_subtotal':(
                         round(100*tip_share[p]/subtotal[p],1)
                         if subtotal[p]>0 else None)}
                    for p in people],
      'largest_tip_payer':largest_tip_payer,
      'largest_tip_share_percent':(round(100*tip_share[largest_tip_payer]/tip,1)
                                   if tip>0 else 0.0),
      'note':('Tip is split in proportion to what each person ordered. '
              'Splitting the tip evenly instead would move the amounts '
              'shown as tip minus even tip from the bigger orders to the '
              'smaller ones.')}
    # Tip on pre tax versus post tax amount. The tip charged here uses
    # the pre tax base (items minus discount), which is the common
    # convention, but card terminals often suggest tip percents on the
    # post tax total, which quietly adds tip on the tax itself. This
    # compares both bases at the chosen percent, before any round up,
    # and splits the difference in proportion to subtotal in exact
    # cents. Readout only, it never changes what anyone owes.
    post_tax_tip=int(round((tip_base+tax)*tip_percent/100))
    tip_on_tax=post_tax_tip-tip_before_rounding
    tip_on_tax_share=allocate(tip_on_tax)
    tip_tax_basis={
      'pre_tax_base':money(tip_base),'post_tax_base':money(tip_base+tax),
      'pre_tax_tip':money(tip_before_rounding),'post_tax_tip':money(post_tax_tip),
      'tip_on_tax':money(tip_on_tax),
      'per_person':[{'name':p,'extra_if_post_tax':money(tip_on_tax_share[p])}
                    for p in people],
      'note':('The tip charged here is figured on the pre tax amount. '
              'Tipping the same percent on the post tax total would add '
              'the tip on tax amount shown, split in proportion to what '
              'each person ordered. Neither way is required, it is a '
              'choice, but the difference should be a choice and not a '
              'surprise from the card terminal.')}
    # Tip ladder. Choosing a tip percent at the table is easier with
    # the actual totals in front of everyone, so this prices the
    # standard 15, 18, 20 and 25 percent tips on the same pre tax
    # base, per person and for the whole check, with the change from
    # what each person owes at the chosen tip. Ladder tips are the
    # plain percent amounts before any round up. The card surcharge
    # is figured again on each scenario total, because a bigger tip
    # means a bigger card charge, and allocate() keeps every
    # scenario exact to the cent. Readout only, the charged tip and
    # shares never change.
    tip_ladder=[]
    for pct in (15,18,20,25):
        scenario_tip=int(round(tip_base*pct/100))
        scenario_tip_share=allocate(scenario_tip)
        scenario_surcharge=int(round(
            (items_total-discount+tax+scenario_tip)*surcharge_percent/100))
        scenario_surcharge_share=allocate(scenario_surcharge)
        scenario_owed={p:subtotal[p]+tax_share[p]-discount_share[p]
                       +scenario_tip_share[p]+scenario_surcharge_share[p]
                       for p in people}
        tip_ladder.append({
          'tip_percent':pct,'is_chosen':pct==tip_percent,
          'tip':money(scenario_tip),'card_surcharge':money(scenario_surcharge),
          'grand_total':money(sum(scenario_owed.values())),
          'per_person':[{'name':p,'tip':money(scenario_tip_share[p]),
                         'total':money(scenario_owed[p]),
                         'delta_vs_current':money(scenario_owed[p]-owed[p])}
                        for p in people]})
    tip_ladder_note=('Each rung is the plain percent tip on the pre tax '
      'amount, before any round up, with the card surcharge figured '
      'again on that total. The change shown is against what each '
      'person owes at the tip currently chosen.')
    # Whole dollar shares. Paying back in whole dollars is easier than
    # exact cents, but rounding each share on its own can leave the
    # group a dollar or two over or under the check. This rounds the
    # grand total to the nearest dollar first, then hands out whole
    # dollars by largest remainder: everyone gets the floor of their
    # share, and the leftover dollars go to the shares closest to the
    # next dollar. The whole dollar shares therefore add up to the
    # rounded total exactly, nobody is off by a full dollar, and the
    # small difference against the real total (at most 50 cents) is
    # shown instead of hidden. Readout only, the exact cent shares
    # and settle up payments never change.
    rounded_total_cents=int(round(total/100))*100
    whole_dollars={p:owed[p]//100 for p in people}
    leftover_dollars=rounded_total_cents//100-sum(whole_dollars.values())
    for p in sorted(people,key=lambda p:owed[p]%100,reverse=True)[:leftover_dollars]:
        whole_dollars[p]+=1
    whole_dollar_shares={
      'rounded_total':money(rounded_total_cents),
      'rounding_difference':money(rounded_total_cents-total),
      'per_person':[{'name':p,'exact_total':money(owed[p]),
                     'whole_dollar_total':whole_dollars[p],
                     'difference':money(whole_dollars[p]*100-owed[p])}
                    for p in people],
      'reconciles':sum(whole_dollars.values())*100==rounded_total_cents,
      'note':('Whole dollar shares add up to the check total rounded '
              'to the nearest dollar, with leftover dollars going to '
              'the shares closest to the next dollar. The rounding '
              'difference is what the group as a whole would overpay '
              'or underpay against the real total, at most 50 cents. '
              'Exact cent shares above are still the real amounts.')}
    # Cash breakdown for settling in person. Each settle up payment is
    # broken into US bills and coins with a greedy largest first pass,
    # which gives the fewest pieces for these denominations, so the
    # payer knows exactly what to hand over instead of guessing at
    # change. Amounts are handled in exact cents and every breakdown
    # adds back up to its payment. Readout only, it assumes exact
    # change is available and never changes who owes what.
    denominations=[(10000,'$100 bill'),(5000,'$50 bill'),(2000,'$20 bill'),
                   (1000,'$10 bill'),(500,'$5 bill'),(100,'$1 bill'),
                   (25,'quarter'),(10,'dime'),(5,'nickel'),(1,'penny')]
    cash_payments=[]; combined={label:0 for _value,label in denominations}
    for payment in payments:
        remaining=cents(payment['amount']); pieces=[]
        for value,label in denominations:
            count,remaining=divmod(remaining,value)
            if count:
                pieces.append({'denomination':label,'count':count,
                               'subtotal':money(count*value)})
                combined[label]+=count
        cash_payments.append({'from':payment['from'],'to':payment['to'],
          'amount':payment['amount'],'pieces':pieces,
          'total_pieces':sum(p['count'] for p in pieces),
          'reconciles':sum(cents(p['subtotal']) for p in pieces)==cents(payment['amount'])})
    cash_breakdown={
      'payments':cash_payments,
      'combined_pieces':[{'denomination':label,'count':combined[label]}
                         for _value,label in denominations if combined[label]],
      'total_cash_moved':money(sum(cents(p['amount']) for p in payments)),
      'total_pieces':sum(p['total_pieces'] for p in cash_payments),
      'note':('Fewest US bills and coins for each settle up payment, '
              'figured in exact cents. It assumes exact change is on '
              'hand, and it never changes who owes what.')}
    # Item sharing concentration. Some checks are mostly solo orders
    # with one shared appetizer, and some are family style where
    # almost everything is shared, and that changes how much the
    # shared by taps matter. This splits each person's subtotal into
    # solo items (only them) and shared items (two or more people),
    # using the same exact cent split as the subtotal itself, so the
    # two parts always add back up to what they ordered. It also
    # names whose order leans most on shared items. Readout only,
    # it never changes what anyone owes.
    shared_items_total=sum(cents(row['total']) for row in item_rows
                           if len(row['shared_by'])>1)
    solo_items_total=items_total-shared_items_total
    def shared_percent(person):
        if subtotal[person]<=0: return None
        return round(100*shared_subtotal[person]/subtotal[person],1)
    sharing_per_person=[{'name':p,'solo':money(solo_subtotal[p]),
                         'shared':money(shared_subtotal[p]),
                         'subtotal':money(subtotal[p]),
                         'shared_percent_of_subtotal':shared_percent(p),
                         'reconciles':solo_subtotal[p]+shared_subtotal[p]==subtotal[p]}
                        for p in people]
    rated=[p for p in people if shared_percent(p) is not None]
    most_shared=max(rated,key=lambda p:shared_percent(p)) if rated else None
    sharing_concentration={
      'per_person':sharing_per_person,
      'solo_items_total':money(solo_items_total),
      'shared_items_total':money(shared_items_total),
      'shared_percent_of_items_total':round(100*shared_items_total/items_total,1),
      'solo_item_count':sum(1 for row in item_rows if len(row['shared_by'])==1),
      'shared_item_count':sum(1 for row in item_rows if len(row['shared_by'])>1),
      'most_shared_dependent':most_shared,
      'most_shared_percent':shared_percent(most_shared) if most_shared else None,
      'note':('Solo means an item only that person shared, shared means '
              'two or more people split it. The two parts add up to '
              'each subtotal in exact cents. A high shared percent '
              'means that share depends most on the shared by taps '
              'being right.')}
    # Effective tip rate per person. The percent typed in is not
    # always the percent actually paid on the food: a discount
    # shrinks the tip base, so the tip is a smaller percent of the
    # gross food subtotal, and rounding the tip up pushes it the
    # other way. This rates each person's tip against their own
    # food subtotal and against the group rate (total tip over
    # total food), in percentage points and in exact cents. The
    # tip is split in proportion to subtotal, so everyone should
    # land on the group rate except for cent rounding, and the
    # deviation cents show that: they are each tip share minus the
    # exact proportional amount, they stay under a cent, and they
    # add up to zero. A person sharing nothing has no food
    # subtotal to rate against. Readout only, it never changes
    # what anyone owes.
    group_rate=100*tip/items_total
    rate_per_person=[]
    for p in people:
        exact_tip_cents=tip*subtotal[p]/items_total
        deviation_cents=tip_share[p]-exact_tip_cents
        if subtotal[p]>0:
            rate=100*tip_share[p]/subtotal[p]
            position=('above' if deviation_cents>1e-9 else
                      'below' if deviation_cents<-1e-9 else 'at')
        else:
            rate=None; position=None
        rate_per_person.append({
            'name':p,'food_subtotal':money(subtotal[p]),
            'tip':money(tip_share[p]),
            'effective_percent':round(rate,2) if rate is not None else None,
            'deviation_percentage_points':(
                round(rate-group_rate,3) if rate is not None else None),
            'deviation_cents':round(deviation_cents,2),
            'position_vs_group_rate':position})
    rated_rates=[r for r in rate_per_person
                 if r['effective_percent'] is not None]
    highest_rate=max(rated_rates,key=lambda r:r['effective_percent'])
    lowest_rate=min(rated_rates,key=lambda r:r['effective_percent'])
    effective_tip_rate={
      'chosen_tip_percent':tip_percent,
      'group_tip':money(tip),'group_food_subtotal':money(items_total),
      'group_effective_percent_of_food':round(group_rate,2),
      'group_effective_percent_of_discounted_base':(
          round(100*tip/tip_base,2) if tip_base>0 else None),
      'per_person':rate_per_person,
      'above_group_rate':[r['name'] for r in rate_per_person
                          if r['position_vs_group_rate']=='above'],
      'below_group_rate':[r['name'] for r in rate_per_person
                          if r['position_vs_group_rate']=='below'],
      'at_group_rate':[r['name'] for r in rate_per_person
                       if r['position_vs_group_rate']=='at'],
      'highest_rate_person':highest_rate['name'],
      'lowest_rate_person':lowest_rate['name'],
      'rate_spread_percentage_points':round(
          highest_rate['effective_percent']
          -lowest_rate['effective_percent'],3),
      'total_deviation_cents':round(
          sum(r['deviation_cents'] for r in rate_per_person),2),
      'reconciles':(sum(tip_share.values())==tip and abs(sum(
          tip_share[p]-tip*subtotal[p]/items_total
          for p in people))<1e-9),
      'note':('Effective rate is tip paid as a percent of each '
              'person\'s own food subtotal, before tax. Because the '
              'tip is split in proportion to what each person '
              'ordered, everyone lands on the group rate except '
              'for cent rounding, which is why the deviation cents '
              'stay under a cent and add up to zero. A discount '
              'makes the group rate on the gross food subtotal '
              'lower than the percent chosen, since the tip is '
              'figured after the discount, and rounding the tip '
              'up makes it higher.')}
    # Largest item burden. One big item can quietly dominate a
    # check, and who it lands on matters more than the item price
    # alone: a shared platter is a small slice of each sharer's
    # subtotal, while a solo steak can be most of one person's
    # food total. This finds the largest item by total price
    # (quantity included, first one wins a tie), splits it with
    # the same exact cent divmod as the subtotal itself so the
    # burdens add back up to the item total, and rates each
    # sharer's burden against their own subtotal. It names who
    # carries the most cents and who carries the heaviest share
    # relative to their own order. Readout only, it never changes
    # what anyone owes.
    largest_row=max(item_rows,key=lambda row:cents(row['total']))
    largest_total=cents(largest_row['total'])
    largest_shared=largest_row['shared_by']
    burden_share,burden_extra=divmod(largest_total,len(largest_shared))
    burden_cents={person:burden_share+(1 if i<burden_extra else 0)
                  for i,person in enumerate(largest_shared)}
    burden_per_person=[]
    for person in people:
        burden=burden_cents.get(person,0)
        burden_per_person.append({
            'name':person,'burden':money(burden),
            'shares_item':person in burden_cents,
            'percent_of_item':(round(100*burden/largest_total,1)
                               if largest_total>0 else 0.0),
            'percent_of_own_subtotal':(
                round(100*burden/subtotal[person],1)
                if subtotal[person]>0 else None)})
    burden_rated=[r for r in burden_per_person
                  if r['shares_item']
                  and r['percent_of_own_subtotal'] is not None]
    heaviest_cents=max(burden_per_person,key=lambda r:cents(r['burden']))
    heaviest_relative=(max(burden_rated,
                           key=lambda r:r['percent_of_own_subtotal'])
                       if burden_rated else None)
    largest_item_burden={
      'item_name':largest_row['name'],'quantity':largest_row['quantity'],
      'item_total':money(largest_total),
      'shared_by':list(largest_shared),
      'sharer_count':len(largest_shared),
      'is_solo':len(largest_shared)==1,
      'percent_of_items_total':round(100*largest_total/items_total,1),
      'per_person':burden_per_person,
      'heaviest_burden_person':heaviest_cents['name'],
      'heaviest_burden':heaviest_cents['burden'],
      'heaviest_relative_person':(heaviest_relative['name']
                                  if heaviest_relative else None),
      'heaviest_relative_percent':(
          heaviest_relative['percent_of_own_subtotal']
          if heaviest_relative else None),
      'reconciles':sum(burden_cents.values())==largest_total,
      'note':('The largest item by total price, quantity included, '
              'split in exact cents the same way as the subtotal. '
              'Percent of own subtotal shows how much of each '
              'sharer\'s food total this one item is, which is '
              'where a solo big item lands hardest. It never '
              'changes what anyone owes.')}
    # Rounding cent audit. Exact shares are usually fractions of a
    # cent: a 10.01 item split three ways is 333.67 cents each, but
    # somebody has to pay 334. This audits every place a fraction of
    # a cent was rounded to a whole cent, item splits plus the
    # proportional tax, tip, discount and card surcharge allocations,
    # and reports the net for each person in cents. Positive means
    # rounding made them pay a little extra against the exact
    # fractional share, negative means rounding saved them a little.
    # A bigger discount allocation counts as saving, so its sign is
    # flipped. The nets add up to zero, because every extra cent one
    # person pays is a cent another person does not, and each net
    # stays within a few cents. Readout only, it never changes what
    # anyone owes, it just proves the rounding was even handed.
    item_rounding={p:0.0 for p in people}
    for row in item_rows:
        row_total=cents(row['total']); row_shared=row['shared_by']
        row_share,row_extra=divmod(row_total,len(row_shared))
        for i,person in enumerate(row_shared):
            allocated=row_share+(1 if i<row_extra else 0)
            item_rounding[person]+=allocated-row_total/len(row_shared)
    def allocation_rounding(amount,shares,sign=1):
        return {p:sign*(shares[p]-amount*subtotal[p]/items_total)
                for p in people}
    tax_rounding=allocation_rounding(tax,tax_share)
    tip_rounding=allocation_rounding(tip,tip_share)
    discount_rounding=allocation_rounding(discount,discount_share,sign=-1)
    surcharge_rounding=allocation_rounding(surcharge,surcharge_share)
    audit_per_person=[]
    for p in people:
        net=(item_rounding[p]+tax_rounding[p]+tip_rounding[p]
             +discount_rounding[p]+surcharge_rounding[p])
        audit_per_person.append({
            'name':p,
            'item_rounding_cents':round(item_rounding[p],2) or 0.0,
            'tax_rounding_cents':round(tax_rounding[p],2) or 0.0,
            'tip_rounding_cents':round(tip_rounding[p],2) or 0.0,
            'discount_rounding_cents':round(discount_rounding[p],2) or 0.0,
            'surcharge_rounding_cents':round(surcharge_rounding[p],2) or 0.0,
            'net_rounding_cents':round(net,2) or 0.0,'_net_raw':net,
            'exact_total':round((owed[p]-net)/100,4),
            'charged_total':money(owed[p]),
            'position':('pays extra' if net>1e-9 else
                        'saves' if net<-1e-9 else 'exact')})
    most_extra=max(audit_per_person,key=lambda r:r['net_rounding_cents'])
    most_saved=min(audit_per_person,key=lambda r:r['net_rounding_cents'])
    raw_total_net=sum(r.pop('_net_raw') for r in audit_per_person)
    rounding_cent_audit={
      'per_person':audit_per_person,
      'most_extra_person':most_extra['name'],
      'most_extra_cents':most_extra['net_rounding_cents'],
      'most_saved_person':most_saved['name'],
      'most_saved_cents':most_saved['net_rounding_cents'],
      'spread_cents':round(most_extra['net_rounding_cents']
                           -most_saved['net_rounding_cents'],2),
      'total_net_cents':round(raw_total_net,2) or 0.0,
      'reconciles':(abs(sum(r['net_rounding_cents']
                            for r in audit_per_person))<=0.01*len(people)
                    and sum(owed.values())==total),
      'note':('Exact shares are often fractions of a cent, so item '
              'splits and the proportional tax, tip, discount and '
              'card surcharge allocations each round to whole cents. '
              'Positive net cents mean rounding made that person pay '
              'a little extra against the exact fractional share, '
              'negative means rounding saved them a little, and the '
              'nets add up to zero. It never changes what anyone '
              'owes.')}
    # All in item costs. A menu price is not what an item really
    # costs the table once tax and tip land on it: a 9 dollar shared
    # appetizer at 18 percent tip with tax is well over 11 dollars
    # all in. This spreads the grand total across the items in
    # proportion to each item total, which matches how tax, tip,
    # discount and card surcharge are allocated to people here, and
    # hands out the leftover cents by largest remainder so the all
    # in item costs add back up to the grand total exactly. Each
    # item is then split among its sharers with the same exact cent
    # divmod as the subtotal. It is an allocation, not a claim the
    # restaurant charged tax or tip item by item, and it never
    # changes what anyone owes.
    item_totals_cents=[cents(row['total']) for row in item_rows]
    raw_all_in=[total*c/items_total for c in item_totals_cents]
    all_in_cents=[int(v) for v in raw_all_in]
    leftover_cents=total-sum(all_in_cents)
    for i in sorted(range(len(item_rows)),
                    key=lambda i:raw_all_in[i]-all_in_cents[i],
                    reverse=True)[:leftover_cents]:
        all_in_cents[i]+=1
    all_in_rows=[]
    for row,item_cents,all_in in zip(item_rows,item_totals_cents,
                                     all_in_cents):
        sharer_share,sharer_extra=divmod(all_in,len(row['shared_by']))
        per_sharer=[{'name':person,
                     'all_in_share':money(
                         sharer_share+(1 if i<sharer_extra else 0))}
                    for i,person in enumerate(row['shared_by'])]
        all_in_rows.append({
            'name':row['name'],'quantity':row['quantity'],
            'menu_total':money(item_cents),'all_in_total':money(all_in),
            'markup_amount':money(all_in-item_cents),
            'markup_percent':(round(100*(all_in-item_cents)/item_cents,1)
                              if item_cents>0 else None),
            'shared_by':list(row['shared_by']),
            'per_sharer':per_sharer,
            'reconciles':sum(cents(s['all_in_share'])
                             for s in per_sharer)==all_in})
    priciest_all_in=max(all_in_rows,key=lambda r:cents(r['all_in_total']))
    all_in_item_costs={
      'items':all_in_rows,
      'items_total':money(items_total),'grand_total':money(total),
      'overall_markup_percent':round(100*(total-items_total)/items_total,1),
      'markup_per_food_dollar':round((total-items_total)/items_total,4),
      'priciest_item_name':priciest_all_in['name'],
      'priciest_item_all_in_total':priciest_all_in['all_in_total'],
      'reconciles':sum(all_in_cents)==total,
      'note':('All in cost spreads the grand total across items in '
              'proportion to each item total, the same way tax, tip, '
              'discount and card surcharge are allocated here, in '
              'exact cents, though rounding each item separately can '
              'put a person a cent from their exact share when the '
              'item splits are added back up. A discount pulls the '
              'markup down and can '
              'make it negative. It shows what each item really cost '
              'the table after tax and tip, not a per item charge '
              'from the restaurant, and it never changes what anyone '
              'owes.')}
    # Shared item split comparison. Shared items are split evenly
    # here, which is simple, but at a table where one person ordered
    # a steak and another ordered a side salad, splitting the shared
    # appetizer evenly can feel off. This prices the alternative:
    # each shared item split in proportion to the sharers' solo
    # subtotals, as a rough proxy for order size, with tax, discount,
    # tip and card surcharge then allocated in proportion to the new
    # subtotals. Every step uses largest remainder in exact cents, so
    # the alternative subtotals still add up to the food total and the
    # alternative totals to the same grand total. If none of an
    # item's sharers ordered anything solo, that item falls back to
    # the even split, and a sharer with no solo item pays nothing for
    # shared items under this method, which is shown plainly instead
    # of hidden. Solo subtotal is only a proxy, it does not prove who
    # ate more of a shared plate. Readout only, it never changes
    # what anyone owes.
    def allocate_weighted(amount,weights):
        weight_total=sum(weights.values())
        if weight_total<=0:
            base,extra=divmod(amount,len(people))
            return {person:base+(1 if i<extra else 0)
                    for i,person in enumerate(people)}
        raw={person:amount*weights[person]/weight_total
             for person in people}
        out={person:int(raw[person]) for person in people}
        left=amount-sum(out.values())
        for person in sorted(people,key=lambda person:raw[person]-out[person],
                             reverse=True)[:left]:
            out[person]+=1
        return out
    alt_shared={person:0 for person in people}
    zero_solo_sharers=[]
    for row in item_rows:
        if len(row['shared_by'])<2: continue
        row_total=cents(row['total'])
        weights={person:(solo_subtotal[person]
                         if person in row['shared_by'] else 0)
                 for person in people}
        for person in row['shared_by']:
            if solo_subtotal[person]==0 and person not in zero_solo_sharers:
                zero_solo_sharers.append(person)
        if sum(weights.values())<=0:
            share,extra=divmod(row_total,len(row['shared_by']))
            shares={person:0 for person in people}
            for i,person in enumerate(row['shared_by']):
                shares[person]=share+(1 if i<extra else 0)
        else:
            shares=allocate_weighted(row_total,weights)
        for person in people: alt_shared[person]+=shares[person]
    alt_subtotal={person:solo_subtotal[person]+alt_shared[person]
                  for person in people}
    alt_tax=allocate_weighted(tax,alt_subtotal)
    alt_discount=allocate_weighted(discount,alt_subtotal)
    alt_tip=allocate_weighted(tip,alt_subtotal)
    alt_surcharge=allocate_weighted(surcharge,alt_subtotal)
    alt_owed={person:alt_subtotal[person]+alt_tax[person]
              -alt_discount[person]+alt_tip[person]
              +alt_surcharge[person] for person in people}
    split_per_person=[{
        'name':person,'solo':money(solo_subtotal[person]),
        'shared_even':money(shared_subtotal[person]),
        'shared_proportional':money(alt_shared[person]),
        'subtotal_even':money(subtotal[person]),
        'subtotal_proportional':money(alt_subtotal[person]),
        'total_even':money(owed[person]),
        'total_proportional':money(alt_owed[person]),
        'delta_proportional_minus_even':money(alt_owed[person]-owed[person])}
        for person in people]
    biggest_mover=max(split_per_person,
                      key=lambda r:abs(cents(r['delta_proportional_minus_even'])))
    shared_split_comparison={
      'per_person':split_per_person,
      'shared_items_total':money(shared_items_total),
      'biggest_mover':biggest_mover['name'],
      'biggest_move':biggest_mover['delta_proportional_minus_even'],
      'zero_solo_sharers':zero_solo_sharers,
      'reconciles':(sum(alt_subtotal.values())==items_total
                    and sum(alt_owed.values())==total
                    and sum(alt_shared.values())==shared_items_total),
      'note':('Shared items are split evenly in the shares above. '
              'The proportional alternative splits each shared item '
              'in proportion to the sharers solo subtotals, as a '
              'rough proxy for order size, then allocates tax, '
              'discount, tip and card surcharge on the new '
              'subtotals, all in exact cents to the same grand '
              'total. Solo subtotal does not prove who ate more of '
              'a shared plate, and a sharer with no solo item pays '
              'nothing for shared items under this method. It never '
              'changes what anyone owes.')}
    return {'id':uuid.uuid4().hex[:10],'created':int(time.time()),'payer':payer,
      'payers':[p for p in people if paid[p]>0],'items':item_rows,
      'people':[{'name':p,'subtotal':money(subtotal[p]),'tax':money(tax_share[p]),
                 'discount':money(discount_share[p]),'tip':money(tip_share[p]),
                 'card_surcharge':money(surcharge_share[p]),'total':money(owed[p]),
                 'paid':money(paid[p]),'balance':money(balances[p])} for p in people],
      'summary':{'items_total':money(items_total),'tax':money(tax),'discount':money(discount),
                 'tip_percent':tip_percent,'tip':money(tip),'grand_total':money(total),
                 'tip_before_rounding':money(tip_before_rounding),
                 'tip_round_up_dollars':int(round_step),
                 'tip_round_up_amount':money(tip-tip_before_rounding),
                 'card_surcharge_percent':surcharge_percent,'card_surcharge':money(surcharge)},
      # What each person would owe under a plain even split, and the
      # difference the itemized split makes for them. Positive means
      # itemizing costs them more than splitting evenly, which is the
      # number people actually argue about at the table.
      'even_split_comparison':[
        {'name':p,'even_share':money(total//len(people)+(1 if i<total%len(people) else 0)),
         'itemized_minus_even':money(owed[p]-(total//len(people)+(1 if i<total%len(people) else 0)))}
        for i,p in enumerate(people)],
      'receipt_sanity_check':sanity,'tip_fairness':tip_fairness,
      'tip_tax_basis':tip_tax_basis,
      'tip_ladder':tip_ladder,'tip_ladder_note':tip_ladder_note,
      'whole_dollar_shares':whole_dollar_shares,
      'cash_breakdown':cash_breakdown,
      'sharing_concentration':sharing_concentration,
      'effective_tip_rate':effective_tip_rate,
      'largest_item_burden':largest_item_burden,
      'rounding_cent_audit':rounding_cent_audit,
      'all_in_item_costs':all_in_item_costs,
      'shared_split_comparison':shared_split_comparison,
      'payments':payments}

@app.get('/')
def index(): return HTML
@app.post('/api/split')
def api():
    try: result=split_bill(request.get_json(force=True))
    except Exception as exc: return jsonify(error=str(exc)),400
    (DATA/f"{result['id']}.json").write_text(json.dumps(result)); return jsonify(result)
@app.post('/api/export')
def export():
    result=request.get_json(force=True); out=io.StringIO(); w=csv.writer(out)
    w.writerow(['person','subtotal','tax','discount','tip','card_surcharge','total'])
    for p in result['people']: w.writerow([p['name'],p['subtotal'],p['tax'],p['discount'],p['tip'],p.get('card_surcharge',0),p['total']])
    if result.get('tip_fairness'):
        w.writerow([]); w.writerow(['tip_fairness_person','tip','even_tip_share','tip_minus_even_tip','share_of_tip_percent'])
        for p in result['tip_fairness']['per_person']:
            w.writerow([p['name'],p['tip'],p['even_tip_share'],p['tip_minus_even_tip'],p['share_of_tip_percent']])
    if result.get('tip_tax_basis'):
        tb=result['tip_tax_basis']
        w.writerow([]); w.writerow(['tip_basis','pre_tax_tip','post_tax_tip','tip_on_tax'])
        w.writerow(['amount',tb['pre_tax_tip'],tb['post_tax_tip'],tb['tip_on_tax']])
        w.writerow(['tip_on_tax_person','extra_if_post_tax'])
        for p in tb['per_person']: w.writerow([p['name'],p['extra_if_post_tax']])
    if result.get('tip_ladder'):
        w.writerow([]); w.writerow(['tip_ladder_percent','tip','card_surcharge','grand_total','is_chosen'])
        for rung in result['tip_ladder']:
            w.writerow([rung['tip_percent'],rung['tip'],rung['card_surcharge'],
                        rung['grand_total'],rung['is_chosen']])
        w.writerow(['tip_ladder_person','tip_percent','tip','total','delta_vs_current'])
        for rung in result['tip_ladder']:
            for p in rung['per_person']:
                w.writerow([p['name'],rung['tip_percent'],p['tip'],p['total'],
                            p['delta_vs_current']])
    if result.get('whole_dollar_shares'):
        wd=result['whole_dollar_shares']
        w.writerow([]); w.writerow(['whole_dollar_rounded_total',wd['rounded_total']])
        w.writerow(['whole_dollar_rounding_difference',wd['rounding_difference']])
        w.writerow(['whole_dollar_person','exact_total','whole_dollar_total','difference'])
        for p in wd['per_person']:
            w.writerow([p['name'],p['exact_total'],p['whole_dollar_total'],p['difference']])
    if result.get('cash_breakdown'):
        cb=result['cash_breakdown']
        w.writerow([]); w.writerow(['cash_total_moved',cb['total_cash_moved']])
        w.writerow(['cash_total_pieces',cb['total_pieces']])
        w.writerow(['cash_from','cash_to','amount','pieces','total_pieces'])
        for p in cb['payments']:
            w.writerow([p['from'],p['to'],p['amount'],
                        '; '.join(f"{piece['count']} x {piece['denomination']}"
                                  for piece in p['pieces']),
                        p['total_pieces']])
    if result.get('sharing_concentration'):
        scn=result['sharing_concentration']
        w.writerow([]); w.writerow(['sharing_solo_items_total',scn['solo_items_total']])
        w.writerow(['sharing_shared_items_total',scn['shared_items_total']])
        w.writerow(['sharing_shared_percent_of_items_total',
                    scn['shared_percent_of_items_total']])
        w.writerow(['sharing_most_shared_dependent',scn['most_shared_dependent']])
        w.writerow(['sharing_person','solo','shared','subtotal',
                    'shared_percent_of_subtotal'])
        for p in scn['per_person']:
            w.writerow([p['name'],p['solo'],p['shared'],p['subtotal'],
                        p['shared_percent_of_subtotal']])
    if result.get('effective_tip_rate'):
        etr=result['effective_tip_rate']
        w.writerow([]); w.writerow(['effective_tip_chosen_percent',
                                    etr['chosen_tip_percent']])
        w.writerow(['effective_tip_group_percent_of_food',
                    etr['group_effective_percent_of_food']])
        w.writerow(['effective_tip_group_percent_of_discounted_base',
                    etr['group_effective_percent_of_discounted_base']])
        w.writerow(['effective_tip_rate_spread_percentage_points',
                    etr['rate_spread_percentage_points']])
        w.writerow(['effective_tip_reconciles',etr['reconciles']])
        w.writerow(['effective_tip_person','food_subtotal','tip',
                    'effective_percent','deviation_percentage_points',
                    'deviation_cents','position_vs_group_rate'])
        for p in etr['per_person']:
            w.writerow([p['name'],p['food_subtotal'],p['tip'],
                        p['effective_percent'],
                        p['deviation_percentage_points'],
                        p['deviation_cents'],p['position_vs_group_rate']])
    if result.get('largest_item_burden'):
        lib=result['largest_item_burden']
        w.writerow([]); w.writerow(['largest_item_name',lib['item_name']])
        w.writerow(['largest_item_total',lib['item_total']])
        w.writerow(['largest_item_percent_of_items_total',
                    lib['percent_of_items_total']])
        w.writerow(['largest_item_heaviest_burden_person',
                    lib['heaviest_burden_person']])
        w.writerow(['largest_item_heaviest_relative_person',
                    lib['heaviest_relative_person']])
        w.writerow(['largest_item_reconciles',lib['reconciles']])
        w.writerow(['largest_item_person','burden','shares_item',
                    'percent_of_item','percent_of_own_subtotal'])
        for p in lib['per_person']:
            w.writerow([p['name'],p['burden'],p['shares_item'],
                        p['percent_of_item'],
                        p['percent_of_own_subtotal']])
    if result.get('rounding_cent_audit'):
        rca=result['rounding_cent_audit']
        w.writerow([]); w.writerow(['rounding_audit_most_extra_person',
                                    rca['most_extra_person']])
        w.writerow(['rounding_audit_most_extra_cents',rca['most_extra_cents']])
        w.writerow(['rounding_audit_most_saved_person',
                    rca['most_saved_person']])
        w.writerow(['rounding_audit_most_saved_cents',rca['most_saved_cents']])
        w.writerow(['rounding_audit_spread_cents',rca['spread_cents']])
        w.writerow(['rounding_audit_total_net_cents',rca['total_net_cents']])
        w.writerow(['rounding_audit_reconciles',rca['reconciles']])
        w.writerow(['rounding_audit_person','item_rounding_cents',
                    'tax_rounding_cents','tip_rounding_cents',
                    'discount_rounding_cents','surcharge_rounding_cents',
                    'net_rounding_cents','exact_total','charged_total',
                    'position'])
        for p in rca['per_person']:
            w.writerow([p['name'],p['item_rounding_cents'],
                        p['tax_rounding_cents'],p['tip_rounding_cents'],
                        p['discount_rounding_cents'],
                        p['surcharge_rounding_cents'],
                        p['net_rounding_cents'],p['exact_total'],
                        p['charged_total'],p['position']])
    if result.get('all_in_item_costs'):
        aic=result['all_in_item_costs']
        w.writerow([]); w.writerow(['all_in_overall_markup_percent',
                                    aic['overall_markup_percent']])
        w.writerow(['all_in_priciest_item',aic['priciest_item_name']])
        w.writerow(['all_in_priciest_item_total',
                    aic['priciest_item_all_in_total']])
        w.writerow(['all_in_reconciles',aic['reconciles']])
        w.writerow(['all_in_item','quantity','menu_total','all_in_total',
                    'markup_amount','markup_percent'])
        for row in aic['items']:
            w.writerow([row['name'],row['quantity'],row['menu_total'],
                        row['all_in_total'],row['markup_amount'],
                        row['markup_percent']])
        w.writerow(['all_in_item_sharer','item','all_in_share'])
        for row in aic['items']:
            for s in row['per_sharer']:
                w.writerow([s['name'],row['name'],s['all_in_share']])
    if result.get('shared_split_comparison'):
        ssc=result['shared_split_comparison']
        w.writerow([]); w.writerow(['shared_split_shared_items_total',
                                    ssc['shared_items_total']])
        w.writerow(['shared_split_biggest_mover',ssc['biggest_mover']])
        w.writerow(['shared_split_biggest_move',ssc['biggest_move']])
        w.writerow(['shared_split_reconciles',ssc['reconciles']])
        w.writerow(['shared_split_person','solo','shared_even',
                    'shared_proportional','subtotal_even',
                    'subtotal_proportional','total_even',
                    'total_proportional','delta_proportional_minus_even'])
        for p in ssc['per_person']:
            w.writerow([p['name'],p['solo'],p['shared_even'],
                        p['shared_proportional'],p['subtotal_even'],
                        p['subtotal_proportional'],p['total_even'],
                        p['total_proportional'],
                        p['delta_proportional_minus_even']])
    w.writerow([]); w.writerow(['from','to','amount'])
    for p in result['payments']: w.writerow([p['from'],p['to'],p['amount']])
    return send_file(io.BytesIO(out.getvalue().encode()),mimetype='text/csv',as_attachment=True,download_name='check-split.csv')
HTML=r'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Check Splitter</title>
<style>body{font-family:Arial;background:#101613;color:#eef5ef;margin:0}main{max-width:1050px;margin:auto;padding:20px}.card{background:#18231c;border:1px solid #2d4636;border-radius:14px;padding:16px;margin:14px 0}
input,select{padding:10px;border-radius:8px;border:1px solid #466653;background:#0d1512;color:white;margin:3px}button{background:#f5c518;border:0;border-radius:9px;padding:11px 15px;font-weight:700;cursor:pointer;margin:4px}
button.secondary{background:#284434;color:white}.row{display:flex;flex-wrap:wrap;align-items:center;gap:6px}.person{cursor:pointer}.person.off{opacity:.35}
table{width:100%;border-collapse:collapse}td,th{padding:9px;border-bottom:1px solid #2d4636;text-align:left}.stat{font-size:32px;font-weight:800}.muted{color:#b7c9bb}</style>
<main><h1>Check Splitter</h1><p class="muted">Split items fairly, including shared food, tax, tip and discounts. Tap names on an item to choose who shared it.</p>
<section class="card"><h2>1. People</h2><div class="row"><input id="newPerson" placeholder="Name"><button onclick="addPerson()">Add person</button></div>
<div id="people"></div><label>Who paid the whole check? <select id="payer"></select></label>
<p class="muted">Split payment instead? Enter what each person already put down (two cards, cash plus card). If any amount is filled in, those amounts are used and they must add up to the check total.</p>
<div id="paidInputs" class="row"></div></section>
<section class="card"><h2>2. Items</h2><div id="items"></div><button class="secondary" onclick="addItem()">Add item</button></section>
<section class="card"><h2>3. Tax, tip and discount</h2>
<label>Tax $ <input id="tax" type="number" step="0.01" value="4.80"></label>
<label>Tip % <input id="tip" type="number" step="1" value="18"></label>
<label>Discount $ <input id="discount" type="number" step="0.01" value="0"></label>
<label>Card surcharge % <input id="surcharge" type="number" step="0.1" min="0" max="20" value="0"></label>
<label>Receipt subtotal $ (optional) <input id="receiptSubtotal" type="number" step="0.01" placeholder="Printed on receipt"></label>
<label>Receipt total $ (optional) <input id="receiptTotal" type="number" step="0.01" placeholder="Printed on receipt"></label>
<label>Round tip up <select id="roundUp"><option value="0">No rounding</option><option value="1">To next $1</option><option value="5">To next $5</option></select></label>
<div class="row"><button class="secondary" onclick="setTip(15)">15%</button><button class="secondary" onclick="setTip(18)">18%</button><button class="secondary" onclick="setTip(20)">20%</button><button class="secondary" onclick="setTip(25)">25%</button></div>
<button onclick="calculate()">Split the check</button></section>
<section class="card" id="results" style="display:none"><h2>Who owes what</h2><div id="summary"></div>
<table><thead><tr><th>Person</th><th>Food</th><th>Tax</th><th>Tip</th><th>Card fee</th><th>Total</th><th>Already paid</th></tr></thead><tbody id="rows"></tbody></table>
<div id="sanity"></div><div id="tipFairness"></div><div id="effectiveTipRate"></div><div id="tipTaxBasis"></div><div id="tipLadder"></div><div id="wholeDollars"></div><div id="cashBreakdown"></div><div id="sharingConcentration"></div><div id="largestItemBurden"></div><div id="roundingCentAudit"></div><div id="allInItemCosts"></div><div id="sharedSplitComparison"></div><h3>Settle up</h3><div id="payments"></div><button onclick="exportCsv()">Export CSV</button>
<button class="secondary" onclick="copySummary()">Copy summary to text friends</button></section></main>
<script>
let people=['Niko','Alex','Sam'],items=[
 {name:'Burger',price:16.50,quantity:1,shared_by:['Niko']},
 {name:'Pasta',price:18,quantity:1,shared_by:['Alex']},
 {name:'Salad',price:13,quantity:1,shared_by:['Sam']},
 {name:'Fries to share',price:9,quantity:1,shared_by:['Niko','Alex','Sam']},
 {name:'Sodas',price:3.50,quantity:3,shared_by:['Niko','Alex','Sam']}];
let result=null;const $=id=>document.getElementById(id);
function renderPeople(){$('people').innerHTML=people.map((p,i)=>`<button class="secondary" onclick="removePerson(${i})">${p} ×</button>`).join('');
 $('payer').innerHTML=people.map(p=>`<option>${p}</option>`).join('');
 $('paidInputs').innerHTML=people.map((p,i)=>`<label>${p} paid $ <input type="number" step="0.01" min="0" data-paid-index="${i}" placeholder="0.00"></label>`).join('');renderItems();}
function addPerson(){const name=$('newPerson').value.trim();if(!name||people.includes(name))return;people.push(name);
 items.forEach(item=>item.shared_by.push(name));$('newPerson').value='';renderPeople();}
function removePerson(i){const name=people[i];people.splice(i,1);items.forEach(item=>item.shared_by=item.shared_by.filter(p=>p!==name));renderPeople();}
function renderItems(){$('items').innerHTML=items.map((item,i)=>`<div class="card"><div class="row">
 <input value="${item.name}" onchange="items[${i}].name=this.value" placeholder="Item">
 <label>$ <input type="number" step="0.01" value="${item.price}" onchange="items[${i}].price=+this.value"></label>
 <label>Qty <input type="number" min="1" value="${item.quantity}" onchange="items[${i}].quantity=+this.value"></label>
 <button class="secondary" onclick="items.splice(${i},1);renderItems()">Remove</button></div>
 <div>Shared by: ${people.map(p=>`<button class="person ${item.shared_by.includes(p)?'':'secondary off'}" onclick="toggleShare(${i},'${p}')">${p}</button>`).join('')}</div></div>`).join('');}
function toggleShare(i,person){const list=items[i].shared_by;const at=list.indexOf(person);
 if(at>=0)list.splice(at,1);else list.push(person);renderItems();}
function addItem(){items.push({name:'',price:0,quantity:1,shared_by:[...people]});renderItems();}
function setTip(value){$('tip').value=value;}
async function calculate(){const body={people,items,payer:$('payer').value,tax:+$('tax').value,tip_percent:+$('tip').value,discount:+$('discount').value,card_surcharge_percent:+$('surcharge').value,tip_round_up_dollars:+$('roundUp').value};
 const paid={};document.querySelectorAll('[data-paid-index]').forEach(el=>{const v=+el.value;if(v>0)paid[people[+el.dataset.paidIndex]]=v;});
 if(Object.keys(paid).length)body.payments_made=paid;
 if($('receiptSubtotal').value)body.receipt_subtotal=+$('receiptSubtotal').value;
 if($('receiptTotal').value)body.receipt_total=+$('receiptTotal').value;
 const r=await fetch('/api/split',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});result=await r.json();
 if(result.error)return alert(result.error);$('results').style.display='block';
 $('summary').innerHTML=`<div class="stat">$${result.summary.grand_total.toFixed(2)}</div><p>Food $${result.summary.items_total.toFixed(2)} + tax $${result.summary.tax.toFixed(2)} + tip $${result.summary.tip.toFixed(2)}${result.summary.discount?` - discount $${result.summary.discount.toFixed(2)}`:''}${result.summary.card_surcharge?` + card surcharge $${result.summary.card_surcharge.toFixed(2)} (${result.summary.card_surcharge_percent}% for paying by card)`:''}${result.summary.tip_round_up_amount?` (tip rounded up by $${result.summary.tip_round_up_amount.toFixed(2)} from $${result.summary.tip_before_rounding.toFixed(2)})`:''}</p>`;
 $('rows').innerHTML=result.people.map(p=>`<tr><td>${p.name}${result.payers.includes(p.name)?' (paid)':''}</td><td>$${p.subtotal.toFixed(2)}</td><td>$${p.tax.toFixed(2)}</td><td>$${p.tip.toFixed(2)}</td><td>$${(p.card_surcharge||0).toFixed(2)}</td><td><b>$${p.total.toFixed(2)}</b></td><td>$${p.paid.toFixed(2)}</td></tr>`).join('');
 const sc=result.receipt_sanity_check;
 $('sanity').innerHTML=(sc&&!sc.ok)?'<h3>Receipt check</h3>'+[sc.receipt_subtotal,sc.receipt_total].filter(c=>c&&!c.matches).map(c=>`<p>${c.note}</p>`).join('')+sc.warnings.map(w=>`<p>${w}</p>`).join(''):(sc&&(sc.receipt_subtotal||sc.receipt_total)?'<p>Receipt check: the printed totals match the entered items.</p>':'');
 const tf=result.tip_fairness;
 $('tipFairness').innerHTML=tf&&result.summary.tip>0?`<h3>Tip fairness</h3><p>Largest share of the tip: <b>${tf.largest_tip_payer}</b> at ${tf.largest_tip_share_percent}% of the $${result.summary.tip.toFixed(2)} tip.</p>`+tf.per_person.map(p=>`<p>${p.name}: tip $${p.tip.toFixed(2)} (${p.share_of_tip_percent}% of the tip), versus $${p.even_tip_share.toFixed(2)} if the tip were split evenly (${p.tip_minus_even_tip>=0?'+':''}$${p.tip_minus_even_tip.toFixed(2)}).</p>`).join('')+`<p class="muted">${tf.note}</p>`:'';
 const etr=result.effective_tip_rate;
 $('effectiveTipRate').innerHTML=etr?`<h3>Effective tip rate</h3><p>The group paid <b>${etr.group_effective_percent_of_food}%</b> of the $${etr.group_food_subtotal.toFixed(2)} food subtotal in tip, against ${etr.chosen_tip_percent}% chosen${etr.group_effective_percent_of_discounted_base!==null&&etr.group_effective_percent_of_discounted_base!==etr.group_effective_percent_of_food?` (${etr.group_effective_percent_of_discounted_base}% of the discounted amount the tip was figured on)`:''}. Rate spread across the group: <b>${etr.rate_spread_percentage_points} percentage points</b>.</p>`+etr.per_person.map(p=>`<p>${p.name}: $${p.tip.toFixed(2)} tip on $${p.food_subtotal.toFixed(2)} of food is ${p.effective_percent===null?'not rated, sharing nothing':`<b>${p.effective_percent}%</b>, ${p.position_vs_group_rate} the group rate (${p.deviation_percentage_points>=0?'+':''}${p.deviation_percentage_points} percentage points, ${p.deviation_cents>=0?'+':''}${p.deviation_cents} cents from the exact proportional amount)`}.</p>`).join('')+`<p class="muted">${etr.note}</p>`:'';
 const tb=result.tip_tax_basis;
 $('tipTaxBasis').innerHTML=tb&&result.summary.tax>0&&result.summary.tip>0?`<h3>Tip before or after tax?</h3><p>The tip here is figured on the pre tax amount ($${tb.pre_tax_base.toFixed(2)}), giving $${tb.pre_tax_tip.toFixed(2)}. The same percent on the post tax total ($${tb.post_tax_base.toFixed(2)}) would be $${tb.post_tax_tip.toFixed(2)}, which adds <b>$${tb.tip_on_tax.toFixed(2)} of tip on the tax itself</b>: ${tb.per_person.map(p=>`${p.name} +$${p.extra_if_post_tax.toFixed(2)}`).join(', ')}.</p><p class="muted">${tb.note}</p>`:'';
 const ladder=result.tip_ladder;
 $('tipLadder').innerHTML=ladder&&ladder.length?'<h3>Tip ladder</h3>'+ladder.map(r=>`<p><b>${r.tip_percent}%</b>${r.is_chosen?' (chosen)':''}: tip $${r.tip.toFixed(2)}, check total $${r.grand_total.toFixed(2)} (${r.per_person.map(p=>`${p.name} $${p.total.toFixed(2)}`).join(', ')})</p>`).join('')+`<p class="muted">${result.tip_ladder_note}</p>`:'';
 const wd=result.whole_dollar_shares;
 $('wholeDollars').innerHTML=wd?`<h3>Whole dollar shares</h3><p>Paying back in whole dollars: ${wd.per_person.map(p=>`${p.name} <b>$${p.whole_dollar_total}</b> (exact $${p.exact_total.toFixed(2)}, ${p.difference>=0?'+':''}$${p.difference.toFixed(2)})`).join(', ')}. Together that is $${wd.rounded_total.toFixed(2)}, ${wd.rounding_difference===0?'exactly the check total':(wd.rounding_difference>0?'$'+wd.rounding_difference.toFixed(2)+' over':'$'+Math.abs(wd.rounding_difference).toFixed(2)+' under')+' the real total'}.</p><p class="muted">${wd.note}</p>`:'';
 const cb=result.cash_breakdown;
 $('cashBreakdown').innerHTML=cb&&cb.payments.length?`<h3>Paying in cash</h3>`+cb.payments.map(p=>`<p><b>${p.from}</b> hands <b>${p.to}</b> $${p.amount.toFixed(2)} as ${p.pieces.map(piece=>`${piece.count} x ${piece.denomination}`).join(', ')} (${p.total_pieces} pieces).</p>`).join('')+`<p class="muted">${cb.note} Total cash moved: $${cb.total_cash_moved.toFixed(2)} in ${cb.total_pieces} pieces.</p>`:'';
 const sh=result.sharing_concentration;
 $('sharingConcentration').innerHTML=sh?`<h3>Solo versus shared items</h3><p>Shared items are $${sh.shared_items_total.toFixed(2)} of the $${result.summary.items_total.toFixed(2)} food total (${sh.shared_percent_of_items_total}%), across ${sh.shared_item_count} shared and ${sh.solo_item_count} solo items. Most dependent on shared items: <b>${sh.most_shared_dependent}</b> at ${sh.most_shared_percent}% of their subtotal.</p>`+sh.per_person.map(p=>`<p>${p.name}: $${p.solo.toFixed(2)} solo plus $${p.shared.toFixed(2)} shared = $${p.subtotal.toFixed(2)} subtotal${p.shared_percent_of_subtotal===null?' (sharing nothing)':` (${p.shared_percent_of_subtotal}% shared)`}.</p>`).join('')+`<p class="muted">${sh.note}</p>`:'';
 const lib=result.largest_item_burden;
 $('largestItemBurden').innerHTML=lib?`<h3>Largest item burden</h3><p>The largest item is <b>${lib.item_name}</b> at $${lib.item_total.toFixed(2)}${lib.quantity>1?` (quantity ${lib.quantity})`:''}, ${lib.percent_of_items_total}% of the $${result.summary.items_total.toFixed(2)} food total, ${lib.is_solo?'ordered solo':'shared by '+lib.sharer_count+' people'}. Heaviest burden: <b>${lib.heaviest_burden_person}</b> at $${lib.heaviest_burden.toFixed(2)}${lib.heaviest_relative_person?`, and relative to their own order <b>${lib.heaviest_relative_person}</b> carries the most at ${lib.heaviest_relative_percent}% of their subtotal`:''}.</p>`+lib.per_person.filter(p=>p.shares_item).map(p=>`<p>${p.name}: $${p.burden.toFixed(2)} of this item (${p.percent_of_item}% of the item${p.percent_of_own_subtotal===null?'':`, ${p.percent_of_own_subtotal}% of their own subtotal`}).</p>`).join('')+`<p class="muted">${lib.note}</p>`:'';
 const rca=result.rounding_cent_audit;
 $('roundingCentAudit').innerHTML=rca?`<h3>Rounding cent audit</h3><p>Rounding to whole cents moved at most <b>${Math.max(Math.abs(rca.most_extra_cents),Math.abs(rca.most_saved_cents))} cents</b> for anyone: <b>${rca.most_extra_person}</b> pays ${rca.most_extra_cents} cents extra against the exact fractional share, <b>${rca.most_saved_person}</b> saves ${Math.abs(rca.most_saved_cents)} cents, a spread of ${rca.spread_cents} cents, and the nets add up to ${rca.total_net_cents} cents.</p>`+rca.per_person.map(p=>`<p>${p.name}: exact $${p.exact_total.toFixed(4)}, charged $${p.charged_total.toFixed(2)} (${p.net_rounding_cents>=0?'+':''}${p.net_rounding_cents} cents from rounding: items ${p.item_rounding_cents}, tax ${p.tax_rounding_cents}, tip ${p.tip_rounding_cents}, discount ${p.discount_rounding_cents}, card surcharge ${p.surcharge_rounding_cents}).</p>`).join('')+`<p class="muted">${rca.note}</p>`:'';
 const aic=result.all_in_item_costs;
 $('allInItemCosts').innerHTML=aic?`<h3>All in item costs</h3><p>Tax, tip${result.summary.discount?', discount':''}${result.summary.card_surcharge?' and card surcharge':''} put the real markup at <b>${aic.overall_markup_percent}%</b> over menu prices, about <b>$${aic.markup_per_food_dollar.toFixed(2)} extra per food dollar</b>. Priciest item all in: <b>${aic.priciest_item_name}</b> at $${aic.priciest_item_all_in_total.toFixed(2)}.</p>`+aic.items.map(row=>`<p>${row.name}${row.quantity>1?` (quantity ${row.quantity})`:''}: $${row.menu_total.toFixed(2)} on the menu, <b>$${row.all_in_total.toFixed(2)} all in</b> (${row.markup_amount>=0?'+':''}$${row.markup_amount.toFixed(2)}${row.markup_percent===null?'':`, ${row.markup_percent}%`}), split as ${row.per_sharer.map(s=>`${s.name} $${s.all_in_share.toFixed(2)}`).join(', ')}.</p>`).join('')+`<p class="muted">${aic.note}</p>`:'';
 const ssc=result.shared_split_comparison;
 $('sharedSplitComparison').innerHTML=ssc&&ssc.shared_items_total>0?`<h3>Shared items: even versus proportional</h3><p>Shared items total $${ssc.shared_items_total.toFixed(2)}. Split in proportion to solo orders instead of evenly, the biggest move is <b>${ssc.biggest_mover}</b> at ${ssc.biggest_move>=0?'+':''}$${ssc.biggest_move.toFixed(2)}.</p>`+ssc.per_person.map(p=>`<p>${p.name}: $${p.solo.toFixed(2)} solo, shared $${p.shared_even.toFixed(2)} even versus $${p.shared_proportional.toFixed(2)} proportional, total $${p.total_even.toFixed(2)} even versus <b>$${p.total_proportional.toFixed(2)} proportional</b> (${p.delta_proportional_minus_even>=0?'+':''}$${p.delta_proportional_minus_even.toFixed(2)}).</p>`).join('')+`<p class="muted">${ssc.note}</p>`:'';
 $('payments').innerHTML=result.payments.map(p=>`<p><b>${p.from}</b> pays <b>${p.to}</b> $${p.amount.toFixed(2)}</p>`).join('')||'<p>Nobody owes anything.</p>';}
async function exportCsv(){const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)});
 const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download='check-split.csv';a.click();}
async function copySummary(){const text='Check split\n'+result.payments.map(p=>`${p.from} pays ${p.to} $${p.amount.toFixed(2)}`).join('\n');
 await navigator.clipboard.writeText(text);alert('Copied. Paste it into your group chat.');}
renderPeople();calculate();
</script>'''
if __name__=='__main__': app.run(host='127.0.0.1',port=5003)
