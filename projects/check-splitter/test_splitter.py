from app import split_bill
def test_split_adds_up_exactly():
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko','tax':4.80,'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Fries','price':9,'shared_by':['Niko','Alex','Sam']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']}]})
    assert round(sum(p['total'] for p in result['people']),2)==result['summary']['grand_total']
    assert round(sum(p['amount'] for p in result['payments']),2)==round(result['summary']['grand_total']-result['people'][0]['total'],2)

def test_negative_price_and_duplicate_sharing():
    import pytest
    with pytest.raises(ValueError):
        split_bill({'people':['A','B'],'items':[{'name':'x','price':-5,'shared_by':['A']}]})
    result=split_bill({'people':['A','B'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':10,'shared_by':['A','A','B']}]})
    assert [p['total'] for p in result['people']]==[5.0,5.0]

def test_round_up_tip_to_next_dollar_and_five():
    base={'people':['A','B'],'payer':'A','tax':0,'tip_percent':18,
          'items':[{'name':'x','price':50,'shared_by':['A','B']}]}
    plain=split_bill(base)
    assert plain['summary']['tip']==9.0 and plain['summary']['tip_round_up_amount']==0
    # 18 percent of 53 dollars is 9.54, rounds up to 10 dollars.
    rounded=split_bill({**base,'tip_round_up_dollars':1,
                        'items':[{'name':'x','price':53,'shared_by':['A','B']}]})
    assert rounded['summary']['tip_before_rounding']==9.54
    assert rounded['summary']['tip']==10.0
    assert rounded['summary']['tip_round_up_amount']==0.46
    assert round(sum(p['total'] for p in rounded['people']),2)==rounded['summary']['grand_total']==63.0
    five=split_bill({**base,'tip_round_up_dollars':5,
                     'items':[{'name':'x','price':53,'shared_by':['A','B']}]})
    assert five['summary']['tip']==10.0
    # Boolean form still works and means the 1 dollar step.
    assert split_bill({**base,'round_up_tip':True,
                       'items':[{'name':'x','price':53,'shared_by':['A','B']}]})['summary']['tip']==10.0

def test_round_up_tip_exact_dollar_and_invalid_step():
    import pytest
    exact=split_bill({'people':['A','B'],'tax':0,'tip_percent':20,'tip_round_up_dollars':1,
                      'items':[{'name':'x','price':50,'shared_by':['A','B']}]})
    assert exact['summary']['tip']==10.0 and exact['summary']['tip_round_up_amount']==0
    with pytest.raises(ValueError):
        split_bill({'people':['A','B'],'tip_round_up_dollars':2,
                    'items':[{'name':'x','price':50,'shared_by':['A','B']}]})

def test_multiple_payers_settle_with_few_payments():
    # Three people, 30 dollars each owed. A paid 60, B paid 30, C paid 0.
    result=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':0,
      'payments_made':{'A':60,'B':30},
      'items':[{'name':'x','price':90,'shared_by':['A','B','C']}]})
    assert result['payers']==['A','B']
    assert [p['paid'] for p in result['people']]==[60.0,30.0,0]
    assert [p['balance'] for p in result['people']]==[30.0,0,-30.0]
    # One payment settles everyone, not a payment to each payer.
    assert result['payments']==[{'from':'C','to':'A','amount':30.0}]

def test_multiple_payers_partial_and_mismatch():
    import pytest
    base={'people':['A','B','C'],'tax':0,'tip_percent':0,
          'items':[{'name':'x','price':90,'shared_by':['A','B','C']}]}
    # A overpaid by 20, B overpaid by 10, C owes 30: two payments.
    result=split_bill({**base,'payments_made':{'A':50,'B':40}})
    assert sorted((p['from'],p['to'],p['amount']) for p in result['payments'])==[
        ('C','A',20.0),('C','B',10.0)]
    # Payments that do not add up to the total are rejected, not fudged.
    with pytest.raises(ValueError):
        split_bill({**base,'payments_made':{'A':50,'B':30}})
    with pytest.raises(ValueError):
        split_bill({**base,'payments_made':{'Zed':90}})
    with pytest.raises(ValueError):
        split_bill({**base,'payments_made':{'A':100,'B':-10}})

def test_even_split_comparison():
    result=split_bill({'people':['A','B'],'payer':'A','tax':0,'tip_percent':0,
      'items':[{'name':'Steak','price':40,'shared_by':['A']},
               {'name':'Salad','price':10,'shared_by':['B']}]})
    comp={c['name']:c for c in result['even_split_comparison']}
    assert comp['A']['even_share']==25.0 and comp['A']['itemized_minus_even']==15.0
    assert comp['B']['itemized_minus_even']==-15.0
    assert round(sum(c['itemized_minus_even'] for c in comp.values()),2)==0

def test_receipt_sanity_check_match_and_pre_tip_hint():
    base={'people':['A','B'],'payer':'A','tax':4,'tip_percent':20,
          'items':[{'name':'x','price':50,'shared_by':['A','B']}]}
    # Items 50, tax 4, tip 10, grand total 64.
    ok=split_bill({**base,'receipt_subtotal':50,'receipt_total':64})
    sc=ok['receipt_sanity_check']
    assert sc['ok'] is True
    assert sc['receipt_total']['difference']==0 and sc['receipt_total']['matches']
    # Receipt total taken before tip is named as such, not just flagged.
    pre=split_bill({**base,'receipt_total':54})['receipt_sanity_check']
    assert pre['ok'] is False and 'before tip' in pre['receipt_total']['note']
    assert pre['receipt_total']['difference']==-10.0

def test_receipt_sanity_check_mismatch_and_warnings():
    import pytest
    base={'people':['A','B','C'],'payer':'A','tax':0,'tip_percent':0,
          'items':[{'name':'x','price':50,'shared_by':['A','B']},
                   {'name':'mystery','price':0,'shared_by':['A']}]}
    sc=split_bill({**base,'receipt_subtotal':58})['receipt_sanity_check']
    assert sc['receipt_subtotal']['difference']==8.0
    assert 'missed item' in sc['receipt_subtotal']['note']
    assert any('zero price' in w for w in sc['warnings'])
    assert any('C is not sharing' in w for w in sc['warnings'])
    # The flag never changes shares: totals still sum to the entered items.
    result=split_bill({**base,'receipt_total':999})
    assert round(sum(p['total'] for p in result['people']),2)==50.0
    with pytest.raises(ValueError):
        split_bill({**base,'receipt_total':-5})

def test_card_surcharge_split_proportionally_exact_cents():
    # A ordered 40, B ordered 10, no tax or tip. A 3 percent card
    # surcharge on the 50 dollar total is 1.50, split 4 to 1.
    result=split_bill({'people':['A','B'],'payer':'A','tax':0,'tip_percent':0,
      'card_surcharge_percent':3,
      'items':[{'name':'Steak','price':40,'shared_by':['A']},
               {'name':'Salad','price':10,'shared_by':['B']}]})
    assert result['summary']['card_surcharge']==1.50
    assert [p['card_surcharge'] for p in result['people']]==[1.20,0.30]
    assert [p['total'] for p in result['people']]==[41.20,10.30]
    assert result['summary']['grand_total']==51.50
    assert round(sum(p['total'] for p in result['people']),2)==51.50
    assert result['payments']==[{'from':'B','to':'A','amount':10.30}]

def test_card_surcharge_base_and_odd_cents_reconcile():
    # Surcharge base is the total before the surcharge: items 33.33
    # minus 3.33 discount plus 2.40 tax plus 20 percent tip on 30.00
    # (6.00) is 38.40, and 2.5 percent of that is 0.96 exactly.
    result=split_bill({'people':['A','B','C'],'payer':'A','tax':2.40,
      'discount':3.33,'tip_percent':20,'card_surcharge_percent':2.5,
      'items':[{'name':'x','price':33.33,'shared_by':['A','B','C']}]})
    assert result['summary']['card_surcharge']==0.96
    assert round(sum(p['card_surcharge'] for p in result['people']),2)==0.96
    assert round(sum(p['total'] for p in result['people']),2)==result['summary']['grand_total']
    # Default is no surcharge, and out of range percents are rejected.
    plain=split_bill({'people':['A','B'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':10,'shared_by':['A','B']}]})
    assert plain['summary']['card_surcharge']==0
    assert [p['card_surcharge'] for p in plain['people']]==[0,0]
    import pytest
    for bad in (-1,25):
        with pytest.raises(ValueError):
            split_bill({'people':['A','B'],'card_surcharge_percent':bad,
                        'items':[{'name':'x','price':10,'shared_by':['A','B']}]})

def test_tip_fairness_uneven_orders():
    # Default style check: tip is 18 percent of 67.00, which is 12.06.
    # Proportional tips are 4.14, 4.41 and 3.51. An even tip split would
    # be 4.02 each, so the smallest order would cover 0.51 of the
    # others' tip if the tip were split evenly.
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko','tax':4.80,
      'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']},
               {'name':'Fries','price':9,'shared_by':['Niko','Alex','Sam']},
               {'name':'Sodas','price':3.50,'quantity':3,
                'shared_by':['Niko','Alex','Sam']}]})
    tf=result['tip_fairness']
    assert [p['tip'] for p in tf['per_person']]==[4.14,4.41,3.51]
    assert [p['even_tip_share'] for p in tf['per_person']]==[4.02,4.02,4.02]
    assert [p['tip_minus_even_tip'] for p in tf['per_person']]==[0.12,0.39,-0.51]
    assert round(sum(p['tip_minus_even_tip'] for p in tf['per_person']),2)==0
    assert tf['largest_tip_payer']=='Alex'
    assert tf['largest_tip_share_percent']==36.6
    assert [p['effective_tip_percent_of_subtotal'] for p in tf['per_person']]==[18.0,18.0,18.0]

def test_tip_fairness_equal_orders_and_no_tip():
    # Equal orders: proportional and even tip shares agree, so nobody
    # subsidizes anyone. Odd tip cents still reconcile exactly.
    result=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':20,
      'items':[{'name':'x','price':30,'shared_by':['A','B','C']}]})
    tf=result['tip_fairness']
    assert [p['tip_minus_even_tip'] for p in tf['per_person']]==[0,0,0]
    # Three equal shares round to 33.3 percent each, summing to 99.9.
    assert abs(sum(p['share_of_tip_percent'] for p in tf['per_person'])-100)<=0.2
    no_tip=split_bill({'people':['A','B'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':10,'shared_by':['A']},
               {'name':'y','price':30,'shared_by':['B']}]})
    tf=no_tip['tip_fairness']
    assert [p['share_of_tip_percent'] for p in tf['per_person']]==[0.0,0.0]
    assert tf['largest_tip_share_percent']==0.0
    # A person sharing nothing has no subtotal to rate the tip against.
    ghost=split_bill({'people':['A','B'],'tax':0,'tip_percent':20,
      'items':[{'name':'x','price':10,'shared_by':['A']}]})
    assert ghost['tip_fairness']['per_person'][1]['effective_tip_percent_of_subtotal'] is None

def test_tip_tax_basis_pre_vs_post_tax_exact_cents():
    # A ordered 75, B ordered 25, tax 8, tip 20 percent. Pre tax tip is
    # 20.00 on 100, post tax tip is 21.60 on 108, so tipping on the tax
    # adds 1.60, split 1.20 and 0.40 in proportion to the orders.
    result=split_bill({'people':['A','B'],'payer':'A','tax':8,'tip_percent':20,
      'items':[{'name':'x','price':75,'shared_by':['A']},
               {'name':'y','price':25,'shared_by':['B']}]})
    basis=result['tip_tax_basis']
    assert basis['pre_tax_base']==100.0 and basis['post_tax_base']==108.0
    assert basis['pre_tax_tip']==20.0 and basis['post_tax_tip']==21.60
    assert basis['tip_on_tax']==1.60
    assert [p['extra_if_post_tax'] for p in basis['per_person']]==[1.20,0.40]
    assert round(sum(p['extra_if_post_tax'] for p in basis['per_person']),2)==basis['tip_on_tax']
    # Readout only: the charged tip stays the pre tax amount.
    assert result['summary']['tip']==20.0

def test_tip_tax_basis_discount_no_tax_and_round_up():
    # Discount comes off the tip base first: 100 minus 10 is 90, plus 9
    # tax is 99, so at 10 percent the tips are 9.00 and 9.90.
    result=split_bill({'people':['A','B'],'tax':9,'discount':10,'tip_percent':10,
      'items':[{'name':'x','price':100,'shared_by':['A','B']}]})
    basis=result['tip_tax_basis']
    assert basis['pre_tax_tip']==9.0 and basis['post_tax_tip']==9.90
    assert basis['tip_on_tax']==0.90
    assert round(sum(p['extra_if_post_tax'] for p in basis['per_person']),2)==0.90
    # No tax means no difference, and odd cents still reconcile exactly.
    no_tax=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':18,
      'items':[{'name':'x','price':67,'shared_by':['A','B','C']}]})
    assert no_tax['tip_tax_basis']['tip_on_tax']==0
    assert all(p['extra_if_post_tax']==0 for p in no_tax['tip_tax_basis']['per_person'])
    odd=split_bill({'people':['A','B','C'],'tax':4.80,'tip_percent':18,
      'tip_round_up_dollars':1,
      'items':[{'name':'x','price':67,'shared_by':['A','B','C']}]})
    # Comparison uses the unrounded percent amounts even when the
    # charged tip is rounded up, and per person extras sum to the cent.
    assert odd['tip_tax_basis']['tip_on_tax']==0.86
    assert round(sum(p['extra_if_post_tax']
                     for p in odd['tip_tax_basis']['per_person']),2)==0.86
    assert odd['summary']['tip']==13.0

def test_tip_ladder_totals_and_deltas_exact_cents():
    # A ordered 75, B ordered 25, tax 8, chosen tip 20 percent.
    # Current totals: A 75 + 6 tax + 15 tip = 96, B 25 + 2 + 5 = 32.
    # At 15 percent the tip is 15.00 and the check is 123.00, at
    # 25 percent the tip is 25.00 and the check is 133.00.
    result=split_bill({'people':['A','B'],'payer':'A','tax':8,'tip_percent':20,
      'items':[{'name':'x','price':75,'shared_by':['A']},
               {'name':'y','price':25,'shared_by':['B']}]})
    ladder={r['tip_percent']:r for r in result['tip_ladder']}
    assert [r['tip_percent'] for r in result['tip_ladder']]==[15,18,20,25]
    assert ladder[15]['tip']==15.0 and ladder[15]['grand_total']==123.0
    assert [p['total'] for p in ladder[15]['per_person']]==[92.25,30.75]
    assert [p['delta_vs_current'] for p in ladder[15]['per_person']]==[-3.75,-1.25]
    assert ladder[25]['tip']==25.0 and ladder[25]['grand_total']==133.0
    assert [p['total'] for p in ladder[25]['per_person']]==[99.75,33.25]
    assert [p['delta_vs_current'] for p in ladder[25]['per_person']]==[3.75,1.25]
    # The chosen rung matches the charged split exactly, delta zero.
    assert ladder[20]['is_chosen'] is True
    assert ladder[15]['is_chosen'] is False
    assert [p['total'] for p in ladder[20]['per_person']]==[96.0,32.0]
    assert [p['delta_vs_current'] for p in ladder[20]['per_person']]==[0,0]
    # Readout only: the charged tip and total do not move.
    assert result['summary']['tip']==20.0
    assert result['summary']['grand_total']==128.0

def test_tip_ladder_surcharge_recomputed_and_odd_cents():
    # Items 100 split 75 and 25, no tax, chosen tip 20 percent and a
    # 3 percent card surcharge. At 15 percent the tip is 15.00, the
    # surcharge base is 115.00 and the surcharge is 3.45, split
    # 2.59 and 0.86 after the rounding cent lands on the larger
    # share, so totals are 88.84 and 29.61 on a 118.45 check.
    result=split_bill({'people':['A','B'],'payer':'A','tax':0,'tip_percent':20,
      'card_surcharge_percent':3,
      'items':[{'name':'x','price':75,'shared_by':['A']},
               {'name':'y','price':25,'shared_by':['B']}]})
    ladder={r['tip_percent']:r for r in result['tip_ladder']}
    assert ladder[15]['card_surcharge']==3.45
    assert ladder[15]['grand_total']==118.45
    assert [p['total'] for p in ladder[15]['per_person']]==[88.84,29.61]
    # Every rung reconciles: per person totals sum to the rung grand
    # total and per person tips sum to the rung tip, to the cent.
    for rung in result['tip_ladder']:
        assert round(sum(p['total'] for p in rung['per_person']),2)==rung['grand_total']
        assert round(sum(p['tip'] for p in rung['per_person']),2)==rung['tip']
    # Odd cents with three people and a discount still reconcile, and
    # ladder tips stay the plain percent amounts even when the
    # charged tip is rounded up.
    odd=split_bill({'people':['A','B','C'],'tax':4.80,'discount':3.33,
      'tip_percent':18,'tip_round_up_dollars':5,
      'items':[{'name':'x','price':67,'shared_by':['A','B','C']}]})
    assert odd['summary']['tip']==15.0
    for rung in odd['tip_ladder']:
        assert round(sum(p['total'] for p in rung['per_person']),2)==rung['grand_total']
        assert round(sum(p['tip'] for p in rung['per_person']),2)==rung['tip']
    rung18=[r for r in odd['tip_ladder'] if r['tip_percent']==18][0]
    assert rung18['is_chosen'] is True and rung18['tip']==11.46

def test_whole_dollar_shares_reconcile_to_rounded_total():
    # Exact shares 24.67, 26.56 and 20.24 on a 71.47 check. Rounding
    # each share on its own gives 25 + 27 + 20 = 72, over the check.
    # Largest remainder gives 25, 26 and 20, which add up to the
    # 71 dollar rounded total, 47 cents under the real total.
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko','tax':4.80,
      'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Fries','price':9,'shared_by':['Niko','Alex','Sam']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']}]})
    wd=result['whole_dollar_shares']
    assert [p['exact_total'] for p in wd['per_person']]==[24.67,26.56,20.24]
    assert [p['whole_dollar_total'] for p in wd['per_person']]==[25,26,20]
    assert [p['difference'] for p in wd['per_person']]==[0.33,-0.56,-0.24]
    assert wd['rounded_total']==71.0 and wd['rounding_difference']==-0.47
    assert wd['reconciles'] is True
    # Readout only: exact shares and the grand total do not move.
    assert result['summary']['grand_total']==71.47
    assert [p['total'] for p in result['people']]==[24.67,26.56,20.24]

def test_whole_dollar_shares_ties_and_small_shares():
    # Three equal 10.40 shares on a 31.20 check. Naive rounding gives
    # 10 each, a dollar short of the 31 dollar rounded total, so one
    # person takes the leftover dollar and nobody is off by a dollar.
    tied=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':31.20,'shared_by':['A','B','C']}]})
    wd=tied['whole_dollar_shares']
    assert [p['whole_dollar_total'] for p in wd['per_person']]==[11,10,10]
    assert wd['rounded_total']==31.0 and wd['rounding_difference']==-0.2
    assert all(abs(p['difference'])<1 for p in wd['per_person'])
    # A share under a dollar can round to zero whole dollars, and the
    # difference is still shown rather than hidden.
    small=split_bill({'people':['A','B'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':20.60,'shared_by':['A']},
               {'name':'y','price':0.40,'shared_by':['B']}]})
    wd=small['whole_dollar_shares']
    assert [p['whole_dollar_total'] for p in wd['per_person']]==[21,0]
    assert wd['rounded_total']==21.0 and wd['rounding_difference']==0.0
    assert wd['reconciles'] is True

def test_cash_breakdown_fewest_pieces_exact_cents():
    # Alex owes 26.56 and Sam owes 20.24 on the usual check. Greedy
    # largest first gives the fewest US bills and coins, and each
    # breakdown must add back up to its payment to the exact cent.
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko','tax':4.80,
      'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Fries','price':9,'shared_by':['Niko','Alex','Sam']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']}]})
    cb=result['cash_breakdown']
    alex,sam=cb['payments']
    assert (alex['from'],alex['amount'])==('Alex',26.56)
    assert [(p['denomination'],p['count']) for p in alex['pieces']]==[
        ('$20 bill',1),('$5 bill',1),('$1 bill',1),
        ('quarter',2),('nickel',1),('penny',1)]
    assert alex['total_pieces']==7 and alex['reconciles'] is True
    assert [(p['denomination'],p['count']) for p in sam['pieces']]==[
        ('$20 bill',1),('dime',2),('penny',4)]
    for payment in cb['payments']:
        assert sum(round(p['subtotal']*100) for p in payment['pieces'])==(
            round(payment['amount']*100))
    assert cb['total_cash_moved']==46.80 and cb['total_pieces']==14
    assert {p['denomination']:p['count'] for p in cb['combined_pieces']}=={
        '$20 bill':2,'$5 bill':1,'$1 bill':1,'quarter':2,
        'dime':2,'nickel':1,'penny':5}
    # Readout only: payments and totals do not move.
    assert result['payments']==[{'from':'Alex','to':'Niko','amount':26.56},
                                {'from':'Sam','to':'Niko','amount':20.24}]

def test_cash_breakdown_penny_exact_bill_and_nothing_owed():
    # A one cent payment is a single penny, and an exact twenty is a
    # single bill, with no smaller pieces invented.
    penny=split_bill({'people':['A','B'],'payer':'A','tax':0,'tip_percent':0,
      'items':[{'name':'x','price':20,'shared_by':['A']},
               {'name':'y','price':0.01,'shared_by':['B']}]})
    assert penny['cash_breakdown']['payments'][0]['pieces']==[
        {'denomination':'penny','count':1,'subtotal':0.01}]
    twenty=split_bill({'people':['A','B'],'payer':'A','tax':0,'tip_percent':0,
      'items':[{'name':'x','price':10,'shared_by':['A']},
               {'name':'y','price':20,'shared_by':['B']}]})
    assert twenty['cash_breakdown']['payments'][0]['pieces']==[
        {'denomination':'$20 bill','count':1,'subtotal':20.0}]
    assert twenty['cash_breakdown']['total_pieces']==1
    # When everyone already paid their exact share there is no cash
    # to move, and the breakdown says so instead of inventing pieces.
    settled=split_bill({'people':['A','B'],'tax':0,'tip_percent':0,
      'payments_made':{'A':10,'B':10},
      'items':[{'name':'x','price':10,'shared_by':['A']},
               {'name':'y','price':10,'shared_by':['B']}]})
    cb=settled['cash_breakdown']
    assert cb['payments']==[] and cb['combined_pieces']==[]
    assert cb['total_cash_moved']==0 and cb['total_pieces']==0

def test_sharing_concentration_default_check():
    # Solo items are the burger, pasta and salad. The fries (9.00)
    # and sodas (10.50) are shared three ways, so each person has
    # 6.50 of shared food. Sam has the smallest subtotal, so the
    # same 6.50 is the largest percent of it.
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko','tax':4.80,
      'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']},
               {'name':'Fries to share','price':9,'shared_by':['Niko','Alex','Sam']},
               {'name':'Sodas','price':3.50,'quantity':3,
                'shared_by':['Niko','Alex','Sam']}]})
    sh=result['sharing_concentration']
    assert [p['solo'] for p in sh['per_person']]==[16.50,18.0,13.0]
    assert [p['shared'] for p in sh['per_person']]==[6.50,6.50,6.50]
    assert [p['subtotal'] for p in sh['per_person']]==[23.0,24.50,19.50]
    assert [p['shared_percent_of_subtotal'] for p in sh['per_person']]==[28.3,26.5,33.3]
    assert all(p['reconciles'] for p in sh['per_person'])
    assert sh['solo_items_total']==47.50 and sh['shared_items_total']==19.50
    assert sh['shared_percent_of_items_total']==29.1
    assert sh['solo_item_count']==3 and sh['shared_item_count']==2
    assert sh['most_shared_dependent']=='Sam' and sh['most_shared_percent']==33.3
    # Readout only: the grand total is still items plus tax plus tip.
    assert result['summary']['grand_total']==83.86

def test_sharing_concentration_all_shared_all_solo_and_ghost():
    # Everything shared, with an odd cent: 10.00 split three ways is
    # 3.34, 3.33 and 3.33, all of it shared, and it still reconciles.
    shared=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':10,'shared_by':['A','B','C']}]})
    sh=shared['sharing_concentration']
    assert [p['shared'] for p in sh['per_person']]==[3.34,3.33,3.33]
    assert [p['solo'] for p in sh['per_person']]==[0,0,0]
    assert [p['shared_percent_of_subtotal'] for p in sh['per_person']]==[100.0,100.0,100.0]
    assert sh['shared_percent_of_items_total']==100.0
    assert sh['solo_item_count']==0 and sh['shared_item_count']==1
    # Nothing shared: every percent is zero, not an error.
    solo=split_bill({'people':['A','B'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':10,'shared_by':['A']},
               {'name':'y','price':30,'shared_by':['B']}]})
    sh=solo['sharing_concentration']
    assert [p['shared_percent_of_subtotal'] for p in sh['per_person']]==[0.0,0.0]
    assert sh['shared_items_total']==0 and sh['shared_percent_of_items_total']==0.0
    # A person sharing nothing has no subtotal to rate, so the
    # percent is None and they are never named most shared dependent.
    ghost=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':10,'shared_by':['A','B']}]})
    sh=ghost['sharing_concentration']
    assert sh['per_person'][2]['subtotal']==0
    assert sh['per_person'][2]['shared_percent_of_subtotal'] is None
    assert sh['most_shared_dependent'] in ('A','B')

def test_effective_tip_rate_default_and_discount_and_round_up():
    # Default check: 12.06 tip on 67.00 of food is exactly the 18
    # percent chosen, and each person pays 18 percent of their own
    # subtotal, so nobody is above or below the group rate.
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko',
      'tax':4.80,'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']},
               {'name':'Fries','price':9,'shared_by':['Niko','Alex','Sam']},
               {'name':'Sodas','price':3.50,'quantity':3,
                'shared_by':['Niko','Alex','Sam']}]})
    etr=result['effective_tip_rate']
    assert etr['group_effective_percent_of_food']==18.0
    assert [p['effective_percent'] for p in etr['per_person']]==[18.0,18.0,18.0]
    assert etr['at_group_rate']==['Niko','Alex','Sam']
    assert etr['above_group_rate']==[] and etr['below_group_rate']==[]
    assert etr['rate_spread_percentage_points']==0.0
    assert etr['total_deviation_cents']==0.0 and etr['reconciles'] is True
    # A discount shrinks the tip base: 20 percent chosen on 90 after
    # a 10 discount on 100 of food is 18.00 of tip, which is 18
    # percent of the gross food and 20 percent of the discounted base.
    discounted=split_bill({'people':['A','B'],'tax':0,'discount':10,
      'tip_percent':20,
      'items':[{'name':'x','price':75,'shared_by':['A']},
               {'name':'y','price':25,'shared_by':['B']}]})['effective_tip_rate']
    assert discounted['chosen_tip_percent']==20.0
    assert discounted['group_effective_percent_of_food']==18.0
    assert discounted['group_effective_percent_of_discounted_base']==20.0
    assert [p['tip'] for p in discounted['per_person']]==[13.50,4.50]
    # Rounding the tip up pushes the effective rate the other way:
    # 18 percent of 53 is 9.54, rounded up to 10, which is 18.87
    # percent of the food actually paid.
    rounded=split_bill({'people':['A','B'],'tax':0,'tip_percent':18,
      'tip_round_up_dollars':1,
      'items':[{'name':'x','price':53,'shared_by':['A','B']}]})
    assert rounded['effective_tip_rate']['group_effective_percent_of_food']==18.87
    assert rounded['summary']['tip']==10.0  # readout only, tip unchanged

def test_effective_tip_rate_odd_cents_and_ghost():
    # 67.00 shared three ways gives subtotals 22.34, 22.33 and
    # 22.33, and the 12.06 tip splits 4.02 each. A pays a hair
    # under the group rate and B and C a hair over, purely from
    # cent rounding: every deviation is under a cent and they add
    # up to zero exactly.
    result=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':18,
      'items':[{'name':'x','price':67,'shared_by':['A','B','C']}]})
    etr=result['effective_tip_rate']
    assert [p['effective_percent'] for p in etr['per_person']]==[17.99,18.0,18.0]
    assert [p['deviation_percentage_points'] for p in etr['per_person']]==[-0.005,0.003,0.003]
    assert [p['deviation_cents'] for p in etr['per_person']]==[-0.12,0.06,0.06]
    assert etr['below_group_rate']==['A'] and etr['above_group_rate']==['B','C']
    assert etr['highest_rate_person']=='B' and etr['lowest_rate_person']=='A'
    assert etr['rate_spread_percentage_points']==0.01
    assert etr['total_deviation_cents']==0.0 and etr['reconciles'] is True
    assert round(sum(p['tip'] for p in etr['per_person']),2)==12.06
    # A person sharing nothing has no food subtotal to rate, and a
    # discount covering the whole check leaves no discounted base.
    ghost=split_bill({'people':['A','B'],'tax':0,'tip_percent':20,
      'items':[{'name':'x','price':10,'shared_by':['A']}]})['effective_tip_rate']
    assert ghost['per_person'][1]['effective_percent'] is None
    assert ghost['per_person'][1]['position_vs_group_rate'] is None
    assert ghost['at_group_rate']==['A']
    free=split_bill({'people':['A','B'],'tax':0,'discount':10,
      'tip_percent':20,
      'items':[{'name':'x','price':10,'shared_by':['A','B']}]})['effective_tip_rate']
    assert free['group_effective_percent_of_food']==0.0
    assert free['group_effective_percent_of_discounted_base'] is None


def test_largest_item_burden_default_solo_item():
    # Default check: the Pasta at 18.00 is the largest item, solo
    # for Alex. Alex subtotal is 18 + 3 (fries) + 3.50 (sodas) =
    # 24.50, so the pasta is 73.5 percent of their food, and
    # 18 of 67.00 of food is 26.9 percent of the items total.
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko',
      'tax':4.80,'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']},
               {'name':'Fries','price':9,'shared_by':['Niko','Alex','Sam']},
               {'name':'Sodas','price':3.50,'quantity':3,
                'shared_by':['Niko','Alex','Sam']}]})
    lib=result['largest_item_burden']
    assert lib['item_name']=='Pasta' and lib['item_total']==18.0
    assert lib['is_solo'] is True and lib['sharer_count']==1
    assert lib['percent_of_items_total']==26.9
    assert [p['burden'] for p in lib['per_person']]==[0,18.0,0]
    assert lib['per_person'][1]['percent_of_item']==100.0
    assert lib['per_person'][1]['percent_of_own_subtotal']==73.5
    assert lib['heaviest_burden_person']=='Alex'
    assert lib['heaviest_relative_person']=='Alex'
    assert lib['heaviest_relative_percent']==73.5
    assert lib['reconciles'] is True
    # Readout only: owed totals are the plain split.
    assert round(sum(p['total'] for p in result['people']),2)==83.86

def test_largest_item_burden_shared_and_odd_cents():
    # A 30.00 platter shared by A and B plus a 10.00 solo item
    # for A: burdens are 15.00 each, but that is 60 percent of
    # A subtotal of 25 and all of B subtotal of 15, so B carries
    # the heaviest relative burden while cents tie.
    result=split_bill({'people':['A','B'],'tax':0,'tip_percent':0,
      'items':[{'name':'Platter','price':30,'shared_by':['A','B']},
               {'name':'Side','price':10,'shared_by':['A']}]})
    lib=result['largest_item_burden']
    assert lib['item_name']=='Platter' and lib['is_solo'] is False
    assert lib['percent_of_items_total']==75.0
    assert [p['burden'] for p in lib['per_person']]==[15.0,15.0]
    assert [p['percent_of_own_subtotal'] for p in lib['per_person']]==[60.0,100.0]
    assert lib['heaviest_relative_person']=='B'
    assert lib['reconciles'] is True
    # Odd cents split exactly: 10.01 shared three ways burdens
    # 3.34, 3.34 and 3.33, adding back up to the item total.
    odd=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':10.01,'shared_by':['A','B','C']}]})
    lib=odd['largest_item_burden']
    assert [p['burden'] for p in lib['per_person']]==[3.34,3.34,3.33]
    assert round(sum(p['burden'] for p in lib['per_person']),2)==10.01
    assert lib['reconciles'] is True
    # Quantity counts toward the item total, and a person sharing
    # nothing has no subtotal to rate and never carries burden.
    qty=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':0,
      'items':[{'name':'Sodas','price':3.50,'quantity':4,
                'shared_by':['A','B']},
               {'name':'Soup','price':12,'shared_by':['A']}]})
    lib=qty['largest_item_burden']
    assert lib['item_name']=='Sodas' and lib['item_total']==14.0
    assert lib['quantity']==4
    assert lib['per_person'][2]['burden']==0
    assert lib['per_person'][2]['shares_item'] is False
    assert lib['per_person'][2]['percent_of_own_subtotal'] is None

def test_rounding_cent_audit_default_check():
    # Default check: items and tip split cleanly, only the tax
    # allocation rounds. Alex saves 0.52 cents against the exact
    # fractional share, Sam pays 0.3 cents extra, and the nets add
    # up to zero while charged totals stay the plain split.
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko',
      'tax':4.80,'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']},
               {'name':'Fries','price':9,'shared_by':['Niko','Alex','Sam']},
               {'name':'Sodas','price':3.50,'quantity':3,
                'shared_by':['Niko','Alex','Sam']}]})
    audit=result['rounding_cent_audit']
    assert [p['net_rounding_cents'] for p in audit['per_person']]==[0.22,-0.52,0.3]
    assert [p['tax_rounding_cents'] for p in audit['per_person']]==[0.22,-0.52,0.3]
    assert audit['most_extra_person']=='Sam' and audit['most_extra_cents']==0.3
    assert audit['most_saved_person']=='Alex' and audit['most_saved_cents']==-0.52
    assert audit['spread_cents']==0.82 and audit['total_net_cents']==0.0
    assert audit['reconciles'] is True
    assert [p['charged_total'] for p in audit['per_person']]==[28.79,30.66,24.41]
    assert round(sum(p['total'] for p in result['people']),2)==83.86

def test_rounding_cent_audit_odd_cents_and_discount_sign():
    # A 10.01 item split three ways: exact share is 3.3367 each,
    # A and B pay 0.33 cents extra, C saves 0.67 cents.
    odd=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':0,
      'items':[{'name':'x','price':10.01,'shared_by':['A','B','C']}]})
    audit=odd['rounding_cent_audit']
    assert [p['item_rounding_cents'] for p in audit['per_person']]==[0.33,0.33,-0.67]
    assert [p['exact_total'] for p in audit['per_person']]==[3.3367,3.3367,3.3367]
    assert audit['spread_cents']==1.0 and audit['total_net_cents']==0.0
    assert audit['per_person'][2]['position']=='saves'
    # A 1 cent discount split evenly lands on A, so A saves half a
    # cent against the exact share and B pays half a cent extra.
    # The discount sign must flip, because a bigger discount share
    # is a saving, not a cost.
    disc=split_bill({'people':['A','B'],'tax':0,'tip_percent':0,
      'discount':0.01,
      'items':[{'name':'x','price':10,'shared_by':['A']},
               {'name':'y','price':10,'shared_by':['B']}]})
    audit=disc['rounding_cent_audit']
    assert [p['discount_rounding_cents'] for p in audit['per_person']]==[-0.5,0.5]
    assert [p['charged_total'] for p in audit['per_person']]==[9.99,10.0]
    assert audit['total_net_cents']==0.0 and audit['reconciles'] is True

def test_all_in_item_costs_default_check():
    # Default check: 67.00 of food, 4.80 tax, 18 percent tip, grand
    # total 83.86. The markup over menu prices is 25.2 percent, so
    # the 9 dollar fries really cost the table 11.27 all in and the
    # 18 dollar pasta 22.53. All in item costs add back up to the
    # grand total in exact cents.
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko',
      'tax':4.80,'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']},
               {'name':'Fries to share','price':9,
                'shared_by':['Niko','Alex','Sam']},
               {'name':'Sodas','price':3.50,'quantity':3,
                'shared_by':['Niko','Alex','Sam']}]})
    aic=result['all_in_item_costs']
    assert aic['overall_markup_percent']==25.2
    assert aic['markup_per_food_dollar']==0.2516
    assert [r['all_in_total'] for r in aic['items']]==[
        20.65,22.53,16.27,11.27,13.14]
    assert round(sum(r['all_in_total'] for r in aic['items']),2)==83.86
    assert aic['reconciles'] is True
    assert aic['priciest_item_name']=='Pasta'
    assert aic['priciest_item_all_in_total']==22.53
    fries=aic['items'][3]
    assert fries['markup_amount']==2.27 and fries['markup_percent']==25.2
    assert [s['all_in_share'] for s in fries['per_sharer']]==[3.76,3.76,3.75]
    assert all(r['reconciles'] for r in aic['items'])
    # Shares owed never change because of the readout.
    assert [p['total'] for p in result['people']]==[28.79,30.66,24.41]

def test_all_in_item_costs_discount_odd_cents_and_zero_item():
    # A discount bigger than tax, tip and surcharge combined pulls
    # the markup negative: 25.55 of food settles at 25.38 all in.
    # Odd cents still reconcile exactly, and a zero priced item
    # gets no all in cost and no markup percent.
    result=split_bill({'people':['A','B','C'],'tax':1.01,'tip_percent':15,
      'discount':5,'card_surcharge_percent':3,
      'items':[{'name':'x','price':10.01,'shared_by':['A','B','C']},
               {'name':'y','price':0,'shared_by':['A']},
               {'name':'z','price':7.77,'quantity':2,
                'shared_by':['B','C']}]})
    aic=result['all_in_item_costs']
    assert result['summary']['grand_total']==25.38
    assert aic['overall_markup_percent']==-0.7
    assert [r['all_in_total'] for r in aic['items']]==[9.94,0.0,15.44]
    assert round(sum(r['all_in_total'] for r in aic['items']),2)==25.38
    assert aic['reconciles'] is True
    assert aic['items'][1]['markup_percent'] is None
    assert [s['all_in_share'] for s in aic['items'][0]['per_sharer']]==[
        3.32,3.31,3.31]
    assert aic['priciest_item_name']=='z'
    assert 'never changes what anyone owes' in aic['note']

def test_shared_split_comparison_default_check():
    # Default check: shared fries and sodas total 19.50, split 6.50
    # each evenly. In proportion to solo subtotals (16.50, 18.00,
    # 13.00) the shared amounts become 6.78, 7.39 and 5.33, and with
    # tax and tip reallocated on the new subtotals the totals move to
    # 29.14, 31.78 and 22.94 against the same 83.86 grand total.
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko',
      'tax':4.80,'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']},
               {'name':'Fries to share','price':9,
                'shared_by':['Niko','Alex','Sam']},
               {'name':'Sodas','price':3.50,'quantity':3,
                'shared_by':['Niko','Alex','Sam']}]})
    ssc=result['shared_split_comparison']
    assert ssc['shared_items_total']==19.50
    assert [p['shared_even'] for p in ssc['per_person']]==[6.50,6.50,6.50]
    assert [p['shared_proportional'] for p in ssc['per_person']]==[
        6.78,7.39,5.33]
    assert [p['subtotal_proportional'] for p in ssc['per_person']]==[
        23.28,25.39,18.33]
    assert [p['total_proportional'] for p in ssc['per_person']]==[
        29.14,31.78,22.94]
    assert [p['delta_proportional_minus_even']
            for p in ssc['per_person']]==[0.35,1.12,-1.47]
    assert round(sum(p['total_proportional']
                     for p in ssc['per_person']),2)==83.86
    assert round(sum(p['delta_proportional_minus_even']
                     for p in ssc['per_person']),2)==0
    assert ssc['biggest_mover']=='Sam' and ssc['biggest_move']==-1.47
    assert ssc['zero_solo_sharers']==[] and ssc['reconciles'] is True
    # Shares owed never change because of the readout.
    assert [p['total'] for p in result['people']]==[28.79,30.66,24.41]

def test_shared_split_comparison_zero_solo_and_fallback():
    # A sharer with no solo item pays nothing for shared items under
    # the proportional method, and that is named, not hidden.
    result=split_bill({'people':['A','B','C'],'tax':0,'tip_percent':0,
      'items':[{'name':'Steak','price':40,'shared_by':['A']},
               {'name':'Platter','price':30,'shared_by':['A','B','C']}]})
    ssc=result['shared_split_comparison']
    assert [p['total_proportional'] for p in ssc['per_person']]==[
        70.0,0.0,0.0]
    assert ssc['zero_solo_sharers']==['B','C']
    assert ssc['reconciles'] is True
    assert [p['total'] for p in result['people']]==[50.0,10.0,10.0]
    # Nobody ordered solo, so the proportional split falls back to
    # the even split in exact cents, discount and surcharge included.
    fallback=split_bill({'people':['A','B'],'tax':1.01,'tip_percent':10,
      'discount':1,'card_surcharge_percent':3,
      'items':[{'name':'x','price':10.01,'shared_by':['A','B']}]})
    fb=fallback['shared_split_comparison']
    assert [p['shared_proportional'] for p in fb['per_person']]==[
        5.01,5.0]
    assert [p['delta_proportional_minus_even']
            for p in fb['per_person']]==[0.0,0.0]
    assert fb['reconciles'] is True
    assert 'never changes what anyone owes' in fb['note']
