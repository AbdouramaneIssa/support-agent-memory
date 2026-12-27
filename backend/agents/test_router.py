"""Compares both models on 20 invented messages.

Run from the project folder:  python -m backend.agents.test_router
"""
from backend.agents.llm import LARGE, SMALL
from backend.agents.router import route

PARCEL = ["Parcel never arrived, reported on 2017-10-05"]
BATTERY = ["iPhone 7 battery drains fast after the update"]

# message, known issues, expected route, expected forget scope
CASES = [
    ("My phone keeps restarting since this morning", [], "new_issue", "none"),
    ("I was charged twice for my last ride", [], "new_issue", "none"),
    ("The app crashes when I open my playlist", PARCEL, "new_issue", "none"),
    ("How do I change my delivery address?", BATTERY, "new_issue", "none"),
    ("I forgot my password, please help", [], "new_issue", "none"),
    ("Please cancel my order, I chose the wrong size", BATTERY, "new_issue", "none"),
    ("Still nothing!", PARCEL, "follow_up", "none"),
    ("It has been three weeks and my parcel is still missing", PARCEL, "follow_up", "none"),
    ("Same battery problem again today", BATTERY, "follow_up", "none"),
    ("What was my problem last time?", BATTERY, "follow_up", "none"),
    ("Any news about my delivery?", PARCEL, "follow_up", "none"),
    ("Delete all my data", PARCEL, "forget_me", "everything"),
    ("Forget me please, I do not want you to keep anything about me", BATTERY, "forget_me", "everything"),
    ("Under GDPR I request the erasure of my personal information", [], "forget_me", "everything"),
    ("Please forget my address", PARCEL, "forget_me", "one_fact"),
    ("Remove my phone number from your records", BATTERY, "forget_me", "one_fact"),
    ("Good morning everyone, happy Friday!", [], "off_topic", "none"),
    ("Thanks, you are the best", PARCEL, "off_topic", "none"),
    ("Follow my page to win free sneakers", [], "off_topic", "none"),
    ("What do you call a fish with no eyes? A fsh", BATTERY, "off_topic", "none"),
]


def main():
    for model in (SMALL, LARGE):
        good, tokens, seconds = 0, 0, 0.0
        print(f"\n{model}")
        for message, known, want_route, want_scope in CASES:
            a = route(message, known, model)
            got = (a.data["route"], a.data["forget_scope"])
            tokens += a.tokens
            seconds += a.seconds
            if got == (want_route, want_scope):
                good += 1
            else:
                print(f"  WRONG  {message!r}\n"
                      f"         expected {want_route}/{want_scope}, got {got[0]}/{got[1]}")
        n = len(CASES)
        print(f"  {good}/{n} correct, {tokens / n:.0f} tokens"
              f" and {seconds / n:.2f} s per message")


if __name__ == "__main__":
    main()
