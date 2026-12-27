"""The 8 divisions and 64 districts of Bangladesh, with common spellings."""

# division -> {district: [other spellings]}  (Bangla names are given for every district)
DIVISIONS = {
    "Dhaka": {
        "Dhaka": ["ঢাকা"], "Faridpur": ["ফরিদপুর"], "Gazipur": ["গাজীপুর"], "Gopalganj": ["গোপালগঞ্জ"],
        "Kishoreganj": ["কিশোরগঞ্জ", "kishorganj"], "Madaripur": ["মাদারীপুর"], "Manikganj": ["মানিকগঞ্জ"],
        "Munshiganj": ["মুন্সিগঞ্জ"], "Narayanganj": ["নারায়ণগঞ্জ"], "Narsingdi": ["নরসিংদী", "narsinghdi"],
        "Rajbari": ["রাজবাড়ী"], "Shariatpur": ["শরীয়তপুর"], "Tangail": ["টাঙ্গাইল"]},
    "Chattogram": {
        "Bandarban": ["বান্দরবান"], "Brahmanbaria": ["ব্রাহ্মণবাড়িয়া", "brahmanbaria"], "Chandpur": ["চাঁদপুর"],
        "Chattogram": ["chittagong", "chottogram", "ctg", "চট্টগ্রাম"], "Cumilla": ["comilla", "কুমিল্লা"],
        "Cox's Bazar": ["coxs bazar", "cox bazar", "coxbazar", "কক্সবাজার"], "Feni": ["ফেনী"],
        "Khagrachhari": ["khagrachari", "khagrachori", "খাগড়াছড়ি"], "Lakshmipur": ["laxmipur", "লক্ষ্মীপুর"],
        "Noakhali": ["নোয়াখালী"], "Rangamati": ["রাঙ্গামাটি"]},
    "Rajshahi": {
        "Bogura": ["bogra", "বগুড়া"], "Joypurhat": ["jaipurhat", "জয়পুরহাট"], "Naogaon": ["নওগাঁ"],
        "Natore": ["নাটোর"], "Chapainawabganj": ["nawabganj", "chapai nawabganj", "চাঁপাইনবাবগঞ্জ"],
        "Pabna": ["পাবনা"], "Rajshahi": ["রাজশাহী"], "Sirajganj": ["সিরাজগঞ্জ"]},
    "Khulna": {
        "Bagerhat": ["বাগেরহাট"], "Chuadanga": ["চুয়াডাঙ্গা"], "Jashore": ["jessore", "যশোর"],
        "Jhenaidah": ["jhenidah", "ঝিনাইদহ"], "Khulna": ["খুলনা"], "Kushtia": ["কুষ্টিয়া"],
        "Magura": ["মাগুরা"], "Meherpur": ["মেহেরপুর"], "Narail": ["নড়াইল"], "Satkhira": ["সাতক্ষীরা"]},
    "Barishal": {
        "Barguna": ["বরগুনা"], "Barishal": ["barisal", "বরিশাল"], "Bhola": ["ভোলা"],
        "Jhalokati": ["jhalakathi", "ঝালকাঠি"], "Patuakhali": ["পটুয়াখালী"], "Pirojpur": ["পিরোজপুর"]},
    "Sylhet": {
        "Habiganj": ["hobiganj", "হবিগঞ্জ"], "Moulvibazar": ["maulvibazar", "moulovibazar", "মৌলভীবাজার"],
        "Sunamganj": ["সুনামগঞ্জ"], "Sylhet": ["silhet", "সিলেট"]},
    "Rangpur": {
        "Dinajpur": ["দিনাজপুর"], "Gaibandha": ["গাইবান্ধা"], "Kurigram": ["কুড়িগ্রাম"],
        "Lalmonirhat": ["lalmanirhat", "লালমনিরহাট"], "Nilphamari": ["নীলফামারী"], "Panchagarh": ["পঞ্চগড়"],
        "Rangpur": ["রংপুর"], "Thakurgaon": ["ঠাকুরগাঁও"]},
    "Mymensingh": {
        "Jamalpur": ["জামালপুর"], "Mymensingh": ["momenshahi", "ময়মনসিংহ"], "Netrokona": ["netrakona", "নেত্রকোনা"],
        "Sherpur": ["শেরপুর"]},
}

BANGLA_DIVISIONS = {"ঢাকা": "Dhaka", "চট্টগ্রাম": "Chattogram", "রাজশাহী": "Rajshahi", "খুলনা": "Khulna",
                    "বরিশাল": "Barishal", "সিলেট": "Sylhet", "রংপুর": "Rangpur", "ময়মনসিংহ": "Mymensingh"}

# spelling (lower case) -> (district, division). Some names are also a bigger place, e.g. "Dhaka" is also the division.
NAMES = {}
for division, districts in DIVISIONS.items():
    for district, others in districts.items():
        for name in [district] + others:
            NAMES[name.lower()] = (district, division)
