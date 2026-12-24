"""Demo companies and contacts. Everyone is invented; .example addresses cannot receive mail."""

from .models import Company, Contact

COMPANIES = {
    "bluekite": [
        ("Tamarind Cafes", "tamarind.example", "Business 200", 35),
        ("Lakeview Dental", "lakeviewdental.example", "Business 100", 12),
        ("Orchid Coworking", "orchidspaces.example", "Business 500", 60),
        ("Fernhill School", "fernhill.example", "Education", 140),
    ],
    "marigold": [
        ("Saffron Street Kitchens", "saffronstreet.example", "Wholesale", 45),
        ("Copper Pot Catering", "copperpot.example", "Wholesale", 18),
        ("Harbour Hostels", "harbourhostels.example", "Retail", 30),
    ],
}
# (name, company number or None, tags, language)
CONTACTS = {
    "bluekite": [
        ("Anaya Kulkarni", 0, ["vip"], "English"),
        ("Vikram Sethi", 0, [], "Hindi"),
        ("Leela Raman", 1, ["vip"], "Tamil"),
        ("Joel Mathew", 1, [], "Malayalam"),
        ("Pooja Bansal", 2, ["renewal"], "Hindi"),
        ("Imran Qureshi", 2, [], "Urdu"),
        ("Grace D'Souza", 3, ["education"], "English"),
        ("Harish Gowda", 3, [], "Kannada"),
        ("Neha Chawla", None, [], "Hindi"),
        ("Arjun Pillai", None, ["fibre"], "Malayalam"),
        ("Ritika Sen", None, [], "Bengali"),
        ("Suresh Yadav", None, [], "Hindi"),
        ("Kavya Reddy", None, ["fibre"], "Telugu"),
        ("Manoj Tiwari", None, [], "Hindi"),
        ("Zoya Ansari", None, ["new"], "Urdu"),
        ("Peter Lobo", None, [], "Konkani"),
        ("Divya Shetty", None, [], "Kannada"),
        ("Aditya Bose", None, ["moving"], "Bengali"),
        ("Sneha Patil", None, [], "Marathi"),
        ("Rahul Chauhan", None, ["late-payer"], "Hindi"),
        ("Mira Fernandes", None, [], "English"),
        ("Gopal Krishnan", None, ["senior"], "Tamil"),
        ("Tanvi Desai", None, [], "Gujarati"),
        ("Tanvi D.", None, ["new"], "Gujarati"),  # the same person as the line above: try the merge
    ],
    "marigold": [
        ("Karthik Subramanian", 0, ["wholesale", "vip"], "Tamil"),
        ("Nisha Agarwal", 0, ["wholesale"], "Hindi"),
        ("Omar Sheikh", 1, ["wholesale"], "Urdu"),
        ("Lata Bhatt", 1, [], "Gujarati"),
        ("Simon Pereira", 2, [], "English"),
        ("Ananya Ghosh", None, ["warranty"], "Bengali"),
        ("Ramesh Naidu", None, [], "Telugu"),
        ("Priya Malhotra", None, ["vip"], "Hindi"),
        ("Yusuf Ali", None, [], "Urdu"),
        ("Swati Jadhav", None, [], "Marathi"),
        ("Deepak Rana", None, ["warranty"], "Hindi"),
        ("Maria Gomes", None, [], "English"),
        ("Bhavna Trivedi", None, ["new"], "Gujarati"),
        ("Sanjay Kohli", None, [], "Punjabi"),
        ("Irfan Baig", None, [], "Urdu"),
        ("Irfan B", None, [], "Urdu"),  # a duplicate
    ],
}


def seed(ctx) -> int:
    contacts, companies = Contact.objects.for_org(ctx.org), Company.objects.for_org(ctx.org)
    people = CONTACTS[ctx.business]
    if contacts.exists():
        return len(people)
    firms = [
        companies.create(name=name, domain=domain, plan=plan, size=size)
        for name, domain, plan, size in COMPANIES[ctx.business]
    ]
    owners = [ctx.users["sales_rep"], ctx.users["agent"], None]
    area = "90000" if ctx.is_main else "80000"
    previous = ("", "")
    for i, (name, firm, tags, language) in enumerate(people):
        company = firms[firm] if firm is not None else None
        local = ".".join(name.lower().replace("'", "").replace(".", "").split())
        email = f"{local}@{company.domain if company else 'mailbox.example'}"
        phone = f"+91 {area} {11000 + 137 * i}"
        if i == len(people) - 1:
            email, phone = previous
        contacts.create(
            name=name,
            email=email,
            phone=phone,
            company=company,
            tags=tags,
            language=language,
            owner=owners[i % 3],
            notes="Prefers a call after 5 pm." if i % 7 == 0 else "",
        )
        previous = (email, phone)
    return len(people)


def count(org) -> int:
    return Contact.objects.for_org(org).count()
