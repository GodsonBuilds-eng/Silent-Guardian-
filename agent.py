# Silent Guardian - MVP Agent
# Observe -> Decide -> WhatsApp Alert

import json
from datetime import datetime

NORMAL_LIFE = {
    "user": "Amara",
    "normal_route": "Farm -> Oyigbo Road -> Home",
    "leave_time": "17:00",
    "arrive_time": "18:00",
    "trusted_contacts": ["Mum", "Brother", "Friend"],
    "safe_word": "Mango"
}

def observe(simulated_data):
    print(f"\n[OBSERVE] {datetime.now()}")
    print(f"Location: {simulated_data['location']}")
    print(f"Speed: {simulated_data['speed']} km/h")
    print(f"Battery: {simulated_data['battery']}%")
    print(f"Moving: {simulated_data['moving']}")
    print(f"Stopped for: {simulated_data['stopped_mins']} mins")
    return simulated_data

def decide(data):
    score = 0
    reasons = []
    if "Oyigbo" not in data['location'] and "Home" not in data['location']:
        score += 40
        reasons.append("Off-route from normal Oyigbo Road")
    if data['stopped_mins'] > 15:
        score += 30
        reasons.append(f"Stopped {data['stopped_mins']} mins, no movement")
    if data['battery'] < 20 and not data['moving']:
        score += 25
        reasons.append("Battery low + phone not moving")
    print(f"\n[DECIDE] Abnormal Score: {score}%")
    for r in reasons:
        print(f" - {r}")
    if score >= 80:
        return "ALERT", score, reasons
    elif score >= 40:
        return "WATCH", score, reasons
    else:
        return "SAFE", score, reasons

def act(decision, score, reasons, data):
    if decision == "ALERT":
        message = f"""
ALERT - SILENT GUARDIAN
Amara did not arrive home.
Last location: {data['location']} at {datetime.now().strftime('%I:%M %p')}
Abnormal: {score}% - {', '.join(reasons)}
View timeline: [Encrypted Link]
Reply YES to alert police. Reply Mango if safe.
"""
        print("\n[ACT] Sending WhatsApp to 3 trusted contacts:")
        for c in NORMAL_LIFE['trusted_contacts']:
            print(f" -> Sent to {c}")
        print(message)
        return message
    else:
        print(f"\n[ACT] No alert. Status: {decision}. Continue monitoring.")
        return None

def run_guardian(simulated_data):
    print("="*50)
    print("SILENT GUARDIAN - Running...")
    data = observe(simulated_data)
    decision, score, reasons = decide(data)
    act(decision, score, reasons, data)
    print("="*50)

if __name__ == "__main__":
    print("\n--- TEST 1: NORMAL DAY ---")
    run_guardian({
        "location": "Oyigbo Road, on way Home",
        "speed": 40, "battery": 75,
        "moving": True, "stopped_mins": 2
    })
    print("\n--- TEST 2: DANGER DAY - Day 15 ---")
    run_guardian({
        "location": "Unknown Area, Eleme Junction",
        "speed": 0, "battery": 12,
        "moving": False, "stopped_mins": 20
    })
