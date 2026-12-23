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
