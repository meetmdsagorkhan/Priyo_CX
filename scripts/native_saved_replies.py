"""Saved-reply qualification inside the caller's disposable native stack only."""
def qualify(native, workspace, ticket, customer):
    prefix=f"/cx/desk/tickets/{ticket['id']}/saved-replies"
    reply=native.request('POST','/api/v1/text_modules',{
        'name':'Priyo synthetic saved reply','keywords':'priyo-fixture','active':True,'group_ids':[1],
        'content':'<p>Hello #{ticket.customer.firstname},</p><p>Case #{ticket.number}<br>নমুনা উত্তর</p>',
    })
    listed=workspace.get(prefix+'?q=priyo-fixture')
    assert listed.status_code==200, f'Native saved reply list failed: {listed.status_code} {listed.text}'
    assert any(row['id']==reply['id'] for row in listed.json()['items']), 'Saved reply absent from native search.'
    rendered=workspace.get(prefix+'/'+str(reply['id']))
    assert rendered.status_code==200, f'Native saved reply rendering failed: {rendered.status_code} {rendered.text}'
    text=rendered.json()
    assert text['insertable'] and f"Hello {customer['firstname']}," in text['body']
    assert f"Case {ticket['number']}\nনমুনা উত্তর" in text['body']
    # Revoke while the agent could still be holding a search result or preview.
    native.request('PUT','/api/v1/text_modules/'+str(reply['id']),{'active':False})
    assert workspace.get(prefix+'/'+str(reply['id'])).status_code==404
    native.request('PUT','/api/v1/text_modules/'+str(reply['id']),{'active':True,'content':'#{config.secret}'})
    blocked=workspace.get(prefix+'/'+str(reply['id']))
    assert blocked.status_code==200 and not blocked.json()['insertable']
    print('PASS: ordinary native agent saved reply search/rendering, Bengali/line breaks, inactive revocation and unsupported placeholder guard.',flush=True)
