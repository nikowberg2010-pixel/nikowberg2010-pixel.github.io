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
