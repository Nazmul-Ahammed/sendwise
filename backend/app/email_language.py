"""Language policy shared by generated and fallback marketing copy."""
import re

BENGALI = re.compile(r"[\u0980-\u09ff]")
BENGALI_LETTERS = re.compile(r"[\u0985-\u09b9]")
LANGUAGE_GUIDANCE = {
    "en": "Write subject, preview, and body in English.",
    "bn": ("Write the subject, preview, and body in natural professional Bengali script. "
           "Keep official names, approved acronyms, URLs and exact offer figures intact."),
    "mixed": ("Write in natural professional Bengali for Bangladesh. Use familiar English "
              "business or technical terms where useful. Use one message without a duplicate translation."),
}

# Short approved product descriptions. Do not add offer terms or unsupported claims here.
FACTS = {
    "managerium": ("প্রতিষ্ঠানের বিভিন্ন কাজ এক জায়গা থেকে পরিচালনায় সহায়তা করে", "ERP workflow এক জায়গা থেকে পরিচালনায় সহায়তা করে"),
    "peopledesk": ("কর্মীদের তথ্য ও মানবসম্পদ ব্যবস্থাপনার কাজ গুছিয়ে রাখতে সহায়তা করে", "কর্মীদের তথ্য ও HR workflow গুছিয়ে রাখতে সহায়তা করে"),
    "primevat": ("ভ্যাট ব্যবস্থাপনার কাজ গুছিয়ে রাখতে সহায়তা করে", "VAT compliance workflow গুছিয়ে রাখতে সহায়তা করে"),
    "trackforce": ("কাজের অগ্রগতি ও দলের কার্যক্রম দেখতে সহায়তা করে", "দলের work visibility বাড়াতে সহায়তা করে"),
    "travilo": ("ভ্রমণ ব্যবসার কাজ এক জায়গা থেকে পরিচালনায় সহায়তা করে", "travel business-এর workflow এক জায়গা থেকে পরিচালনায় সহায়তা করে"),
    "turbo": ("Elementor-এ ওয়েবসাইট তৈরি করতে সহায়তা করে", "Elementor দিয়ে website build করতে সহায়তা করে"),
    "turbo_guard": ("WordPress সাইটে সমর্থিত ম্যালওয়্যার ও সন্দেহজনক কার্যক্রম যাচাইয়ে সহায়তা করে", "WordPress security scan ও review পরিচালনায় সহায়তা করে"),
}
ANGLES = (
    ("এক নজরে দেখুন", "আপনার কাজের জন্য কীভাবে ব্যবহার করা যায়, একবার দেখে নিন।"),
    ("কাজ গুছিয়ে নেওয়ার উপায়", "দৈনন্দিন কোন কাজটি আগে সহজ করতে চান, সেটি দিয়ে শুরু করুন।"),
    ("আপনার দলের জন্য একটি প্রশ্ন", "দলের বর্তমান প্রক্রিয়ার সঙ্গে কীভাবে মানায়, তা যাচাই করে দেখতে পারেন।"),
    ("পরবর্তী ধাপ কী হতে পারে", "আপনার দলের কাজের সঙ্গে মিলিয়ে একটি ছোট ধাপ বেছে নিন।"),
    ("যা খেয়াল রাখতে পারেন", "সিদ্ধান্ত নেওয়ার আগে আপনার দলের প্রয়োজনগুলো মিলিয়ে দেখুন।"),
    ("কাজের প্রক্রিয়া মিলিয়ে দেখুন", "একটি পরিচিত কাজ ধরে ধাপে ধাপে ব্যবহারের উপায় দেখুন।"),
    ("সিদ্ধান্ত নেওয়ার আগে", "আপনার প্রয়োজনের সঙ্গে সুবিধাগুলো মিলিয়ে দেখার সময় নিতে পারেন।"),
    ("একটি সংক্ষিপ্ত অনুস্মারক", "এই বিষয়ে পরিকল্পনা থাকলে আপনার সুবিধামতো পরবর্তী ধাপটি দেখুন।"),
    ("শেষবারের মতো জানিয়ে রাখি", "এখন উপযুক্ত সময় হলে বিস্তারিত দেখে সিদ্ধান্ত নিতে পারেন।"),
)


def greeting(language):
    return "হ্যালো," if language == "bn" else "Hi there,"


def signoff(language):
    return "শুভেচ্ছান্তে," if language == "bn" else "Best regards,"


def localized_copy(key, product_name, number, language, coffee_campaign=False):
    label, preview = ANGLES[(number - 1) % len(ANGLES)]
    subject = f"{product_name} | {label}"
    facts = FACTS.get(key)
    blocks = [f"{product_name} {facts[language == 'mixed']}।" if facts else
              f"{product_name} কীভাবে আপনার কাজের সঙ্গে মানায়, দেখে নিতে পারেন।", preview]
    cta = "Demo বুক করুন" if language == "mixed" else "ডেমোর সময় বুক করুন"
    if key not in ("managerium", "peopledesk", "primevat", "trackforce", "travilo"):
        cta = "আরও জানুন"
    if coffee_campaign:
        blocks.insert(0, "একটি Starbucks coffee-এর দাম US$5.55। একই US$5.55-এ প্রথম বছরের Turbo Guard Pro পাওয়া যায়। অফারটি সর্বোচ্চ ২টি সাইটের জন্য এবং এক মাসের জন্য প্রযোজ্য।")
        blocks.append("WordPress malware এবং web shell নিয়ে কাজ করার সময় সমর্থিত scan ও review ব্যবহার করুন।")
        if number in {1, 2, 4, 7}:
            blocks.append("PHP2Shell একটি নিরাপত্তা ঝুঁকির উদাহরণ। এই নামে শনাক্ত করার সক্ষমতা সরবরাহ করা তথ্য থেকে নিশ্চিত নয়।")
        cta = "US$5.55 অফার দেখুন"
    return subject, preview, blocks, cta


def matches_language(result, language):
    if language not in LANGUAGE_GUIDANCE or not result:
        return bool(result)
    fields = [result.get(key, "") for key in ("subject", "preview_text", "body")]
    if language == "en":
        return not any(BENGALI.search(value) for value in fields)
    # Greeting, CTA and sign-off are inserted by the normalizer. Require actual
    # generated Bengali text before that step so they cannot satisfy the check.
    return all(BENGALI_LETTERS.search(value) for value in fields[language == "mixed":])
