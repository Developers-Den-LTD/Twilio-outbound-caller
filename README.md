# Twilio Softphone (Inbound & Outbound Caller)

A full-featured Flask-based web softphone application that allows you to both make outbound calls and receive/attend inbound calls directly in your browser using the **Twilio Voice SDK v2**.

Includes a dedicated **Inbound Routing Manager** that configures your Twilio phone numbers with one click to redirect incoming calls to your public ngrok webhook (`/voice/inbound`), ringing your softphone in real time.

---

## Features

- **Inbound Softphone Calling**:
  - Attend incoming calls directly from your browser with a softphone interface.
  - Real-time incoming call overlay with Caller ID display.
  - Realistic synthesized telephone ringtone (using Web Audio API — zero external dependencies).
  - Optional browser desktop notifications when an incoming call arrives.
  - One-click **Answer** or **Decline**.
  - Intelligent fallback message if the softphone is unavailable or declines.
- **Inbound Numbers Manager**:
  - Automatically lists all Twilio phone numbers in your account.
  - Displays current voice webhook configuration status for each number.
  - **1-Click Routing**: Instantly configures any or all numbers to forward inbound calls to your ngrok URL via the Twilio REST API.
  - Unlink/reset capability for each phone number.
- **Outbound Calling**:
  - Select your Caller ID from any verified Twilio number on your account.
  - Interactive dialpad with DTMF audio feedback.
  - Keyboard number entry with backspace and clear support.
- **In-Call Softphone Controls**:
  - Live call duration timer (`00:00`).
  - **Mute / Unmute** microphone toggle.
  - **Touch-Tone DTMF Pad**: Send digits (`call.sendDigits()`) during active calls to navigate IVR phone trees and menus.
  - Clean **End Call** button.
- **Call Activity Log / History**:
  - Tracks inbound, outbound, and missed calls with timestamps and durations.
  - 1-click **Redial** from history.

---

## Prerequisites

Before you begin, ensure you have the following:

- **Python 3.10+** installed on your system.
- A **Twilio Account** (Account SID and Auth Token).
- At least one active **Twilio Phone Number** in your account.
- An **ngrok** account and auth token (for creating a public HTTPS tunnel so Twilio can deliver webhooks to your local machine).

---

## Setup Instructions

1. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Configure ngrok**:
   Ensure you have ngrok authenticated on your system:
   ```bash
   ngrok config add-authtoken <your_auth_token>
   ```

---

## How to Run

1. **Start the Application**:
   ```bash
   python app.py
   ```
   The application will automatically:
   - Start the Flask server on port `5000`.
   - Initialize a secure ngrok tunnel (`https://xxxx.ngrok-free.dev`).
   - Print the public ngrok URL and Inbound Webhook URL to the console.

2. **Access the Web Interface**:
   Open a browser and navigate to the **Ngrok Tunnel URL** printed in your terminal (e.g. `https://xxxx.ngrok-free.dev`).
   > [!IMPORTANT]
   > You **must** open the app via the **HTTPS ngrok URL** (not `localhost`) so the browser grants microphone permissions and the Twilio Voice SDK WebSocket connects properly.

3. **Log In**:
   Enter your Twilio **Account SID** and **Auth Token** in the login form (Region and Edge are optional).

---

## How to Use the Inbound Module

1. Once logged in, click on the **"Inbound Numbers"** tab in the dashboard.
2. You will see all your Twilio phone numbers along with their current status:
   - 🟢 **Routed to Softphone**: Calls to this number will ring your softphone.
   - ⚪ **Not Routed**: Currently pointing to another webhook or not configured.
3. Click **"⚡ Route to Softphone"** next to any number (or click **"⚡ Route All Numbers to Softphone"**).
   - This automatically calls the Twilio API to update the number's Voice URL to:
     ```
     https://<your-ngrok-domain>/voice/inbound
     ```
4. **Test an Inbound Call**:
   - Call your Twilio phone number from any mobile phone or external line.
   - The softphone UI will immediately show an **Incoming Call** overlay, display the caller's number, and ring with telephone audio.
   - Click **Answer** to connect and speak through your browser microphone, or **Decline** to reject.

---

## How to Make Outbound Calls

1. On the **"Softphone"** tab:
   - Select your desired **Caller ID** from the dropdown.
   - Enter the destination number via the dialpad or keyboard.
   - Click **📞 Call**.
   - Speak through your microphone. Press keys on the dialpad to send touch-tone DTMF digits if prompted by an automated menu.
   - Click **❌ End** to hang up.

---

## Architecture & Endpoints

- `GET /`: Serves the softphone UI.
- `GET /api/status`: Returns server health, active ngrok URL, and webhook URLs.
- `GET /api/numbers`: Lists Twilio numbers and their inbound routing status.
- `POST /api/login`: Validates credentials, creates session API key, and sets up session.
- `POST /api/token`: Creates/updates TwiML App and issues a Twilio Voice Access Token with incoming & outgoing capability.
- `POST /api/inbound/configure`: Configures phone numbers with `voice_url = https://.../voice/inbound`.
- `POST /voice/inbound`: Twilio voice webhook that dials the registered client softphone (`<Dial answerOnBridge="true"><Client>browser_user</Client></Dial>`).
- `POST /voice`: Twilio voice webhook for outbound calls and fallback inbound routing.

---

## Troubleshooting

- **Microphone Permissions**: Ensure you are accessing via `https://` (the ngrok URL). Browsers restrict microphone access on non-secure origins.
- **Incoming Calls Not Ringing**:
  1. Check the **Inbound Numbers** tab to ensure the number has the 🟢 **Routed to Softphone** badge.
  2. Verify that your status at the top says **Softphone Online & Inbound Ready**.
  3. Ensure your browser tab is open and volume is unmuted.
- **Ngrok Tunnel Errors**: If ngrok fails to bind, ensure no other ngrok processes are currently running in the background (`taskkill /f /im ngrok.exe` on Windows).
