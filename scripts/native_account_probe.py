"""Disposable self-service account qualification using the local test mailbox."""
import re
import time

import httpx

MAILPIT_IMAGE = 'axllent/mailpit:v1.27.8@sha256:6abc8e633df15eaf785cfcf38bae48e66f64beecdc03121e249d0f9ec15f0707'


def qualify_accounts(base, mailbox_url, run, workspace, password):
    email = 'self-service@priyo-test.invalid'

    def rails(code):
        run('exec', '-T', 'rails', 'bundle', 'exec', 'rails', 'runner', code)

    # Only the project-local SMTP sink receives notifications in this test.
    rails("""
channel = Channel.find_or_initialize_by(area: 'Email::Notification', active: true)
channel.options = {outbound: {adapter: 'smtp', options: {host: 'mail', port: 1025, ssl: false}}}
channel.save!
Setting.set('notification_sender', 'Priyo Test <support@priyo-test.invalid>')
Setting.set('user_create_account', true)
Setting.set('user_lost_password', true)
""")

    def submit(client, endpoint, payload):
        csrf = client.get('/api/v1/signshow').headers['csrf-token']
        return client.post('/api/v1/' + endpoint, headers={'X-CSRF-Token': csrf}, json=payload)

    def token_from_mail(mailbox, route):
        rails("""
Delayed::Job.where("handler LIKE ?", "%NotificationMailerJob%").find_each do |job|
  job.invoke_job
  job.destroy!
end
""")
        for _ in range(20):
            response = mailbox.get('/api/v1/messages')
            response.raise_for_status()
            for row in response.json()['messages']:
                if not any(recipient['Address'] == email for recipient in row['To']):
                    continue
                message = mailbox.get('/api/v1/message/' + row['ID'])
                message.raise_for_status()
                data = message.json()
                match = re.search(r'/#' + route + r'/([A-Za-z0-9_-]+)', data.get('Text', '') + data.get('HTML', ''))
                if match:
                    return match[1]
            time.sleep(0.5)
        raise AssertionError('Synthetic account notification was not received by the local mailbox.')

    headers = {'X-Browser-Fingerprint': 'priyo-synthetic-registration'}
    with httpx.Client(base_url=base, timeout=45, trust_env=False, headers=headers) as guest, httpx.Client(base_url=mailbox_url, timeout=5, trust_env=False) as mailbox:
        assert workspace.get('/cx/portal/account-options').json() == {'registration': True, 'password_reset': True}
        credentials = {'username': email, 'password': password}
        signup = submit(guest, 'users', {'signup': True, 'firstname': 'Synthetic', 'lastname': 'Self-service', 'email': email, 'password': password})
        assert signup.status_code == 201, f'Native registration failed with HTTP {signup.status_code}.'
        assert submit(guest, 'signin', credentials).status_code != 201, 'Unverified account signed in.'
        signup_token = token_from_mail(mailbox, 'email_verify')
        verified = submit(guest, 'users/email_verify', {'token': signup_token})
        assert verified.status_code == 200 and verified.json().get('message') == 'ok'
        assert submit(guest, 'signin', credentials).status_code == 201
        workspace.cookies.update(dict(guest.cookies))
        assert workspace.get('/cx/portal/me').status_code == 200
        assert workspace.get('/cx/me').status_code == 403
        assert workspace.get('/cx/portal/tickets').json() == {'items': [], 'next_page': None}

        guest.cookies.clear()
        workspace.cookies.clear()
        known = submit(guest, 'users/password_reset', {'username': email})
        unknown = submit(guest, 'users/password_reset', {'username': 'unknown@priyo-test.invalid'})
        assert known.status_code == unknown.status_code == 200 and known.json() == unknown.json() == {'message': 'ok'}
        reset_token = token_from_mail(mailbox, 'password_reset_verify')
        new_password = password + 'B7!'
        changed = submit(guest, 'users/password_reset_verify', {'token': reset_token, 'password': new_password})
        assert changed.status_code == 200 and changed.json().get('message') == 'ok'
        reused = submit(guest, 'users/password_reset_verify', {'token': reset_token, 'password': password})
        assert reused.status_code == 200 and reused.json().get('message') == 'failed'
        guest.cookies.clear()
        assert submit(guest, 'signin', credentials).status_code != 201, 'Previous password still worked.'
        assert submit(guest, 'signin', credentials | {'password': new_password}).status_code == 201
        workspace.cookies.update(dict(guest.cookies))
        assert workspace.get('/cx/portal/me').status_code == 200

    workspace.cookies.clear()
    rails("Setting.set('user_create_account', false); Setting.set('user_lost_password', false)")
    # A separate native web process may hold the previous settings for 15 seconds.
    disabled = {'registration': False, 'password_reset': False}
    for _ in range(45):
        options = workspace.get('/cx/portal/account-options').json()
        if options == disabled:
            break
        time.sleep(0.5)
    else:
        raise AssertionError(f'Account options did not reflect disabled native settings: {options}')
    print('PASS: customer registration, local verification/reset email, one-use reset, customer access and disabled account options.', flush=True)
