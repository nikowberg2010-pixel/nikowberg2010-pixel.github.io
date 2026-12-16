from app import split_bill
def test_split_adds_up_exactly():
    result=split_bill({'people':['Niko','Alex','Sam'],'payer':'Niko','tax':4.80,'tip_percent':18,
      'items':[{'name':'Burger','price':16.50,'shared_by':['Niko']},
               {'name':'Fries','price':9,'shared_by':['Niko','Alex','Sam']},
               {'name':'Pasta','price':18,'shared_by':['Alex']},
               {'name':'Salad','price':13,'shared_by':['Sam']}]})
    assert round(sum(p['total'] for p in result['people']),2)==result['summary']['grand_total']
    assert round(sum(p['amount'] for p in result['payments']),2)==round(result['summary']['grand_total']-result['people'][0]['total'],2)
