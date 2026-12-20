# Silent Guardian - WhatsApp Alert via Twilio
# Sends alert to 3 trusted contacts

import os
from twilio.rest import Client
from datetime import datetime

# Twilio details - fill from Twilio dashboard later
ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "YOUR_SID_HERE")
AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "YOUR_TOKEN_HERE")
TWILIO_WHATSAPP_NUMBER = "whatsapp:+14155238886"

TRUSTED_CONTACTS = [
    "whatsapp:+2348000000001",  # Mum - change to real number
    "whatsapp:+2348000000002",  # Brother
    "whatsapp:+2348000000003",  # Friend
]

def send_whatsapp_alert(location, score, reasons):
    client = Client(ACCOUNT_SID, AUTH_TOKEN)
    message_text = f"""
🚨 SILENT GUARDIAN ALERT 🚨
Amara did not arrive home.
Last location: {location} at {datetime.now().strftime('%I:%M %p')}
Abnormal: {score}% - {', '.join(reasons)}
View timeline: [Encrypted Link]
Reply YES to alert police. Reply Mango if safe.
"""
    print("Sending WhatsApp alerts...")
    for contact in TRUSTED_CONTACTS:
        try:
            msg = client.messages.create(
                from_=TWILIO_WHATSAPP_NUMBER,
                to=contact,
                body=message_text
            )
            print(f"Sent to {contact}: {msg.sid}")
        except Exception as e:
            print(f"Demo mode - would send to {contact}: {e}")
            print(message_text)
    return True

if __name__ == "__main__":
    send_whatsapp_alert(
        "Eleme Junction",
        95,
        ["Off-route", "Stopped 20 mins", "Battery low"]
    )
