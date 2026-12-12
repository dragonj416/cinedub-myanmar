"""Myanmar Baydin (Mahabote) — pure calculation, no API key needed.

Faithful Python port of the calculation logic in the owner's Baydin web
app (~/workspace/baydin-web/index.html, brand Sayar Thiddi Aung):
  - Myanmar calendar engine: Dr. Yan Naing Aye's mmcal algorithm
    (g2j / j2m / chk_watat / chk_my, with the ERAS tables).
  - Mahabote chart: buildChart / makePerson, including the traditional
    rules — Wednesday births from noon onwards (12:00-24:00) are Rahu,
    after-midnight births (00:00-06:00) count from sunrise, so the
    effective day is the previous weekday.

Verified formula (2026-12-12, see tests/run_tests.py section 9):
  house = (MyanmarYear - weekdayCode) % 7, weekdayCode Saturday=0,
  Sunday=1 ... Friday=6; houses[0..6] = Binga, Atun, Yaza, Adipati,
  Marana, Thike, Puti. Cross-checked on all 49 remainder x weekday
  cells against the Burmese Wikipedia "Mahabote" remainder charts and
  the sayarnyeinayelu.com remainder table, plus the worked example
  (MY 1342, Monday-born -> Adipati). The Myanmar calendar engine
  (g2j/j2m) was cross-checked on 112 dates against Yan Naing Aye's
  own reference implementation (yan9a/mmcal javascript/ceMmDateTime.js).
  Late months: month 13 = Late Tagu (နှောင်းတန်ခူး), month 14 = Late
  Kason (နှောင်းကဆုန်) — days of Tagu/Kason before the April New Year
  belong to the old year.
  - DAYDATA / RAHU / HOUSES / CYCLE / HOUSE_INFO reading texts are
    copied verbatim from that app.

Verified against the original JavaScript (run under node) — see
tests/run_tests.py section 9 for the cross-checked cases.

This is a traditional calculation for learning / entertainment only.
It is FREE, makes no guarantees about the future, and is not a
professional astrologer's reading. No paid readings are offered here.
"""
import math
import re
from datetime import date

# ---------------------------------------------------------------- mmcal engine

SY = 1577917828 / 4320000
LM = 1577917828 / 53433336
MO = 1954168.050623

ERAS = [
    {"eid": 1.1, "begin": -999, "end": 797, "WO": -1.1, "NM": -1,
     "fme": [[205, 1], [246, 1], [471, 1], [572, -1], [651, 1], [653, 2], [656, 1], [672, 1], [729, 1], [767, -1]],
     "wte": []},
    {"eid": 1.2, "begin": 798, "end": 1099, "WO": -1.1, "NM": -1,
     "fme": [[813, -1], [849, -1], [851, -1], [854, -1], [927, -1], [933, -1], [936, -1], [938, -1], [949, -1], [952, -1], [963, -1], [968, -1], [1039, -1]],
     "wte": []},
    {"eid": 1.3, "begin": 1100, "end": 1216, "WO": -0.85, "NM": -1,
     "fme": [[1120, 1], [1126, -1], [1150, 1], [1172, -1], [1207, 1]],
     "wte": [[1201, 1], [1202, 0]]},
    {"eid": 2, "begin": 1217, "end": 1311, "WO": -1, "NM": 4,
     "fme": [[1234, 1], [1261, -1]],
     "wte": [[1263, 1], [1264, 0]]},
    {"eid": 3, "begin": 1312, "end": 9999, "WO": -0.5, "NM": 8,
     "fme": [[1377, 1]],
     "wte": [[1344, 1], [1345, 0]]},
]


def _js_round(x):
    """JS Math.round: halves round up (Python round() is banker's)."""
    return math.floor(x + 0.5)


def _b_search(k, arr):
    for i, item in enumerate(arr):
        if item[0] == k:
            return i
    return -1


def _chk_watat(my):
    i = len(ERAS) - 1
    while i > 0 and my < ERAS[i]["begin"]:
        i -= 1
    era = ERAS[i]
    NM, WO = era["NM"], era["WO"]
    TA = (SY / 12 - LM) * (12 - NM)
    ed = (SY * (my + 3739)) % LM
    if ed < TA:
        ed += LM
    fm = _js_round(SY * my + MO - ed + 4.5 * LM + WO)
    watat = 0
    if era["eid"] >= 2:
        TW = LM - (SY / 12 - LM) * NM
        if ed >= TW:
            watat = 1
    else:
        watat = (my * 7 + 2) % 19
        if watat < 0:
            watat += 19
        watat = math.floor(watat / 12)
    j = _b_search(my, era["wte"])
    if j >= 0:
        watat = era["wte"][j][1]
    if watat:
        j = _b_search(my, era["fme"])
        if j >= 0:
            fm += era["fme"][j][1]
    return {"fm": fm, "watat": watat}


def _chk_my(my):
    yd = 0
    y1 = None
    y2 = _chk_watat(my)
    myt = y2["watat"]
    while True:
        yd += 1
        y1 = _chk_watat(my - yd)
        if not (y1["watat"] == 0 and yd < 3):
            break
    if myt:
        nd = (y2["fm"] - y1["fm"]) % 354
        myt = math.floor(nd / 31) + 1
        fm = y2["fm"]
    else:
        fm = y1["fm"] + 354 * yd
    tg1 = y1["fm"] + 354 * yd - 102
    return {"myt": myt, "tg1": tg1, "fm": fm}


def g2j(y, m, d):
    """Gregorian date -> Julian Day Number."""
    a = math.floor((14 - m) / 12)
    yy = y + 4800 - a
    m2 = m + 12 * a - 3
    return (d + math.floor((153 * m2 + 2) / 5) + 365 * yy
            + math.floor(yy / 4) - math.floor(yy / 100)
            + math.floor(yy / 400) - 32045)


def js_weekday(jdn):
    """0=Sunday .. 6=Saturday."""
    return (jdn + 1) % 7


def j2m(jd):
    """Julian Day Number -> Myanmar date dict (mmcal)."""
    jdn = math.floor(jd + 0.5)
    my = math.floor((jdn - 0.5 - MO) / SY)
    yo = _chk_my(my)
    dd = jdn - yo["tg1"] + 1
    b = math.floor(yo["myt"] / 2)
    c = math.floor(1 / (yo["myt"] + 1))
    myl = 354 + (1 - c) * 30 + b
    mmt = math.floor((dd - 1) / myl)
    dd -= mmt * myl
    a = math.floor((dd + 423) / 512)
    month = math.floor((dd - b * a + c * a * 30 + 29.26) / 29.544)
    e = math.floor((month + 12) / 16)
    f = math.floor((month + 11) / 16)
    md = dd - math.floor(29.544 * month - 29.26) - b * e + c * f * 30
    month += f * 3 - e * 4
    mml = 30 - month % 2
    if month == 3:
        mml += b
    mp = math.floor((md + 1) / 16) + math.floor(md / 16) + math.floor(md / mml)
    fd = md - 15 * math.floor(md / 16)
    wd = (jdn + 2) % 7
    return {"my": my, "myt": yo["myt"], "myl": myl, "mm": month,
            "mmt": mmt, "mml": mml, "md": md, "mp": mp, "fd": fd, "wd": wd}


# ---------------------------------------------------------------- day / house data

# index: 0=Sunday .. 6=Saturday
DAYDATA = [
    {"name": "တနင်္ဂနွေ", "short": "နွေ", "num": 1, "planet": "နေ", "animal": "ဂဠုန်", "dir": "အရှေ့မြောက်", "color": "ရွှေရောင် / အနီရောင်"},
    {"name": "တနင်္လာ", "short": "လာ", "num": 2, "planet": "လ", "animal": "ကျား", "dir": "အရှေ့", "color": "အဖြူရောင်"},
    {"name": "အင်္ဂါ", "short": "ဂါ", "num": 3, "planet": "အင်္ဂါ", "animal": "ခြင်္သေ့", "dir": "အရှေ့တောင်", "color": "အနီရောင်"},
    {"name": "ဗုဒ္ဓဟူး", "short": "ဟူး", "num": 4, "planet": "ဗုဒ္ဓ", "animal": "အစွယ်ရှိဆင်", "dir": "တောင်", "color": "အစိမ်းရောင်"},
    {"name": "ကြာသပတေး", "short": "ကြာ", "num": 5, "planet": "ကြာသပတေး", "animal": "ကြွက်", "dir": "အနောက်", "color": "အဝါရောင်"},
    {"name": "သောကြာ", "short": "သော", "num": 6, "planet": "သောကြာ", "animal": "ပူးတစ်", "dir": "မြောက်", "color": "ပန်းရောင်"},
    {"name": "စနေ", "short": "စနေ", "num": 7, "planet": "စနေ", "animal": "နဂါး", "dir": "အနောက်တောင်", "color": "အပြာရင့် / အနက်ရောင်"},
]
RAHU = {"name": "ဗုဒ္ဓဟူး ညနေ (ရာဟုဖွား)", "short": "ရာဟု", "num": 4,
        "planet": "ရာဟု", "animal": "အစွယ်မဲ့ဆင်", "dir": "အနောက်မြောက်", "color": "အညိုရောင်"}
NUM2DAY = {1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 7: 6}

HOUSES = ["ဘင်္ဂ", "မရဏ", "အထွန်း", "သိုက်", "ရာဇ", "ပုတ္တိ", "အဓိပတိ"]
CYCLE = [1, 4, 7, 3, 6, 2, 5]

HOUSE_INFO = {
    "အဓိပတိ": {
        "trait": "အောင်မြင်မှု၊ အာဏာနှင့် ကံအကောင်းဆုံး အချိန်", "score": 98,
        "daily": "ယနေ့သည် ကံအကောင်းဆုံး နေ့ရက်များထဲမှ တစ်ရက် ဖြစ်သည်။ အဓိပတိ အိမ်သို့ နေ့နံ ကျရောက်နေသောကြောင့် လုပ်ငန်းကိစ္စများ အဆင်ပြေပြီး လူကြီးသူမများ၏ အကူအညီ ရရှိမည်။ အရေးကြီး ဆုံးဖြတ်ချက်များ ချရန်၊ အခွင့်အလမ်းသစ်များ စတင်ရန် အထူး သင့်တော်သော နေ့ ဖြစ်သည်။",
        "weekly": "ကံအထွတ်အထိပ် ရောက်နေသောရက် — အရေးကြီး ကိစ္စများကို ဤရက်တွင် စီစဉ်လုပ်ဆောင်ပါ။",
        "best": "အရေးကြီး ဆုံးဖြတ်ချက်များ ချရန်၊ လုပ်ငန်းသစ် စတင်ရန်",
        "avoid": "ရရှိလာသော အခွင့်အလမ်းကို လက်လွှတ် ဆုံးရှုံးခြင်း",
        "compat": "သင့်ဘဝကို အောင်မြင်မှုဆီ တွန်းတင်ပေးမည့် အဖော်မွန် ဖြစ်သည်။",
        "yearly": "ဤနှစ်သည် သင့်ဘဝတွင် ကံအထွတ်အထိပ် ရောက်မည့် နှစ် ဖြစ်သည်။ အဓိပတိ ဂြိုဟ်စားနေသောကြောင့် လုပ်ငန်းဆောင်တာများ အောင်မြင်ပြီး ရာထူးတိုး၊ ဂုဏ်သိက္ခာ တက်မည်။ လူကြီးသူမများ၏ ထောက်ခံမှုဖြင့် အခွင့်အလမ်းကြီးများ ပေါ်ပေါက်လာမည်။ ငွေကြေး အရ ဝင်ငွေ တိုးပွားပြီး ရင်းနှီးမြှုပ်နှံမှုများ အကျိုးရှိမည်။ ကျန်းမာရေး ကောင်းမွန်သော်လည်း အလုပ်များ၍ ပင်ပန်းခြင်းကြောင့် အနားယူရန် မမေ့ပါနှင့်။ ဤနှစ်တွင် စတင်ထားသော လုပ်ငန်းများသည် ရေရှည် အောင်မြင်မှု၏ အခြေခံ ဖြစ်လာမည်။"},
    "ရာဇ": {
        "trait": "ဂုဏ်သိက္ခာ၊ ရာထူးနှင့် လူကြီးများ၏ အကူအညီ", "score": 94,
        "daily": "ဂုဏ်သိက္ခာ တက်မည့် နေ့ ဖြစ်သည်။ အထက်လူကြီးများ၊ မိတ်ဆွေကောင်းများ၏ ထောက်ခံမှု ရရှိပြီး မျက်နှာ ပွင့်လန်းမည်။ အင်တာဗျူး၊ အစည်းအဝေး၊ အခွင့်အလမ်း တောင်းဆိုမှုများ အတွက် ကောင်းသော နေ့ ဖြစ်သည်။",
        "weekly": "လူကြီးများ၏ အကူအညီ ရမည့်ရက် — တောင်းဆိုမှု၊ အစည်းအဝေး ပြုလုပ်ရန် ကောင်းသည်။",
        "best": "လူကြီးများနှင့် တွေ့ဆုံရန်၊ အခွင့်အလမ်း တောင်းဆိုရန်",
        "avoid": "မာန ထောင်လွှားခြင်း၊ လူကြီးများနှင့် အငြင်းပွားခြင်း",
        "compat": "သင့်ကို ဂုဏ်သိက္ခာ တက်စေပြီး အမြဲ ထောက်ခံပေးမည့် အဖော် ဖြစ်သည်။",
        "yearly": "ရာဇ ဂြိုဟ်စားသော ဤနှစ်တွင် ဂုဏ်သိက္ခာနှင့် လူမှု အဆင့်အတန်း မြင့်မားလာမည်။ အထက်လူကြီးများ၊ အာဏာပိုင်များနှင့် ဆက်ဆံရေး ကောင်းမွန်ပြီး အကူအညီများ ရရှိမည်။ အလုပ်အကိုင်၌ ရာထူးတက်ခြင်း၊ တာဝန်ကြီးများ ရရှိခြင်း ဖြစ်နိုင်သည်။ စာချုပ်စာတမ်း၊ အစိုးရ ကိစ္စများ အဆင်ပြေမည်။ အိမ်ထောင်ရေးနှင့် လူမှုရေးတွင် မျက်နှာ ပွင့်လန်းပြီး ပွဲလမ်းသဘင်များ များပြားမည်။ ငွေကြေး အဝင်အထွက် မှန်ကန်စွာ စီမံပါက နှစ်ကုန်တွင် စုဆောင်းမိနေမည်။"},
    "အထွန်း": {
        "trait": "တိုးတက်ကြီးပွားခြင်း၊ အရှိန်ရလာခြင်း", "score": 84,
        "daily": "တဖြည်းဖြည်း တိုးတက်လာမည့် နေ့ ဖြစ်သည်။ ကြိုးစားအားထုတ်မှုများ၏ အသီးအပွင့်ကို စတင် မြင်တွေ့ရမည်။ စီးပွားရေးနှင့် သင်ယူလေ့လာရေး အတွက် ကောင်းသော နေ့ ဖြစ်သည်။",
        "weekly": "တိုးတက်မှု ရှိမည့်ရက် — လုပ်ငန်းသစ် စတင်ရန်၊ သင်ယူလေ့လာရန် ကောင်းသည်။",
        "best": "သင်ယူလေ့လာရန်၊ လုပ်ငန်း ချဲ့ထွင်ရန်",
        "avoid": "စိတ်လောပြီး အလျင်စလို လုပ်ဆောင်ခြင်း",
        "compat": "အတူတကွ တိုးတက်ကြီးပွားလာစေမည့် အဖော် ဖြစ်သည်။",
        "yearly": "အထွန်း ဂြိုဟ်စားသော ဤနှစ်သည် တဖြည်းဖြည်းချင်း တိုးတက်ကြီးပွားလာမည့် နှစ် ဖြစ်သည်။ အစပိုင်းတွင် နှေးကွေးသကဲ့သို့ ထင်ရသော်လည်း နှစ်လယ်မှ စတင်၍ လုပ်ငန်းများ အရှိန်ရလာမည်။ ပညာရေးနှင့် ကျွမ်းကျင်မှု တိုးတက်ရေး အတွက် အထူး ကောင်းသောနှစ် ဖြစ်သည်။ စီးပွားရေး၌ ချဲ့ထွင်မှုများ အကျိုးရှိပြီး ဝင်ငွေ တဖြည်းဖြည်း တိုးလာမည်။ ကျန်းမာရေး ပုံမှန် ကောင်းမွန်သည်။ စိတ်ရှည်ရှည်နှင့် ကြိုးစားအားထုတ်မှုသည် ဤနှစ် အောင်မြင်မှု၏ သော့ချက် ဖြစ်သည်။"},
    "သိုက်": {
        "trait": "စည်းစိမ်ဥစ္စာ၊ အိမ်ခြံမြေနှင့် တည်ငြိမ်မှု", "score": 88,
        "daily": "စည်းစိမ်ဥစ္စာ တိုးပွားမည့် သင်္ကေတ ရှိသည်။ ငွေကြေး ကိစ္စများ အဆင်ပြေပြီး အိမ်တွင်းရေး သာယာမည်။ ချွေတာ စုဆောင်းရန်၊ ပစ္စည်းဥစ္စာ ဝယ်ယူရန် ကောင်းသော နေ့ ဖြစ်သည်။",
        "weekly": "စည်းစိမ်ကံ ကောင်းသောရက် — ငွေကြေး ကိစ္စ၊ ပစ္စည်း ဝယ်ယူရန် ကောင်းသည်။",
        "best": "ငွေ စုဆောင်းရန်၊ ပစ္စည်းဥစ္စာ ဝယ်ယူရန်",
        "avoid": "ငွေ အလဟဿ သုံးဖြုန်းခြင်း",
        "compat": "စည်းစိမ် တည်ငြိမ်မှု ပေးပြီး အိမ်ထောင်ရေး ခိုင်မြဲစေမည့် အဖော် ဖြစ်သည်။",
        "yearly": "သိုက် ဂြိုဟ်စားသော ဤနှစ်တွင် စည်းစိမ်ဥစ္စာ တိုးပွားပြီး တည်ငြိမ်မှု ရရှိမည်။ အိမ်၊ ခြံ၊ မြေ စသော မရွေ့မပြောင်း ပစ္စည်းများ ဝယ်ယူရန်၊ စုဆောင်းရန် အထူး ကောင်းသောနှစ် ဖြစ်သည်။ ငွေကြေး စီမံခန့်ခွဲမှု ကောင်းမွန်ပြီး မမျှော်လင့်သော ဝင်ငွေများ ဝင်ရောက်နိုင်သည်။ မိသားစု အိမ်တွင်းရေး သာယာပြီး လူကြီးများ၏ ကျန်းမာရေး ကောင်းမွန်မည်။ လုပ်ငန်းတွင် အပြောင်းအလဲကြီး မလုပ်ဘဲ ရှိရင်းစွဲကို ခိုင်မာအောင် လုပ်ဆောင်ခြင်းက ပို၍ အကျိုးရှိမည်။"},
    "ပုတ္တိ": {
        "trait": "နာမည်ကောင်းနှင့် ကျော်ကြားမှု (အတင်းအဖျင်း သတိထားရန်)", "score": 64,
        "daily": "နာမည်ကောင်း ရရှိမည့် နေ့ ဖြစ်သော်လည်း အတင်းအဖျင်းနှင့် အငြင်းပွားမှုများ သတိထားရမည်။ စကားပြော ဆင်ခြင်ပြီး လူမှုရေး ကိစ္စများကို သတိနှင့် ကိုင်တွယ်ပါ။",
        "weekly": "နာမည်ကောင်း ရမည့်ရက် — သို့သော် စကားပြော အထူး ဆင်ခြင်ပါ။",
        "best": "လူမှုရေး လုပ်ငန်းများ၊ မိတ်ဆက် ကြော်ငြာခြင်း",
        "avoid": "အတင်းအဖျင်း ပြောဆိုခြင်း၊ သူများ ကိစ္စ ဝင်ပါခြင်း",
        "compat": "လူမှုရေး ပျော်ရွှင်မှု ပေးသော်လည်း အတင်းအဖျင်းနှင့် နားလည်မှုလွဲခြင်း သတိထားရမည့် အဖော် ဖြစ်သည်။",
        "yearly": "ပုတ္တိ ဂြိုဟ်စားသော ဤနှစ်တွင် နာမည်ကောင်း ရရှိပြီး လူသိများ ကျော်ကြားလာမည်။ လူမှုရေးနှင့် အများနှင့် ဆက်ဆံရသော လုပ်ငန်းများတွင် အောင်မြင်မည်။ သို့သော် ကျော်ကြားမှုနှင့်အတူ မနာလိုသူများ၏ အတင်းအဖျင်း၊ အပြောအဆိုများလည်း ရှိနိုင်သောကြောင့် စကားပြော ဆင်ခြင်ပါ။ စာချုပ်များ လက်မှတ်ထိုးရာတွင် သေချာ ဖတ်ရှု စစ်ဆေးပါ။ ငွေကြေး ပုံမှန် ရှိပြီး ကျန်းမာရေး အနည်းငယ် ဂရုစိုက်ရန် လိုသည်။ အပြောထက် အလုပ်ဖြင့် သက်သေပြခြင်းက ဤနှစ်အတွက် အကောင်းဆုံး ဖြစ်သည်။"},
    "မရဏ": {
        "trait": "ဆုံးရှုံးမှု၊ အတားအဆီးနှင့် ကျန်းမာရေး သတိ", "score": 36,
        "daily": "အတားအဆီး များနိုင်သော နေ့ ဖြစ်သည်။ ကျန်းမာရေးကို အထူး ဂရုစိုက်ပါ။ အရေးကြီး ဆုံးဖြတ်ချက်များနှင့် ရင်းနှီးမြှုပ်နှံမှုကြီးများကို တတ်နိုင်သမျှ နောက်ဆုတ်ထားသင့်သည်။ ယတြာကောင်း ပြုလုပ်ရန် အထူး သင့်တော်သော နေ့ ဖြစ်သည်။",
        "weekly": "သတိထားရမည့်ရက် — ကျန်းမာရေး ဂရုစိုက်ပြီး အရေးကြီး ဆုံးဖြတ်ချက်များ ရှောင်ပါ။",
        "best": "အနားယူရန်၊ ကျန်းမာရေး စစ်ဆေးရန်၊ ယတြာ ပြုလုပ်ရန်",
        "avoid": "ရင်းနှီးမြှုပ်နှံမှုကြီး ပြုလုပ်ခြင်း၊ ခရီးဝေး သွားခြင်း",
        "compat": "အခက်အခဲနှင့် နားလည်မှုလွဲခြင်း များနိုင်သောကြောင့် စိတ်ရှည်မှု အထူး လိုအပ်မည့် အဖော် ဖြစ်သည်။",
        "yearly": "မရဏ ဂြိုဟ်စားသော ဤနှစ်တွင် သတိနှင့် ဆင်ခြင်၍ နေထိုင်ရန် လိုအပ်သည်။ ဆုံးရှုံးမှု၊ အတားအဆီးများ ကြုံတွေ့နိုင်သောကြောင့် ရင်းနှီးမြှုပ်နှံမှုကြီးများနှင့် အကြွေးယူခြင်းများကို ရှောင်ကြဉ်ပါ။ ကျန်းမာရေးကို အထူး ဂရုစိုက်ပြီး ပုံမှန် ဆေးစစ်မှု ပြုလုပ်ပါ။ ခရီးသွားလာရာတွင် သတိထားပါ။ သို့သော် ဤနှစ်သည် အကျပ်အတည်းချည်းသာ မဟုတ်ပါ — စိတ်ရှည်စွာ ကြိုးစားပြီး ယတြာကောင်းများ ပုံမှန် ပြုလုပ်ပါက အခက်အခဲများကို ကျော်လွှားနိုင်မည်။ ကုသိုလ်ကောင်းမှု များများ ပြုလုပ်ခြင်းသည် ဤနှစ်၏ အကောင်းဆုံး အကာအကွယ် ဖြစ်သည်။"},
    "ဘင်္ဂ": {
        "trait": "ပျက်စီး ပြောင်းလဲမှုနှင့် အသစ် ပြန်စရန် အခွင့်အလမ်း", "score": 30,
        "daily": "ပြောင်းလဲမှုများ ကြုံရနိုင်သော နေ့ ဖြစ်သည်။ အစီအစဉ်ဟောင်းများ ပျက်ယွင်းနိုင်သော်လည်း အသစ် ပြန်စရန် အခွင့်အလမ်း ပေါ်လာမည်။ စိတ်ရှည်ရှည်ထားပြီး အလျင်စလို မလုပ်ပါနှင့်။",
        "weekly": "ပြောင်းလဲမှု ရှိနိုင်သောရက် — စိတ်ရှည်စွာ နေပြီး အလျင်စလို မလုပ်ပါနှင့်။",
        "best": "အဟောင်းများ ရှင်းလင်းရန်၊ အစီအစဉ်သစ် ရေးဆွဲရန်",
        "avoid": "အလျင်စလို ဆုံးဖြတ်ခြင်း၊ အငြင်းပွားခြင်း",
        "compat": "အပြောင်းအလဲ များနိုင်သော ဆက်ဆံရေး ဖြစ်ပြီး အပြန်အလှန် ညှိနှိုင်းမှု အထူး လိုအပ်သည်။",
        "yearly": "ဘင်္ဂ ဂြိုဟ်စားသော ဤနှစ်သည် ပြောင်းလဲမှုကြီးများ ဖြစ်ပေါ်နိုင်သော နှစ် ဖြစ်သည်။ အလုပ်အကိုင်၊ နေရပ်လိပ်စာ၊ လူနေမှု ပုံစံများ ပြောင်းလဲနိုင်သည်။ အဟောင်းများ ပျက်ယွင်းခြင်းသည် အသစ်များ စတင်ရန် အခွင့်အလမ်း ဖြစ်လာနိုင်သောကြောင့် စိတ်ဓာတ် မကျပါနှင့်။ ငွေကြေး အသုံးအနှုန်း ချွေတာပြီး အရံငွေကြေး ထားရှိပါ။ အငြင်းပွားမှုနှင့် တရားရေး ကိစ္စများကို ရှောင်ကြဉ်ပါ။ နှစ်ကုန်ပိုင်းတွင် အခြေအနေ တဖြည်းဖြည်း တည်ငြိမ်လာမည်။ ယတြာချေ၍ ကုသိုလ် ပြုလုပ်ခြင်းဖြင့် ဤနှစ်ကို အဆင်ပြေစွာ ကျော်ဖြတ်နိုင်သည်။"},
}

MM_MONTHS = {1: "တန်ခူး", 2: "ကဆုန်", 3: "နယုန်", 4: "ဝါဆို", 5: "ဝါခေါင်",
             6: "တော်သလင်း", 7: "သီတင်းကျွတ်", 8: "တန်ဆောင်မုန်း", 9: "နတ်တော်",
             10: "ပြာသို", 11: "တပို့တွဲ", 12: "တပေါင်း"}
GREG_MONTHS = ["ဇန်နဝါရီ", "ဖေဖော်ဝါရီ", "မတ်", "ဧပြီ", "မေ", "ဇွန်",
               "ဇူလိုင်", "ဩဂုတ်", "စက်တင်ဘာ", "အောက်တိုဘာ", "နိုဝင်ဘာ", "ဒီဇင်ဘာ"]

TIME_PERIODS = {
    "morning": {"label": "မနက်", "range": "နံနက် ၆:၀၀ – နေ့လည် ၁၂:၀၀"},
    "afternoon": {"label": "နေ့လည်", "range": "နေ့လည် ၁၂:၀၀ – ညနေ ၆:၀၀"},
    "night": {"label": "ည", "range": "ညနေ ၆:၀၀ – သန်းခေါင် ၁၂:၀၀"},
    "after_midnight": {"label": "သန်းခေါင်ကျော်", "range": "သန်းခေါင် ၁၂:၀၀ – နံနက် ၆:၀၀"},
}

# (display label, value) pairs for the Gradio dropdown — Gradio takes
# the first element as the shown name and the second as the value.
PERIOD_CHOICES = [(f"{v['label']} — {v['range']}", k) for k, v in TIME_PERIODS.items()]

DISCLAIMER = (
    "⚠️ ဒါက မြန်မာ ရိုးရာ မဟာဘုတ် တွက်နည်းအတိုင်း တွက်ချက်ထားတဲ့ အခမဲ့ "
    "သင်ယူလေ့လာရန် / အပျော်တမ်း ဇာတာ ဖြစ်ပါတယ်။ အနာဂတ်ကို အာမခံချက် "
    "ပေးတာ မဟုတ်ပါ၊ ငွေကြေး/ကျန်းမာရေး/အလုပ်အကိုင် ဆုံးဖြတ်ချက်တွေ "
    "ချရာမှာ ဒီဇာတာကို တစ်ခုတည်း အားကိုးပြီး မဆုံးဖြတ်ပါနဲ့။ "
    "ဒီမှာ ဗေဒင် အခကြေးငွေ ဟောစာတမ်း မရောင်းပါ — ကျွန်ုပ်တို့က "
    "ပရော်ဖက်ရှင်နယ် ဗေဒင်ဆရာ မဟုတ်ပါ။"
)


class BaydinError(Exception):
    pass


# ---------------------------------------------------------------- helpers

_MM_DIGITS = "၀၁၂၃၄၅၆၇၈၉"


def mm_digits(n):
    """Western digits -> Myanmar digits (like the Baydin app's mm())."""
    return str(n).replace("0", "၀").replace("1", "၁").replace("2", "၂") \
        .replace("3", "၃").replace("4", "၄").replace("5", "၅") \
        .replace("6", "၆").replace("7", "၇").replace("8", "၈").replace("9", "၉")


def _norm_digits(s):
    return re.sub(r"[၀-၉]", lambda m: str(_MM_DIGITS.index(m.group(0))), s or "")


def parse_dob(text):
    """Parse a birth date. Accepts YYYY-MM-DD, DD-MM-YYYY and DD/MM/YYYY
    (Western or Myanmar digits). Year must be 1920-2100, like the
    Baydin app. Returns a datetime.date; raises BaydinError otherwise."""
    raw = _norm_digits((text or "")).strip()
    if not raw:
        raise BaydinError("မွေးရက် ထည့်ပေးပါ။ (ဥပမာ: 1991-09-19)")
    parts = re.split(r"[-/]", raw)
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        raise BaydinError(
            "ရက်စွဲ ပုံစံ မှားနေပါတယ် — YYYY-MM-DD ပုံစံနဲ့ ရေးပေးပါ။ (ဥပမာ: 1991-09-19)")
    nums = [int(p) for p in parts]
    if len(parts[0]) == 4:
        y, m, d = nums
    else:
        d, m, y = nums
    if not (1920 <= y <= 2100):
        raise BaydinError("ခုနှစ်က ၁၉၂၀ မှ ၂၁၀၀ အတွင်း ဖြစ်ရပါမယ်။")
    try:
        return date(y, m, d)
    except ValueError:
        raise BaydinError(
            "ရက်စွဲ မှန်ကန်စွာ မရှိပါ — ရက်၊ လ၊ ခုနှစ်ကို ပြန်စစ်ပေးပါ။ "
            "(ဥပမာ: ၁၉ ရက်၊ ၉ လ၊ ၁၉၉၁ ခုနှစ်)")


def build_chart(birth_my_year, birth_day_num):
    """Mahabote chart: returns {numToHouse, houseToNum, birthHouse, R}."""
    R = birth_my_year % 7
    start = 7 if R == 0 else R
    idx = CYCLE.index(start)
    num_to_house, house_to_num = {}, {}
    for i in range(7):
        num = CYCLE[(idx + i) % 7]
        num_to_house[num] = HOUSES[i]
        house_to_num[HOUSES[i]] = num
    return {"numToHouse": num_to_house, "houseToNum": house_to_num,
            "birthHouse": num_to_house[birth_day_num], "R": R}


def _period_info(period):
    return TIME_PERIODS.get(period) or TIME_PERIODS["morning"]


def make_person(birth_date, period="morning"):
    """Person dict from a datetime.date + birth time period id.

    Traditional rules (verified against Burmese Wikipedia "Mahabote"
    and the eight-day-week sources):
    - Wednesday is split at NOON: born 12:00-24:00 (afternoon or
      night period) is Rahu; born before noon is Mercury. A Rahu
      birth keeps Wednesday's Mahabote house (day num 4) and takes
      Rahu as its planet/animal/direction.
    - After-midnight births (00:00-06:00) count from sunrise
      (the Myanmar calendar day begins at sunrise), so the
      effective day is the PREVIOUS weekday, and the Myanmar birth
      year is taken from that previous date as well.
    """
    p_info = _period_info(period)
    raw_jdn = g2j(birth_date.year, birth_date.month, birth_date.day)
    adjusted = (period == "after_midnight")
    eff_jdn = raw_jdn - 1 if adjusted else raw_jdn
    wd = js_weekday(eff_jdn)
    raw_wd = js_weekday(raw_jdn)
    base = DAYDATA[wd]
    rahu = (wd == 3 and period in ("afternoon", "night"))
    day = RAHU if rahu else base
    mm_birth = j2m(eff_jdn)
    chart = build_chart(mm_birth["my"], base["num"])
    return {
        "date": birth_date, "jdn": raw_jdn, "effJdn": eff_jdn,
        "wd": wd, "rawWd": raw_wd, "base": base, "day": day,
        "rahu": rahu, "period": p_info, "period_id": period,
        "adjusted": adjusted, "mmBirth": mm_birth,
        "birthMyYear": mm_birth["my"], "chart": chart,
        "birthHouse": chart["birthHouse"], "birthNum": base["num"],
    }


def mm_month_name(mobj):
    # Late months (mmt == 1): days of Tagu/Kason before the April New
    # Year belong to the old year — Late Tagu / Late Kason, NOT Tagu /
    # Kason (yan9a/mmcal: month 13 = Late Tagu, month 14 = Late Kason).
    if mobj.get("mmt") == 1:
        if mobj["mm"] == 1:
            return "နှောင်းတန်ခူး"
        if mobj["mm"] == 2:
            return "နှောင်းကဆုန်"
    if mobj["mm"] == 0:
        return "ပထမဝါဆို"
    if mobj["mm"] == 4 and mobj["myt"] > 0:
        return "ဒုတိယဝါဆို"
    return MM_MONTHS[mobj["mm"]]


def mm_phase_text(mobj):
    if mobj["mp"] == 0:
        return f"လဆန်း {mm_digits(mobj['fd'])} ရက်"
    if mobj["mp"] == 1:
        return "လပြည့်နေ့"
    if mobj["mp"] == 2:
        return f"လဆုတ် {mm_digits(mobj['fd'])} ရက်"
    return "လကွယ်နေ့"


def myanmar_age(person, today=None):
    today = today or date.today()
    return j2m(g2j(today.year, today.month, today.day))["my"] - person["birthMyYear"]


def today_house(person, today=None):
    """Which Mahabote house today's weekday number falls in."""
    today = today or date.today()
    t_num = DAYDATA[js_weekday(g2j(today.year, today.month, today.day))]["num"]
    return person["chart"]["numToHouse"][t_num], t_num


# ---------------------------------------------------------------- reading

def format_reading(person, name="", today=None):
    """Full Burmese reading as Markdown (same content as the Baydin
    app's profile: chips, Mahabote chart grid, today's house)."""
    today = today or date.today()
    info = HOUSE_INFO[person["birthHouse"]]
    age = myanmar_age(person, today)
    t_house, t_num = today_house(person, today)
    t_info = HOUSE_INFO[t_house]
    mm = person["mmBirth"]
    title_name = (name.strip() + " ၏ ") if name and name.strip() else "မိမိ၏ "
    d = person["date"]
    lines = []
    lines.append(f"## 🔮 {title_name}မဟာဘုတ် ဇာတာ")
    lines.append("")
    lines.append(f"**မွေးနေ့:** {mm_digits(d.day)} {GREG_MONTHS[d.month - 1]} {mm_digits(d.year)} "
                 f"({person['day']['name']}နေ့)")
    lines.append(f"**မြန်မာ မွေးသက္ကရာဇ်:** {mm_digits(mm['my'])} ခုနှစ်၊ "
                 f"{mm_month_name(mm)} {mm_phase_text(mm)}")
    lines.append(f"**မြန်မာအသက်:** {mm_digits(age)} နှစ်")
    lines.append(f"**နေ့နံ:** {mm_digits(person['birthNum'])} · "
                 f"**ဂြိုဟ်:** {person['day']['planet']} · "
                 f"**တိရစ္ဆာန်:** {person['day']['animal']} · "
                 f"**အရပ်:** {person['day']['dir']} · "
                 f"**အရောင်:** {person['day']['color']}")
    lines.append(f"**ဖွားဇာတာ:** {person['birthHouse']}ဖွား — {info['trait']}")
    if person["adjusted"]:
        lines.append(f"ℹ️ သန်းခေါင်ကျော် မွေးဖွားသောကြောင့် နေ့ထွက် တွက်နည်းအရ "
                     f"{DAYDATA[person['rawWd']]['name']}နေ့ အစား ရှေ့နေ့ ဖြစ်သော "
                     f"{person['base']['name']}နေ့နံ ကို ယူ၍ တွက်ချက်ထားသည်။")
    if person["rahu"]:
        lines.append(f"ℹ️ ဗုဒ္ဓဟူးနေ့ {person['period']['label']} "
                     f"(နေ့လည် ၁၂ နာရီ နောက်ပိုင်း) မွေးဖွားသောကြောင့် **ရာဟုဖွား** "
                     f"ဖြစ်သည် — တိရစ္ဆာန် အစွယ်မဲ့ဆင်၊ အရပ် အနောက်မြောက်။")
    lines.append("")
    lines.append("### ဖွားဇာတာ အကျဉ်း")
    lines.append(info["daily"])
    lines.append(f"**လုပ်သင့်တာ:** {info['best']} · **ရှောင်ရန်:** {info['avoid']}")
    lines.append("")
    lines.append("### မဟာဘုတ် ဇာတာကွက်")
    lines.append("| အိမ် | နေ့ | နံ | မှတ်ချက် |")
    lines.append("|---|---|---|---|")
    for house in HOUSES:
        num = person["chart"]["houseToNum"][house]
        dd = DAYDATA[NUM2DAY[num]]
        mark = ""
        if num == person["birthNum"]:
            mark += "⭐ ဖွားဇာတာ"
        if num == t_num:
            mark += (" " if mark else "") + "📍 ယနေ့"
        lines.append(f"| {house} | {dd['name']} | {mm_digits(num)} | {mark} |")
    lines.append("")
    lines.append(f"### ယနေ့ — {t_house} အိမ်")
    lines.append(t_info["daily"])
    lines.append("")
    lines.append("---")
    lines.append(DISCLAIMER)
    return "\n".join(lines)


def baydin_reading(dob_text, period="morning", name="", today=None):
    """Parse DOB, build the person, return the Markdown reading."""
    birth_date = parse_dob(dob_text)
    person = make_person(birth_date, period or "morning")
    return format_reading(person, name=name, today=today)
