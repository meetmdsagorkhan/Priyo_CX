"""Gap-fix round (retest R-2/R-4/R-6): binned-bulk copy names the bin,
422 copy leaks no validator internals, reliability does not cry wolf
about the worker heartbeat while the in-process tick runs."""
from test_core_accounts import WRITE, core  # noqa: F401  (fixture)
from test_core_tickets import _new_ticket, desk  # noqa: F401  (fixture)


def test_bulk_with_binned_ticket_names_the_recycle_bin(desk):
    client, portal, sessions, customer_id = desk
    valid = _new_ticket(client, customer_id, title='Valid')
    victim = _new_ticket(client, customer_id, title='Binned')
    assert client.post(f"/cx/desk/tickets/{victim['id']}/delete",
                       headers=WRITE, json={}).status_code == 200
    response = client.post('/cx/desk/tickets/bulk', headers=WRITE,
                           json={'ticket_ids': [valid['id'], victim['id']],
                                 'priority_id': 3})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['updated'] == [] and body['all_or_nothing'] is True, body
    details = {f['ticket_id']: f['detail'] for f in body['failed']}
    assert 'recycle bin' in details[victim['id']], details
    assert 'do not have access' not in details[victim['id']], details


def test_validation_422_leaks_no_value_error_or_regex(desk):
    client, portal, sessions, customer_id = desk
    bad_scope = client.post('/cx/desk/me/api-tokens', headers=WRITE,
                            json={'name': 'Bad scope', 'scopes': ['everything']})
    assert bad_scope.status_code == 422, bad_scope.text
    assert 'Value error' not in bad_scope.text, bad_scope.text
    assert 'Choose at least one scope' in bad_scope.text, bad_scope.text

    bad_density = client.put('/cx/desk/setup/personal/workstation',
                             headers=WRITE, json={'group_id': 1, 'list_density': 'roomy'})
    assert bad_density.status_code == 422, bad_density.text
    assert 'should match pattern' not in bad_density.text, bad_density.text
    assert 'comfortable|compact' not in bad_density.text, bad_density.text
    assert 'Choose a valid value' in bad_density.text, bad_density.text


def test_reliability_no_heartbeat_false_positive_while_tick_runs(desk):
    client, portal, sessions, customer_id = desk
    task = getattr(client.app.state, 'sla_sweep_task', None)
    body = client.get('/cx/desk/admin/reliability').json()
    if task is not None and not task.done():
        assert body['worker']['status'] == 'in-process', body['worker']
        assert not any('heartbeat' in alert.lower()
                       for alert in body['alerts']), body['alerts']
    else:
        # No in-process tick in this harness: the alert path stays honest.
        assert body['worker']['status'] in ('unknown', 'stale', 'ok'), body['worker']
