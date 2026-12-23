"""One customer across channels on Priyo's own core: WhatsApp phone matching, customer merge, ticket merge."""
import uuid

from sqlalchemy import select

from priyo_bridge.core import config
from priyo_bridge.core.contacts import customer_by_phone, phone_digits
from priyo_bridge.core.models import CoreChannelContact, CoreCredential, CoreTicket, CoreTicketEvent, CoreUser
from priyo_bridge.db import WorkspaceRecord

from test_core_accounts import WRITE, _fresh_rate_limit, core  # noqa: F401  (fixtures)
from test_core_channels import _connect, _signed, _wa_message, desk  # noqa: F401  (fixture)


def _customer(client, first, email, phone='', mobile=''):
    body = {'request_id': str(uuid.uuid4()), 'firstname': first, 'lastname': 'Test', 'email': email, 'phone': phone}
    response = client.post('/cx/desk/customers', json=body, headers=WRITE)
    assert response.status_code == 200, response.text
    return response.json()['customer']['id']


def _ticket(client, customer_id, title):
    response = client.post('/cx/desk/tickets', json={'request_id': str(uuid.uuid4()), 'title': title, 'body': 'Called in.',
                                                     'group_id': 1, 'customer_id': customer_id, 'kind': 'note',
                                                     'attachments': []}, headers=WRITE)
    assert response.status_code == 200, response.text
    return response.json()['ticket']['id']


def _merge(client, source, into, request_id=None):
    return client.post(f'/cx/desk/customers/{source}/merge', json={'into': into, 'request_id': request_id or str(uuid.uuid4())},
                       headers=WRITE)


def test_phone_digits_agree_across_ways_of_writing_a_number():
    assert phone_digits('+880 1712-345678') == phone_digits('00880 1712 345678') == '8801712345678'
    assert phone_digits('01712345678', '880') == '8801712345678'
    assert phone_digits('01712345678') == '01712345678' and phone_digits('12345') == ''


def test_whatsapp_sender_joins_the_one_customer_with_that_number(desk):
    client, sessions, _, _ = desk
    known = _customer(client, 'Karim', 'karim@example.invalid', phone='01711000000')
    with sessions() as db:
        assert customer_by_phone(db, '8801711000000') is None  # no country code set: 017… is not 88017…
        config.put(db, 'contacts_country_code', '880')
        db.commit()
        assert customer_by_phone(db, '+8801711000000').id == known
    account = _connect(client)
    assert _signed(client, account, _wa_message()).status_code == 200
    with sessions() as db:
        ticket = db.scalar(select(CoreTicket))
        assert ticket.customer_id == known
        assert db.scalar(select(CoreChannelContact)).user_id == known
        assert db.scalar(select(CoreUser).where(CoreUser.mobile == '+8801711000000')) is None  # nobody new was made


def test_two_customers_with_the_number_or_matching_off_make_a_new_customer(desk):
    client, sessions, _, _ = desk
    first = _customer(client, 'Karim', 'k1@example.invalid', phone='+8801711000000')
    second = _customer(client, 'Kamal', 'k2@example.invalid', phone='8801711000000')
    account = _connect(client)
    _signed(client, account, _wa_message())
    with sessions() as db:
        assert db.scalar(select(CoreTicket)).customer_id not in (first, second)
        config.put(db, 'contacts_match_phone', False)
        db.commit()
        assert customer_by_phone(db, '8801711000000') is None


def test_merge_moves_tickets_identities_and_records_and_keeps_privacy_choices(desk):
    client, sessions, _, _ = desk
    kept = _customer(client, 'Amina', 'amina@example.invalid')
    merged = _customer(client, 'Amina', 'amina.old@example.invalid', phone='+8801712000000')
    old_ticket = _ticket(client, merged, 'Card blocked')
    # privacy: the merged customer said no to email updates; the kept customer said yes
    from priyo_bridge.consent import _consent_id
    with sessions() as db:
        for cid, email_ok in ((merged, False), (kept, True)):
            db.merge(WorkspaceRecord(id=_consent_id(cid), kind='customer_consent', group_id=1, ticket_id=cid,
                                     author_id=1, data={'email_updates': email_ok, 'whatsapp_updates': True, 'sms_updates': False,
                                           'proactive_campaigns': False, 'suppression_reason': 'asked' if not email_ok else ''}))
        db.commit()
    assert client.post(f'/cx/desk/customers/{merged}/follow', json={}, headers=WRITE).status_code == 200
    request_id = str(uuid.uuid4())
    response = _merge(client, merged, kept, request_id)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['tickets_moved'] == 1 and 'phone' in body['fields_filled'] and body['records']['follows'] == 1
    assert body['records']['consent'] == 'stricter_kept'
    assert _merge(client, merged, kept, request_id).json()['duplicate'] is True
    with sessions() as db:
        assert db.get(CoreTicket, old_ticket).customer_id == kept
        event = db.scalar(select(CoreTicketEvent).where(CoreTicketEvent.ticket_id == old_ticket, CoreTicketEvent.field == 'customer_id'))
        assert (event.old_value, event.new_value) == (str(merged), str(kept))
        old, new = db.get(CoreUser, merged), db.get(CoreUser, kept)
        assert old.active is False and old.extra['merged_into'] == kept and new.extra['merged_from'] == [merged]
        assert new.phone == '+8801712000000' and new.extra['other_emails'] == ['amina.old@example.invalid']
        consent = db.get(WorkspaceRecord, _consent_id(kept)).data
        assert consent['email_updates'] is False and consent['whatsapp_updates'] is True  # stricter wins
    # a second merge of the same customer is refused; so is merging staff
    assert _merge(client, merged, kept).status_code == 409
    assert _merge(client, kept, 1).status_code in (404, 422)


def test_mail_from_a_merged_address_files_under_the_kept_customer(desk):
    client, sessions, _, _ = desk
    from priyo_bridge.core.mail import _customer as mail_customer
    kept = _customer(client, 'Amina', 'amina@example.invalid')
    merged = _customer(client, 'Amina', 'old@example.invalid')
    assert _merge(client, merged, kept).status_code == 200
    with sessions() as db:
        assert mail_customer(db, 'old@example.invalid', 'Amina').id == kept


def test_merged_customer_sign_in_moves_only_when_the_kept_one_has_none(desk):
    client, sessions, _, _ = desk
    kept = _customer(client, 'Nabil', 'nabil.kept@example.invalid')
    merged = _customer(client, 'Nabil', 'nabil@example.invalid')
    with sessions() as db:
        db.get(CoreUser, kept).email = None  # e.g. made from a messenger
        db.add(CoreCredential(user_id=merged, password_hash='argon2-test-hash'))
        db.commit()
    assert _merge(client, merged, kept).json()['sign_in_moved'] is True
    with sessions() as db:
        assert db.get(CoreUser, kept).email == 'nabil@example.invalid' and db.get(CoreUser, merged).email is None
        assert db.get(CoreCredential, kept).password_hash == 'argon2-test-hash' and db.get(CoreCredential, merged) is None


def test_ticket_merge_works_on_the_local_core(desk):
    client, sessions, _, _ = desk
    customer = _customer(client, 'Amina', 'amina@example.invalid')
    survivor, duplicate = _ticket(client, customer, 'Card blocked'), _ticket(client, customer, 'Card blocked again')
    response = client.post(f'/cx/desk/tickets/{survivor}/merge', json={'target_ticket_id': duplicate, 'request_id': str(uuid.uuid4())},
                           headers=WRITE)
    assert response.status_code == 200, response.text
    with sessions() as db:
        assert db.get(CoreTicket, duplicate).state == 'merged' and db.get(CoreTicket, survivor).state != 'merged'
        assert db.scalar(select(CoreTicketEvent).where(CoreTicketEvent.ticket_id == duplicate, CoreTicketEvent.action == 'merged')).new_value == str(survivor)
    # a plain update still cannot set the merged state
    again = client.post(f'/cx/desk/tickets/{survivor}/merge', json={'target_ticket_id': duplicate, 'request_id': str(uuid.uuid4())},
                        headers=WRITE)
    assert again.status_code in (403, 404, 409, 422)


def test_possible_duplicates_by_phone_email_variant_and_full_name(desk):
    client, sessions, _, _ = desk
    from test_core_events import _agent
    rina = _customer(client, 'Rina', 'rina.akter@example.com', phone='+880 1711-000111')
    same_name = _customer(client, 'Rina', 'rina@other.example')
    same_mail = _customer(client, 'Karim', 'rinaakter+shop@example.com')
    same_phone = _customer(client, 'Nabil', 'nabil@example.org', phone='00880 1711 000111')
    _customer(client, 'Someone', 'someone@example.com')
    _agent(client, sessions, email='rina.staff@priyo.example', name='Rina Test')  # staff never suggested
    _ticket(client, same_phone, 'Old order')
    found = client.get(f'/cx/desk/customers/{rina}/duplicates')
    assert found.status_code == 200, found.text
    by_id = {item['id']: item for item in found.json()['items']}
    assert set(by_id) == {same_name, same_mail, same_phone}
    assert by_id[same_name]['reasons'] == ['name'] and by_id[same_mail]['reasons'] == ['email']
    assert by_id[same_phone]['reasons'] == ['phone'] and by_id[same_phone]['tickets'] == 1
    assert client.get(f'/cx/desk/customers/{same_mail}/duplicates').json()['items'][0]['id'] == rina
    _merge(client, same_name, rina)
    assert same_name not in {i['id'] for i in client.get(f'/cx/desk/customers/{rina}/duplicates').json()['items']}
