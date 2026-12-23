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
