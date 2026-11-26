import os
from flask import Flask, render_template, request, jsonify, session, redirect
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Dial, Client as TwimlClient
from twilio.jwt.access_token import AccessToken
from twilio.jwt.access_token.grants import VoiceGrant
from pyngrok import ngrok

app = Flask(__name__)
app.secret_key = os.urandom(24)

PUBLIC_NGROK_URL = None
CLIENT_IDENTITY = 'browser_user'
LAST_CALLER_ID = None


def get_twilio_client():
    """Helper to get Twilio client from session credentials."""
    if 'account_sid' in session and 'auth_token' in session:
        kwargs = {}
        if session.get('region'):
            kwargs['region'] = session.get('region')
        if session.get('edge'):
            kwargs['edge'] = session.get('edge')
        return Client(session['account_sid'], session['auth_token'], **kwargs)
    return None


def get_base_url():
    """
    Returns the public base URL, prioritizing the active request host if accessed via ngrok.
    Guarantees HTTPS for ngrok domains so Twilio webhooks work smoothly.
    """
    global PUBLIC_NGROK_URL

    # 1. If accessed via ngrok in browser, request.host is the live, working tunnel!
    try:
        if request and hasattr(request, 'host') and request.host and 'ngrok' in request.host:
            return f"https://{request.host}/"
    except Exception:
        pass

    # 2. If pyngrok tunnel is active in memory
    if PUBLIC_NGROK_URL:
        url = PUBLIC_NGROK_URL
        if not url.endswith('/'):
            url += '/'
        return url

    # 3. Discover from running ngrok tunnels
    try:
        tunnels = ngrok.get_tunnels()
        for t in tunnels:
            if t.proto == 'https':
                PUBLIC_NGROK_URL = t.public_url
                break
        if not PUBLIC_NGROK_URL and tunnels:
            PUBLIC_NGROK_URL = tunnels[0].public_url
    except Exception:
        pass

    if PUBLIC_NGROK_URL:
        url = PUBLIC_NGROK_URL
        if not url.endswith('/'):
            url += '/'
        return url

    try:
        if request and hasattr(request, 'host_url'):
            url = request.host_url
            if 'ngrok' in url and url.startswith('http://'):
                url = 'https://' + url[len('http://'):]
            if not url.endswith('/'):
                url += '/'
            return url
    except Exception:
        pass

    return "http://localhost:5000/"


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/status', methods=['GET'])
def get_status():
    """Returns application status, public ngrok URL, and webhook URLs."""
    base_url = get_base_url()
    return jsonify({
        'status': 'online',
        'publicUrl': base_url.rstrip('/'),
        'inboundWebhookUrl': f"{base_url}voice/inbound",
        'voiceWebhookUrl': f"{base_url}voice",
        'isLoggedIn': bool('account_sid' in session and 'auth_token' in session)
    })


@app.route('/api/numbers', methods=['GET'])
def get_numbers():
    """Returns incoming phone numbers and their inbound configuration status."""
    client = get_twilio_client()
    if not client:
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        base_url = get_base_url()
        inbound_target_url = f"{base_url}voice/inbound"

        numbers = client.incoming_phone_numbers.list(limit=50)
        formatted_numbers = []
        for n in numbers:
            voice_url = n.voice_url or ''
            is_configured = False
            if voice_url:
                clean_target = inbound_target_url.rstrip('/')
                clean_voice = voice_url.rstrip('/')
                if clean_voice == clean_target or clean_voice.endswith('/voice/inbound'):
                    is_configured = True

            formatted_numbers.append({
                'sid': n.sid,
                'phoneNumber': n.phone_number,
                'friendlyName': n.friendly_name,
                'voiceUrl': voice_url,
                'voiceMethod': n.voice_method,
                'isInboundConfigured': is_configured
            })

        if formatted_numbers:
            global LAST_CALLER_ID
            LAST_CALLER_ID = formatted_numbers[0]['phoneNumber']

        return jsonify({
            'numbers': formatted_numbers,
            'publicUrl': base_url.rstrip('/'),
            'inboundWebhookUrl': inbound_target_url
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/login', methods=['POST'])
def login():
    """Validates Twilio credentials and starts a session."""
    data = request.json or {}
    sid = data.get('sid')
    token = data.get('token')
    region = data.get('region')
    edge = data.get('edge')

    if not sid or not token:
        return jsonify({'error': 'Missing credentials'}), 400

    try:
        kwargs = {}
        if region: kwargs['region'] = region
        if edge: kwargs['edge'] = edge
        client = Client(sid, token, **kwargs)
        account = client.api.accounts(sid).fetch()

        if account.status == 'suspended':
            return jsonify({'error': 'Account is suspended'}), 401

        new_key = client.new_keys.create(friendly_name='TwilioSoftphone Session')

        session['account_sid'] = sid
        session['auth_token'] = token
        session['api_key_sid'] = new_key.sid
        session['api_key_secret'] = new_key.secret
        session['region'] = region
        session['edge'] = edge

        base_url = get_base_url()
        inbound_target_url = f"{base_url}voice/inbound"

        numbers = client.incoming_phone_numbers.list(limit=50)
        formatted_numbers = []
        for n in numbers:
            voice_url = n.voice_url or ''
            is_configured = False
            if voice_url:
                clean_target = inbound_target_url.rstrip('/')
                clean_voice = voice_url.rstrip('/')
                if clean_voice == clean_target or clean_voice.endswith('/voice/inbound'):
                    is_configured = True

            formatted_numbers.append({
                'sid': n.sid,
                'phoneNumber': n.phone_number,
                'friendlyName': n.friendly_name,
                'voiceUrl': voice_url,
                'voiceMethod': n.voice_method,
                'isInboundConfigured': is_configured
            })

        if formatted_numbers:
            global LAST_CALLER_ID
            LAST_CALLER_ID = formatted_numbers[0]['phoneNumber']

        return jsonify({
            'message': 'Login successful',
            'numbers': formatted_numbers,
            'publicUrl': base_url.rstrip('/'),
            'inboundWebhookUrl': inbound_target_url
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 401


@app.route('/api/logout', methods=['POST'])
def logout():
    """Logs out and clears session."""
    session.clear()
    return jsonify({'message': 'Logged out successfully'})


@app.route('/api/token', methods=['POST'])
def token():
    """
    1. Checks/creates a TwiML application configured for softphone calling.
    2. Generates an Access Token for the browser softphone with incoming & outgoing capability.
    """
    client = get_twilio_client()
    if not client:
        return jsonify({'error': 'Unauthorized'}), 401

    base_url = get_base_url()
    voice_url = f"{base_url}voice"

    try:
        # Check for existing TwiML app (support both new and legacy names)
        apps = client.applications.list(friendly_name="TwilioSoftphoneApp", limit=1)
        if not apps:
            apps = client.applications.list(friendly_name="TwilioBrowserDialer", limit=1)

        twiml_app_sid = None
        if apps:
            twiml_app_sid = apps[0].sid
            print(f"DEBUG: Updating TwiML App {twiml_app_sid} voice_url to {voice_url}")
            apps[0].update(voice_method='POST', voice_url=voice_url)
        else:
            print(f"DEBUG: Creating new TwiML App with {voice_url}")
            new_app = client.applications.create(
                friendly_name="TwilioSoftphoneApp",
                voice_method='POST',
                voice_url=voice_url
            )
            twiml_app_sid = new_app.sid

        kwargs = {}
        if session.get('region'):
            kwargs['region'] = session.get('region')

        access_token = AccessToken(
            session['account_sid'],
            session['api_key_sid'],
            session['api_key_secret'],
            identity=CLIENT_IDENTITY,
            **kwargs
        )

        voice_grant = VoiceGrant(
            outgoing_application_sid=twiml_app_sid,
            incoming_allow=True
        )
        access_token.add_grant(voice_grant)

        return jsonify({
            'token': access_token.to_jwt(),
            'identity': CLIENT_IDENTITY,
            'twimlAppSid': twiml_app_sid,
            'publicUrl': base_url.rstrip('/')
        })

    except Exception as e:
        print(f"ERROR in /api/token: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/inbound/configure', methods=['POST'])
def configure_inbound():
    """
    Configures one or all Twilio incoming phone numbers to route calls to the ngrok URL.
    Payload:
    - phone_number_sid (str, optional): SID of phone number (e.g. PN...) or 'all'
    - action (str): 'enable' (default) or 'disable'
    """
    client = get_twilio_client()
    if not client:
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.json or {}
    phone_number_sid = data.get('phone_number_sid')
    action = data.get('action', 'enable')

    base_url = get_base_url()
    inbound_url = f"{base_url}voice/inbound" if action == 'enable' else ""

    try:
        updated = []
        if not phone_number_sid or phone_number_sid == 'all':
            numbers = client.incoming_phone_numbers.list(limit=50)
            for n in numbers:
                n_updated = client.incoming_phone_numbers(n.sid).update(
                    voice_url=inbound_url,
                    voice_method='POST' if action == 'enable' else 'GET'
                )
                updated.append({
                    'sid': n_updated.sid,
                    'phoneNumber': n_updated.phone_number,
                    'voiceUrl': n_updated.voice_url or '',
                    'isInboundConfigured': (action == 'enable')
                })
        else:
            n_updated = client.incoming_phone_numbers(phone_number_sid).update(
                voice_url=inbound_url,
                voice_method='POST' if action == 'enable' else 'GET'
            )
            updated.append({
                'sid': n_updated.sid,
                'phoneNumber': n_updated.phone_number,
                'voiceUrl': n_updated.voice_url or '',
                'isInboundConfigured': (action == 'enable')
            })

        message = (
            f"Configured {len(updated)} number(s) to route inbound calls to {inbound_url}"
            if action == 'enable'
            else f"Reset webhook for {len(updated)} number(s)"
        )
        return jsonify({
            'message': message,
            'updated': updated,
            'inboundWebhookUrl': inbound_url
        })
    except Exception as e:
        print(f"ERROR in /api/inbound/configure: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/voice/inbound', methods=['GET', 'POST'])
def voice_inbound():
    """
    Twilio Webhook: Called when an external caller dials a configured Twilio phone number.
    Returns TwiML dialing the browser softphone client with answer_on_bridge=True.
    """
    if request.method == 'GET' and 'CallSid' not in request.args:
        return redirect('/')

    data = request.form.to_dict() if request.method == 'POST' else request.args.to_dict()
    caller = data.get('From', 'Unknown Caller')
    called = data.get('To', 'Twilio Softphone')
    call_sid = data.get('CallSid', '')
    print(f"DEBUG: /voice/inbound HIT. Inbound call from: {caller} to: {called} (CallSid: {call_sid})")

    response = VoiceResponse()
    dial = Dial(answer_on_bridge=True, caller_id=caller, timeout=30)

    client_elem = TwimlClient()
    client_elem.identity(CLIENT_IDENTITY)
    client_elem.parameter(name='calledNumber', value=called)
    client_elem.parameter(name='callerNumber', value=caller)
    dial.append(client_elem)

    response.append(dial)
    response.say("The user is currently unavailable. Please try again later.", voice='Polly.Amy')
    response.hangup()

    return str(response), 200, {'Content-Type': 'text/xml'}


@app.route('/voice', methods=['GET', 'POST'])
def voice():
    """
    Twilio Webhook: Handles OUTBOUND calls placed from the softphone client.
    Twilio requests this endpoint when the browser runs: device.connect({ params: { To, callerId } }).
    """
    if request.method == 'GET' and 'CallSid' not in request.args and 'To' not in request.args:
        return redirect('/')

    data = request.values.to_dict()
    print(f"DEBUG: /voice webhook HIT with data: {data}")

    response = VoiceResponse()

    to_number = data.get('To') or data.get('to') or data.get('PhoneNumber')
    caller_id = data.get('callerId') or data.get('CallerId')

    # If caller_id is missing, undefined, or 'client:browser_user', use cached default
    if not caller_id or caller_id in ['undefined', 'null', ''] or caller_id.startswith('client:'):
        global LAST_CALLER_ID
        if LAST_CALLER_ID:
            caller_id = LAST_CALLER_ID
            print(f"DEBUG: Using fallback cached Caller ID: {caller_id}")

    if not to_number:
        print("DEBUG: Outbound call missing destination number.")
        response.say("Please enter a destination phone number to call.", voice='Polly.Amy')
        return str(response), 200, {'Content-Type': 'text/xml'}

    # Sanitize destination number
    clean_to = to_number.strip().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if not clean_to.startswith('+') and not clean_to.startswith('client:'):
        clean_to = '+' + clean_to

    print(f"DEBUG: Placing OUTBOUND call -> To: {clean_to}, CallerId: {caller_id}")
    base_url = get_base_url()
    dial = Dial(
        caller_id=caller_id,
        answer_on_bridge=True,
        action=f"{base_url}voice/dial-status",
        timeout=30
    )
    dial.number(clean_to)
    response.append(dial)
    return str(response), 200, {'Content-Type': 'text/xml'}


@app.route('/voice/dial-status', methods=['GET', 'POST'])
def dial_status():
    """
    Callback fired when an outbound <Dial> completes or fails.
    Logs the outcome and plays feedback to the caller if not connected.
    """
    data = request.values.to_dict()
    status = data.get('DialCallStatus', 'unknown')
    call_sid = data.get('CallSid', '')
    print(f"DEBUG: Outbound dial status callback: {status} (CallSid: {call_sid}). Full data: {data}")

    response = VoiceResponse()
    if status == 'busy':
        response.say("The number you called is busy. Please try again later.", voice='Polly.Amy')
    elif status == 'no-answer':
        response.say("The number you called did not answer. Goodbye.", voice='Polly.Amy')
    elif status == 'failed':
        response.say("The call could not be completed. Please verify the destination number and your Twilio geographic permissions.", voice='Polly.Amy')

    return str(response), 200, {'Content-Type': 'text/xml'}


if __name__ == '__main__':
    port = 5000
    try:
        tunnel = ngrok.connect(port)
        PUBLIC_NGROK_URL = tunnel.public_url
        print("\n" + "=" * 65)
        print(" * Twilio Softphone Server Started Successfully!")
        print(f" * Open this URL in your browser: {PUBLIC_NGROK_URL}")
        print(f" * Inbound Voice Webhook URL:     {PUBLIC_NGROK_URL}/voice/inbound")
        print("=" * 65 + "\n")
    except Exception as e:
        print(f" * Ngrok notice: {e}")
        print(" * Running server. Ensure public tunnel is configured for Twilio webhooks.")

    app.run(debug=True, port=port, use_reloader=False)
