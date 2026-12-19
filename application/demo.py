"""Clearly fictional demo data so the workflow can be tested immediately.

Acme / VitaMonitor are invented, including a look-alike model (X1000) whose
fault code means something different — that is the wrong-model trap the
architecture is built to prevent. Nothing here is real service information.
"""
from datetime import date, timedelta

from application import use_cases
from infrastructure import sqlite_repository as repo

DEMO_MANUAL = "DEMO Acme VitaMonitor X100 Service Manual (fictional)"


def load_demo(db_path=None):
    if any(m["name"] == DEMO_MANUAL for m in repo.list_manual_documents(db_path)):
        return "Demo data is already loaded."

    use_cases.identify_device("Acme", "VitaMonitor X100", "DEMO-001", "ICU",
                              "Bed 4", db_path=db_path)
    use_cases.identify_device("Acme", "VitaMonitor X1000", "DEMO-002", "ICU",
                              "Bed 5", db_path=db_path)
    repo.add_manual_document(DEMO_MANUAL, "Acme", "VitaMonitor X100", [
        (1, "DEMO MANUAL - fictional. Acme VitaMonitor X100. This demo manual is "
            "invented for testing only and must never be used for real equipment."),
        (12, "Fault code E42 on the VitaMonitor X100 means the demo sensor cable is "
             "not detected. Inspection requirement: check the sensor cable connector "
             "for damage and confirm it is fully seated before replacing any part."),
        (18, "Accessory reference for VitaMonitor X100: demo adult sensor cable, "
             "documented part number DEMO-CBL-100. Spare part reference: demo battery "
             "pack, documented part number DEMO-BAT-100."),
        (25, "Preventive maintenance note for VitaMonitor X100: the hospital biomedical "
             "team sets its own PM due dates according to hospital policy. This demo "
             "manual does not prescribe an interval."),
    ], file_hash_value="demo-x100-manual", db_path=db_path)
    repo.add_manual_document(
        "DEMO Acme VitaMonitor X1000 Service Manual (fictional)",
        "Acme", "VitaMonitor X1000", [
            (9, "Fault code E42 on the VitaMonitor X1000 means the demo display module "
                "needs a self test. This is different from the X100 meaning."),
        ], file_hash_value="demo-x1000-manual", db_path=db_path)
    use_cases.record_documented_part(
        "Demo battery pack", "DEMO-BAT-100", "Acme", "VitaMonitor X100",
        manual_name=DEMO_MANUAL, page=18, notes="Fictional demo part.",
        db_path=db_path)
    use_cases.record_pm("Demo PM check (staff-set date)",
                        (date.today() + timedelta(days=14)).isoformat(),
                        manufacturer="Acme", model="VitaMonitor X100",
                        serial="DEMO-001", responsible="Demo team", db_path=db_path)
    return ("Demo data loaded. Go to Ask Manual, pick Acme VitaMonitor X100, "
            "and ask: What does fault code E42 mean?")
