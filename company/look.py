"""Print what is in the fake company right now: python -m company.look"""

from company.systems import Company

company = Company()

print("FILES")
for path in company.list_files():
    print("  ", path)

print("\nCUSTOMERS")
for c in company.find_customer(""):
    print(f"   {c['name']:<24}{c['city']:<10}owes Rs {c['outstanding_inr']:,}")
    for s in company.shipments_for(c["id"]):
        print(f"      {s['id']} to {s['destination']}: {s['status']}")

print("\nINBOX")
for m in company.list_emails():
    print(f"   {m['id']}. {m['name']}: {m['subject']}")

print("\nSENT MAIL")
for m in company.sent_mail():
    print(f"   to {m['recipient']}: {m['subject']}")
if not company.sent_mail():
    print("   (nothing yet)")
