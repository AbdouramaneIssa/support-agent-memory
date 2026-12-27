"""Puts 3 invented customers back in the demo memory.

Run it before a demo (with the API stopped):  python -m backend.api.seed
"""
from backend.api.main import get_memory
from backend.memory.store import CONFIRMED


def seed(m):
    for customer in ("demo_anna", "demo_ben", "demo_cleo"):
        m.delete_customer(customer)
    m.add_fact("demo_anna", "Apple", "device", "iPhone 7", "2017-10-01")
    m.update_fact("demo_anna", "Apple", "address", "12 Rose Street", "2017-10-01")
    m.update_fact("demo_anna", "Apple", "address", "8 Lake Road", "2017-11-01")
    m.add_summary("demo_anna", "Apple", 1, "2017-10-01",
                  "The battery of her iPhone 7 dies fast. A replacement was sent"
                  " but never arrived.")
    m.add_fact("demo_ben", "Amazon", "order", "445-221", "2017-10-05")
    m.add_fact("demo_ben", "Amazon", "refund", "full refund for order 445-221",
               "2017-10-12", status=CONFIRMED)
    m.add_summary("demo_ben", "Amazon", 1, "2017-10-12",
                  "Parcel 445-221 was lost and the brand granted a full refund.")
    m.add_fact("demo_cleo", "Uber", "refund", "entitled to a refund", "2017-10-09")
    m.add_summary("demo_cleo", "Uber", 1, "2017-10-09",
                  "The customer claims a refund for a cancelled ride. The brand"
                  " did not confirm it.")


if __name__ == "__main__":
    seed(get_memory())
    print("Demo customers ready:", [c["customer_id"] for c in get_memory().get_customers()])
