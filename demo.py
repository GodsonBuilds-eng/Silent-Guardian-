# Silent Guardian - Demo for Judges
# Shows Normal Day vs Danger Day in 2 minutes

from agent import run_guardian
import time

print("="*60)
print("SILENT GUARDIAN - DUBAI CREATE AI AGENTS CHAMPIONSHIP")
print("Best Societal AI Agent")
print("From Nigeria to Dubai: Safety should not depend on being able to scream.")
print("="*60)

print("\n--- PART 1: LEARN - 14 Days Normal Life ---")
print("User: Amara")
print("Normal: Farm -> Oyigbo Road -> Home")
print("Leave: 5pm, Arrive: 6pm daily")
print("Agent has learned this pattern...")
time.sleep(2)

print("\n--- PART 2: NORMAL DAY - Day 14 ---")
print("Today: Everything normal...")
run_guardian({
    "location": "Oyigbo Road, on way Home",
    "speed": 40, "battery": 75,
    "moving": True, "stopped_mins": 2
})
print("\nResult: SAFE - No alert. Agent continues watching.")
time.sleep(2)

print("\n\n--- PART 3: DANGER DAY - Day 15 ---")
print("Today: Amara goes off-route...")
print("5:20pm - Off Oyigbo Road")
print("5:30pm - Stops 20 mins, no movement")
print("5:40pm - Battery drops to 12%")
run_guardian({
    "location": "Unknown Area, Eleme Junction",
    "speed": 0, "battery": 12,
    "moving": False, "stopped_mins": 20
})

print("\n\n--- PART 4: VERIFY ---")
print("If Amara types safe word 'Mango' -> Alert cancels")
print("If family replies 'YES' -> Alert police")
print("\nDemo Complete.")
print("Silent Guardian remembered, reasoned, acted - even when victim could not.")
