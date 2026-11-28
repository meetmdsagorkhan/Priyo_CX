import pytest
from priyo_bridge.delivery import email_delivery


def article(**extra):
    return {'type':'email','sender':'Agent','internal':False,**extra}


@pytest.mark.parametrize('native,wanted',[('success','transport_accepted'),('fail','attempt_failed'),('delivered','unconfirmed'),(None,'unconfirmed')])
def test_native_attempt_is_not_a_recipient_delivery_receipt(native,wanted):
    value=email_delivery(article(preferences={'delivery_status':native,'delivery_status_message':'secret smtp diagnostics','delivery_retry':2,'delivery_status_date':'2026-11-28T12:00:00+06:00'}))
    assert value=={'status':wanted,'attempts':2,'updated_at':'2026-11-28T12:00:00+06:00'}
    assert 'secret' not in str(value)


@pytest.mark.parametrize('extra',[{'sender':'Customer'},{'internal':True},{'internal':None},{'type':'note'},{'type':'whatsapp message'}])
def test_only_public_outgoing_email_has_an_attempt_status(extra):
    assert email_delivery(article(**extra)) is None


@pytest.mark.parametrize('preferences',[None,[],{},'success',{'delivery_retry':True,'delivery_status_date':'2026-11-28'},{'delivery_retry':-1,'delivery_status_date':'not a date'}])
def test_missing_or_invalid_native_metadata_never_establishes_delivery(preferences):
    assert email_delivery(article(preferences=preferences))=={'status':'unconfirmed','attempts':None,'updated_at':None}
