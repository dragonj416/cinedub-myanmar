"""Baydin tools ported from the owner's Baydin web app
(~/workspace/baydin-web/index.html) into CineDub.

All chart / Mahabote math reuses core/baydin.py (verified correct —
formula house = (MyanmarYear - weekdayCode) % 7, Wednesday Rahu from
noon, after-midnight sunrise rule, Late Tagu / Late Kason). The
feature logic below (readings, calendar, compatibility, naming,
trade, lottery, dreams, number luck, career, travel, gatha/paritta)
is a faithful Python port of the same app's JavaScript; the content
texts live in core/baydin_data.py.

Pure calculation only — no API key, no network. Free learning /
entertainment use only: no paid readings, no guarantees, no expert
claim (see core/baydin.py DISCLAIMER).
"""
import math
import os
import random
import re
from datetime import date

from PIL import Image, ImageDraw, ImageFont

from core import baydin
from core import baydin_data as data

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO_DIR = os.path.join(BASE_DIR, "assets", "audio")
FONTS_DIR = os.path.join(BASE_DIR, "assets", "fonts")

# Day-number (1=Sun .. 7=Sat) -> lucky-colour swatch, as in the web app.
DAY_SWATCH = {1: "#d9a441", 2: "#f2f2f2", 3: "#c93a2e", 4: "#3f9e4d",
              5: "#e8c33a", 6: "#e88bb0", 7: "#2b3a8f"}
RAHU_SWATCH = "#7a5230"

# Counting order used by the number-luck check (same list as
# core/baydin.py HOUSES): ဘင်္ဂ(1) … အဓိပတိ(7).
COUNT_HOUSES = baydin.HOUSES


def _js_round(x):
    """JS Math.round: halves round up."""
    return math.floor(x + 0.5)


_MY_DIGITS = "၀၁၂၃၄၅၆၇၈၉"


def normalize_digits(s):
    """Myanmar digits -> Western digits (the web app's normalizeDigits)."""
    return "".join(str(_MY_DIGITS.index(c)) if c in _MY_DIGITS else c
                   for c in s)


# ---------------------------------------------------------------- calendar core

def j2g(jdn):
    """Julian Day Number -> Gregorian (year, month, day). Port of the
    web app's j2g (same algorithm as mmcal)."""
    j = jdn - 1721119
    y = math.floor((4 * j - 1) / 146097)
    j = 4 * j - 1 - 146097 * y
    d = math.floor(j / 4)
    j = math.floor((4 * d + 3) / 1461)
    d = 4 * d + 3 - 1461 * j
    d = math.floor((d + 4) / 4)
    m = math.floor((5 * d - 3) / 153)
    d = 5 * d - 3 - 153 * m
    d = math.floor((d + 5) / 5)
    y = 100 * y + j
    if m < 10:
        m += 3
    else:
        m -= 9
        y += 1
    return y, m, d


def greg_text(jdn):
    """e.g. ၁၉ စက်တင်ဘာ ၁၉၉၁ (Myanmar digits, like the web app)."""
    y, m, d = j2g(jdn)
    return f"{baydin.mm_digits(d)} {baydin.GREG_MONTHS[m - 1]} {baydin.mm_digits(y)}"


def mm_full_date(jdn):
    """e.g. ၁၃၅၃ ခုနှစ်၊ တော်သလင်း လဆုတ် ၆ ရက်."""
    o = baydin.j2m(jdn)
    return f"{baydin.mm_digits(o['my'])} ခုနှစ်၊ {baydin.mm_month_name(o)} {baydin.mm_phase_text(o)}"


def mm_phase_short(mobj):
    if mobj["mp"] == 0:
        return f"ဆန်း {baydin.mm_digits(mobj['fd'])}"
    if mobj["mp"] == 1:
        return "လပြည့်"
    if mobj["mp"] == 2:
        return f"ဆုတ် {baydin.mm_digits(mobj['fd'])}"
    return "လကွယ်"


def is_sabbath(mobj):
    """Uposatha day: full moon, new moon, or the 8th waxing/waning."""
    return mobj["mp"] == 1 or mobj["mp"] == 3 or mobj["fd"] == 8


def today_jdn(today=None):
    today = today or date.today()
    return baydin.g2j(today.year, today.month, today.day)


def age_lord_num(person, age):
    """Age-lord day number: the CYCLE advances one step per year of age."""
    steps = max(0, age - 1)
    idx = baydin.CYCLE.index(person["birthNum"])
    return baydin.CYCLE[(idx + steps) % 7]


def today_house_of(person, today=None):
    """Today's weekday number and the house it falls in for this person."""
    tj = today_jdn(today)
    t_num = baydin.DAYDATA[baydin.js_weekday(tj)]["num"]
    return {"jdn": tj, "t_num": t_num,
            "house": person["chart"]["numToHouse"][t_num]}


def is_bad_house(house):
    return house in ("မရဏ", "ဘင်္ဂ")


def _house_badge(house):
    if house in ("အဓိပတိ", "ရာဇ"):
        return " ⭐ အထူး ကောင်း"
    if is_bad_house(house):
        return " ⚠️ သတိထားရန်"
    return " ✅ ကောင်း"


# ---------------------------------------------------------------- daily lucky + readings

def lucky_number_for(person, today=None):
    t = today_house_of(person, today)
    h_idx = baydin.HOUSES.index(t["house"])
    b, tn = person["birthNum"], t["t_num"]
    n = (b * 10 + tn * 3 + h_idx * 7 + b + tn) % 100
    return {"num": n, "house": t["house"], "t_num": tn, "jdn": t["jdn"]}


def daily_lucky_text(person, today=None):
    """The 'today's luck' panel from the web app's home view."""
    tj = today_jdn(today)
    t_day = baydin.DAYDATA[baydin.js_weekday(tj)]
    lk = lucky_number_for(person, today)
    info = baydin.HOUSE_INFO[lk["house"]]
    lines = [
        "## 🍀 ယနေ့ ကံကောင်း အချက်အလက်များ",
        "",
        f"- **ကံကောင်း ဂဏန်း:** {baydin.mm_digits(f'{lk['num']:02d}')}",
        f"- **ကံကောင်း အရောင်:** {t_day['color']}",
        f"- **ကံကောင်း အရပ်:** {t_day['dir']} ({t_day['name']} အရပ်)",
        f"- **ယနေ့ ကျရောက်ရာ အိမ်:** {lk['house']} — {info['trait']}",
        f"- **ယနေ့ အကောင်းဆုံး လုပ်ဆောင်ရန်:** {info['best']}",
        f"- **ယနေ့ ရှောင်ရန်:** {info['avoid']}",
    ]
    return "\n".join(lines)


def reading_daily(person, today=None):
    t = today_house_of(person, today)
    tj = t["jdn"]
    wd = baydin.js_weekday(tj)
    info = baydin.HOUSE_INFO[t["house"]]
    day = baydin.DAYDATA[wd]
    lines = [
        f"### တစ်ရက်စာ ဟောစာတမ်း — {day['name']}နေ့",
        "",
        f"{greg_text(tj)} · {mm_full_date(tj)}",
        "",
        f"ယနေ့ နေ့နံ ({day['planet']}ဂြိုဟ်) သည် သင့်ဇာတာတွင် **{t['house']}** အိမ်၌ ကျရောက်နေသည်။{_house_badge(t['house'])}",
        "",
        info["daily"],
    ]
    if is_bad_house(t["house"]):
        lines.append("")
        lines.append("ယနေ့ အတွက် ယတြာ အကြံပြုချက် — **ယတြာ** အပိုင်းတွင် ကြည့်ရှုပါ။")
    return "\n".join(lines)


def reading_weekly(person, today=None):
    tj = today_jdn(today)
    rows = []
    best_days = []
    for i in range(7):
        j = tj + i
        w = baydin.js_weekday(j)
        d = baydin.DAYDATA[w]
        h = person["chart"]["numToHouse"][d["num"]]
        inf = baydin.HOUSE_INFO[h]
        is_best = h in ("အဓိပတိ", "ရာဇ")
        if is_best:
            best_days.append(d["name"])
        rows.append(
            f"- **{d['name']}** ({greg_text(j)} · {mm_full_date(j)}) — **{h}**"
            + (" ⭐ အကောင်းဆုံးရက်" if is_best else "")
            + (" ⚠️ သတိထားရန်" if is_bad_house(h) else "")
            + f"\n  {inf['weekly']}"
        )
    lines = [
        "### တစ်ပတ်စာ ဟောစာတမ်း",
        "",
        "ယနေ့မှ စတင်၍ ရက် ၇ ရက် အတွက် နေ့နံ ကျရောက်ရာ အိမ် အလိုက် ဟောစာတမ်း ဖြစ်သည်။",
        "",
    ]
    if best_days:
        lines.append(f"ဤအပတ်၏ အကောင်းဆုံးရက် — **{'၊ '.join(best_days)}**")
        lines.append("")
    lines.extend(rows)
    return "\n".join(lines)


def _year_block(person, age_val, my_year, label):
    lord_num = age_lord_num(person, age_val)
    lord_day = baydin.DAYDATA[baydin.NUM2DAY[lord_num]]
    h = person["chart"]["numToHouse"][lord_num]
    inf = baydin.HOUSE_INFO[h]
    return (
        f"### {label} — {baydin.mm_digits(my_year)} ခုနှစ် (အသက် {baydin.mm_digits(age_val)} နှစ်)\n\n"
        f"အသက်နံ ဂြိုဟ် — **{lord_day['planet']}** ({lord_day['name']}နေ့နံ) သည် **{h}** အိမ်၌ ကျရောက်နေသည်။{_house_badge(h)}\n\n"
        f"{inf['yearly']}"
    )


def reading_yearly(person, today=None):
    tj = today_jdn(today)
    cur_my = baydin.j2m(tj)["my"]
    age = cur_my - person["birthMyYear"]
    return "\n\n".join([
        "### တစ်နှစ်တာ ပေါစာတမ်း",
        "အသက်နံ ဂြိုဟ် လည်ပတ်မှုအပေါ် အခြေခံ၍ တွက်ချက်ထားသည်။",
        _year_block(person, age, cur_my, "ယခုနှစ်"),
        "---",
        _year_block(person, age + 1, cur_my + 1, "နောက်နှစ်"),
    ])


def yadaya_text(person, today=None):
    t = today_house_of(person, today)
    tj = t["jdn"]
    cur_my = baydin.j2m(tj)["my"]
    age = cur_my - person["birthMyYear"]
    lord_num = age_lord_num(person, age)
    year_house = person["chart"]["numToHouse"][lord_num]
    lines = [
        "### ယတြာ ကုသိုလ်များ",
        "",
        f"မိမိ မွေးနေ့ ဘုရားထောင့် — **{person['day']['dir']} အရပ်**၊ **{person['day']['animal']}** ရုပ်တု ရှိရာ ထောင့်တွင် ကုသိုလ် ပြုလုပ်ပါ။",
        "",
        f"- မိမိ မွေးနေ့နေ့ နံနက်ပိုင်းတွင် စေတီဘုရား၌ မွေးနေ့ ထောင့်သို့ သွားရောက်၍ ရေချမ်း {baydin.mm_digits(person['birthNum'])} ခွက် ကပ်လှူပါ။",
        "- ပန်း၊ ဖယောင်းတိုင် (ဆီမီး)၊ အမွှေးတိုင် တို့ကို ကပ်လှူ ပူဇော်ပါ။",
        f"- မိမိ အသက် အရေအတွက် အလိုက် ငွေ သို့မဟုတ် ဆွမ်း အလှူ ပြုလုပ်ပါ (အသက် {baydin.mm_digits(age)} နှစ်)။",
        "- ဥပုသ်နေ့များတွင် ငါးပါးသီလ စောင့်ထိန်းပါ။",
        "",
        "### အခြား ကုသိုလ်ကောင်းမှုများ",
        "",
        "- ငှက် လွှတ်ခြင်း၊ ငါး လွှတ်ခြင်း ပြုလုပ်ပါ။",
        "- သံဃာတော်များအား ဆွမ်း၊ ဆေး၊ သင်္ကန်း လှူဒါန်းပါ။",
        "- လမ်းသွား တိရစ္ဆာန်များအား အစာ ကျွေးမွေးပါ။",
        "- သက်ကြီးရွယ်အိုများနှင့် မိဘများကို ပြုစု စောင့်ရှောက်ပါ။",
    ]
    if is_bad_house(t["house"]):
        lines += [
            "",
            f"### ယနေ့ အထူး ယတြာ — ယနေ့ နေ့နံ {t['house']} အိမ် ကျရောက်",
            "",
            "- ယနေ့တွင် ငါး သို့မဟုတ် ငှက် လွှတ်၍ ကုသိုလ် ပြုလုပ်ပါ။",
            "- ဆေးရုံ၊ ဆေးခန်းများသို့ ဆေးဝါး အလှူ ပြုလုပ်ပါ (မရဏ ကာလ အတွက် အထူး ကောင်းသည်)။",
            "- မွေးနေ့ ဘုရားထောင့်တွင် ဆီမီး ပူဇော်၍ ဆုတောင်းပါ။",
        ]
    if is_bad_house(year_house):
        lines += [
            "",
            f"### ယခုနှစ် အထူး ယတြာ — အသက်နံ {year_house} အိမ် ကျရောက်",
            "",
            "- စေတီဘုရား ပြုပြင်မွမ်းမံရန် သို့မဟုတ် လမ်း ခင်းရန် အလှူ ပါဝင် ပြုလုပ်ပါ။",
            "- လစဉ် ဥပုသ်နေ့တိုင်း ရှစ်ပါးသီလ စောင့်ထိန်းပါ။",
            "- အပင် စိုက်ပျိုးခြင်း၊ ရေတွင်းရေကန် အလှူ စသော ရေရှည် ကုသိုလ်များ ပြုလုပ်ပါ။",
            "- မွေးနေ့ ရောက်တိုင်း သံဃာတော်များအား ဆွမ်းကပ် လှူဒါန်းပါ။",
        ]
    return "\n".join(lines)


def reading_text(person, reading_type, today=None):
    """Dispatch to the daily / weekly / yearly / yadaya reading."""
    if reading_type == "weekly":
        return reading_weekly(person, today)
    if reading_type == "yearly":
        return reading_yearly(person, today)
    if reading_type == "yadaya":
        return yadaya_text(person, today)
    return reading_daily(person, today)


# ---------------------------------------------------------------- calendar

def calendar_month(year, month, selected=None, today=None):
    """Render one Gregorian month as a Markdown grid + selected-day detail.

    Returns (grid_markdown, detail_markdown). `selected` is a JDN; if
    None, today is selected. Port of the web app's renderCalendar."""
    today = today or date.today()
    tj = today_jdn(today)
    first_jdn = baydin.g2j(year, month, 1)
    start_wd = baydin.js_weekday(first_jdn)  # 0=Sun
    leap = (year % 4 == 0 and year % 100 != 0) or year % 400 == 0
    days_in_month = [31, 29 if leap else 28, 31, 30, 31, 30,
                     31, 31, 30, 31, 30, 31][month - 1]
    last_jdn = first_jdn + days_in_month - 1
    o_first = baydin.j2m(first_jdn)
    o_last = baydin.j2m(last_jdn)
    sel = tj if selected is None else selected
    title = (
        f"## {baydin.GREG_MONTHS[month - 1]} {baydin.mm_digits(year)}\n\n"
        f"{baydin.mm_digits(o_first['my'])} ခုနှစ် · "
        f"{baydin.mm_month_name(o_first)}"
        + (f" – {baydin.mm_month_name(o_last)}" if o_last["mm"] != o_first["mm"] else "")
        + (f" · {baydin.mm_digits(o_last['my'])} ခုနှစ်" if o_last["my"] != o_first["my"] else "")
        + "\n"
    )
    header = "| နွေ | လာ | ဂါ | ဟူး | ကြာ | သော | စနေ |"
    sep = "|---|---|---|---|---|---|---|"
    cells = [""] * start_wd
    for d in range(1, days_in_month + 1):
        j = first_jdn + d - 1
        o = baydin.j2m(j)
        marks = ""
        if is_sabbath(o):
            marks += " 🟡ဥပုသ်"
        if o["mp"] == 1:
            marks += " 🌕"
        if o["mp"] == 3:
            marks += " 🌑"
        if j == tj:
            marks += " ★ယနေ့"
        if j == sel:
            marks += " 📍"
        month_name = f"<br>{baydin.mm_month_name(o)}" if o["md"] == 1 else ""
        cells.append(f"{baydin.mm_digits(d)}{month_name}<br>{mm_phase_short(o)}{marks}")
    while len(cells) % 7:
        cells.append("")
    rows = [title, header, sep]
    for i in range(0, len(cells), 7):
        rows.append("| " + " | ".join(cells[i:i + 7]) + " |")
    grid = "\n".join(rows)
    so = baydin.j2m(sel)
    swd = baydin.js_weekday(sel)
    detail = (
        f"**{baydin.DAYDATA[swd]['name']}နေ့** · {greg_text(sel)}\n\n"
        f"မြန်မာ ရက်စွဲ — **{mm_full_date(sel)}**"
        + ("  \n🟡 **ဥပုသ်နေ့**" if is_sabbath(so) else "")
        + (f"  \n{ baydin.mm_digits(so['my'])} ခုနှစ်သည် ဝါထပ်နှစ် ဖြစ်သည်။" if so["myt"] > 0 else "")
    )
    return grid, detail


# ---------------------------------------------------------------- day-sign strip

def strip_result(sign, today=None):
    """Quick fortune for one birth weekday (0..6 = Sun..Sat, or 'r' for
    Rahu) — the web app's home 'day-sign today strip'. The chart is
    built with the CURRENT Myanmar year as the seed year."""
    tj = today_jdn(today)
    cur_my = baydin.j2m(tj)["my"]
    today_num = baydin.DAYDATA[baydin.js_weekday(tj)]["num"]
    is_rahu = (sign == "r")
    day = baydin.RAHU if is_rahu else baydin.DAYDATA[sign]
    chart = baydin.build_chart(cur_my, day["num"])
    house = chart["numToHouse"][today_num]
    info = baydin.HOUSE_INFO[house]
    return "\n".join([
        f"### {day['name']}နေ့ဖွား — ယနေ့ ကံ",
        "",
        f"ယနေ့ နေ့နံသည် သင့်နေ့နံ အတွက် **{house}** အိမ်၌ ကျရောက်နေသည်။{_house_badge(house)}",
        "",
        info["weekly"],
        "",
        f"ယနေ့ အကောင်းဆုံး — **{info['best']}**  \nယနေ့ ရှောင်ရန် — {info['avoid']}",
    ])


# ---------------------------------------------------------------- compatibility

def compat_result(dob_a, period_a, dob_b, period_b):
    """Two persons' DOBs -> compatibility score / verdict / tip, exactly
    as the web app: each person's day in the other's chart, averaged
    HOUSE_INFO scores."""
    a = baydin.make_person(baydin.parse_dob(dob_a), period_a or "morning")
    b = baydin.make_person(baydin.parse_dob(dob_b), period_b or "morning")
    h_ab = a["chart"]["numToHouse"][b["birthNum"]]
    h_ba = b["chart"]["numToHouse"][a["birthNum"]]
    pct = _js_round((baydin.HOUSE_INFO[h_ab]["score"]
                     + baydin.HOUSE_INFO[h_ba]["score"]) / 2)
    if pct >= 90:
        verdict = "အလွန် ကိုက်ညီသည်"
        tip = ("နှစ်ဦး အပြန်အလှန် ကံအိမ်ကောင်းများ ကျရောက်နေသောကြောင့် အိမ်ထောင် "
               "ရေရှည် ခိုင်မြဲမည့် အတွဲ ဖြစ်သည်။ အတူတကွ စီးပွား လုပ်ဆောင်ခြင်းလည်း အကျိုးရှိမည်။")
    elif pct >= 75:
        verdict = "ကိုက်ညီမှု ကောင်းသည်"
        tip = ("အပြန်အလှန် နားလည်မှုနှင့် လေးစားမှု ထားရှိပါက ပျော်ရွှင်သော "
               "အိမ်ထောင်ရေး ဖြစ်လာမည်။ ငွေကြေး ကိစ္စများကို အတူတကွ စီမံပါ။")
    elif pct >= 55:
        verdict = "သင့်တင့်စွာ ကိုက်ညီသည်"
        tip = ("အချို့ ကိစ္စများတွင် သဘောထား ကွဲလွဲနိုင်သောကြောင့် စကားပြော "
               "ဆွေးနွေးမှုကို ဦးစားပေးပါ။ ဒေါသ ထွက်လွယ်သော ရက်များတွင် အငြင်းပွားမှု ရှောင်ပါ။")
    else:
        verdict = "သတိထား ညှိနှိုင်းရန် လိုအပ်သည်"
        tip = ("ကံအိမ် အားနည်းချက်များ ရှိသောကြောင့် အပြန်အလှန် စိတ်ရှည်မှုနှင့် "
               "နားလည်မှု အထူး လိုအပ်သည်။ နှစ်ဦးစလုံး၏ မွေးနေ့ ဘုရားထောင့်များတွင် "
               "အတူတကွ ကုသိုလ် ပြုလုပ်ခြင်းဖြင့် အတားအဆီးများ လျော့ပါးစေနိုင်သည်။")

    def _line(label, person, house_in_other, other_label):
        note = ""
        if person["adjusted"]:
            note += " · နေ့ထွက် တွက်နည်းအရ ရှေ့နေ့ နေ့နံကို ယူထားသည်"
        if person["rahu"]:
            note += " · ရာဟုဖွား"
        return (
            f"**{label} — {person['day']['name']}နေ့ဖွား ({person['birthHouse']}ဖွား)**  \n"
            f"မွေးချိန် — {person['period']['label']}{note}  \n"
            f"{other_label} ၏ နေ့နံသည် {label} ၏ ဇာတာတွင် **{house_in_other}** အိမ်၌ ကျရောက်နေသည်။  \n"
            f"{baydin.HOUSE_INFO[house_in_other]['compat']}"
        )

    return "\n\n".join([
        f"## 💕 ကိုက်ညီမှု — {baydin.mm_digits(pct)}%",
        f"**{verdict}**",
        "",
        _line("က (ပထမလူ)", a, h_ab, "ခ"),
        "",
        _line("ခ (ဒုတိယလူ)", b, h_ba, "က"),
        "",
        f"**အကြံပြုချက် —** {tip}",
        "",
        baydin.DISCLAIMER,
    ])


# ---------------------------------------------------------------- name check + baby naming

def group_key_of(person):
    return "3r" if person["rahu"] else str(person["wd"])


def find_group_of_letter(ch):
    for k, g in data.LETTER_GROUPS.items():
        if ch in g["letters"]:
            return k
    return None


def name_check(name, day_key):
    """Check whether a name's first letter fits the birth-weekday
    letter group (web app's name check)."""
    name = (name or "").strip()
    if not name:
        raise baydin.BaydinError("အမည် ထည့်ပေးပါ။")
    own = data.LETTER_GROUPS.get(str(day_key))
    if own is None:
        raise baydin.BaydinError("မွေးနေ့ ရွေးချယ်မှု မှားနေပါတယ်။")
    first = name[0]
    letters = " ".join(own["letters"])
    if first in own["letters"]:
        return (
            f"## ✅ ကိုက်ညီသည်\n\n"
            f"နာမည်၏ ပထမ အက္ခရာ **“{first}”** သည် {own['day']}နေ့ဖွားများအတွက် "
            f"သတ်မှတ်ထားသော အက္ခရာ အုပ်စု ({letters}) ထဲတွင် ပါဝင်သည်။ "
            f"ဤနာမည်သည် မွေးနေ့နံနှင့် ကိုက်ညီသည်။"
        )
    actual_key = find_group_of_letter(first)
    if actual_key:
        ag = data.LETTER_GROUPS[actual_key]
        return (
            f"## ❌ မကိုက်ညီပါ\n\n"
            f"နာမည်၏ ပထမ အက္ခရာ **“{first}”** သည် {ag['day']}နေ့ အက္ခရာ အုပ်စု "
            f"({' '.join(ag['letters'])}) ထဲမှ ဖြစ်သည်။ {own['day']}နေ့ဖွားအတွက် "
            f"ကိုက်ညီသော အက္ခရာများမှာ — **{letters}** တို့ဖြစ်သည်။"
        )
    return (
        f"## ❓ အက္ခရာ စာရင်းထဲတွင် မတွေ့ပါ\n\n"
        f"နာမည်၏ ပထမ အက္ခရာ **“{first}”** သည် အစဉ်အလာ အက္ခရာ အုပ်စု "
        f"စာရင်းထဲတွင် မတွေ့ရှိပါ။ {own['day']}နေ့ဖွားအတွက် အက္ခရာများမှာ — "
        f"**{letters}** တို့ဖြစ်သည်။"
    )


def _key_of_day_num(num, for_rahu_baby=False):
    if num == 4 and for_rahu_baby:
        return "3r"
    return str(baydin.NUM2DAY[num])


def baby_names_text(dob, period):
    """Full baby-naming report: birth details, primary letter group,
    lucky-house groups (Adipati/Yaza/Atun/Thike) and avoid letters
    (Marana/Binga) — exactly as the web app."""
    person = baydin.make_person(baydin.parse_dob(dob), period or "morning")
    key = group_key_of(person)
    g = data.LETTER_GROUPS[key]
    names = data.BABY_NAMES[key]

    def _col(title, arr):
        items = "\n".join(f"- **{n[0]}** — {n[1]}" for n in arr)
        return f"**{title}**\n\n{items}"

    def _cols(k):
        nm = data.BABY_NAMES[k]
        return _col("သားလေး အတွက်", nm["boys"]) + "\n\n" + _col("သမီးလေး အတွက်", nm["girls"])

    mo = person["mmBirth"]
    lines = [
        "## 👶 ကလေး၏ မွေးဖွားချက် အပြည့်အစုံ",
        "",
        f"- မြန်မာ မွေးရက်စွဲ — **{mm_full_date(person['effJdn'])}**",
        f"- မွေးနှစ် — **မြန်မာ သက္ကရာဇ် {baydin.mm_digits(mo['my'])} ခုနှစ်**",
        f"- မွေးလ — **{baydin.mm_month_name(mo)}လ**",
        f"- လအဆင့် — **{baydin.mm_phase_text(mo)}**",
        f"- မွေးရက် (အင်္ဂလိပ်) — **{greg_text(person['jdn'])}**",
        f"- မွေးချိန် ကာလ — **{person['period']['label']} ({person['period']['range']})**",
        f"- ထိရောက်သော နေ့နံ — **{person['day']['name']}**",
        f"- မဟာဘုတ် ဖွားဇာတာ — **{person['birthHouse']}ဖွား**",
        f"- ဂြိုဟ် / တိရစ္ဆာန် — **{person['day']['planet']} / {person['day']['animal']}**",
        "",
    ]
    if person["adjusted"]:
        lines.append(
            f"ℹ️ သန်းခေါင်ကျော် မွေးဖွားသောကြောင့် နေ့ထွက် တွက်နည်းအရ "
            f"{baydin.DAYDATA[person['rawWd']]['name']}နေ့ အစား ရှေ့နေ့ ဖြစ်သော "
            f"{person['base']['name']}နေ့နံ ကို ယူ၍ တွက်ချက်ထားသည်။")
        lines.append("")
    if person["rahu"]:
        lines.append(
            f"ℹ️ ဗုဒ္ဓဟူးနေ့ {person['period']['label']} "
            f"(နေ့လည် ၁၂ နာရီ နောက်ပိုင်း) မွေးဖွားသောကြောင့် **ရာဟုဖွား** ဖြစ်သည်။")
        lines.append("")
    lines += [
        "### အဓိက နာမည်များ — မိမိ မွေးနေ့နံ အက္ခရာ",
        "",
        f"မွေးနေ့နံ ({person['day']['name']}) အက္ခရာ အုပ်စု — {' · '.join(g['letters'])} "
        f"ဖြင့် အစပြုသော နာမည်များသည် ကလေးနှင့် အကိုက်ညီဆုံး ဖြစ်သည်။",
        "",
        _cols(key),
        "",
        "### ကံကောင်း အက္ခရာများ — အဓိပတိ · ရာဇ · အထွန်း · သိုက် အိမ်မှ နာမည်များ",
        "",
        "ကလေး၏ မဟာဘုတ် ဇာတာတွင် ကံကောင်းအိမ်များ၌ ကျရောက်နေသော နေ့နံများ၏ "
        "အက္ခရာများဖြင့် စသော နာမည်များလည်း ကံကောင်းစေသည်။",
        "",
    ]
    seen = {key}
    lucky_html = []
    for house in ["အဓိပတိ", "ရာဇ", "အထွန်း", "သိုက်"]:
        num = person["chart"]["houseToNum"][house]
        k2 = _key_of_day_num(num, False)
        if k2 in seen:
            continue
        seen.add(k2)
        lg = data.LETTER_GROUPS[k2]
        lday = baydin.DAYDATA[baydin.NUM2DAY[num]]
        lucky_html.append(
            f"**{house} အိမ် — {lday['name']}နေ့ အက္ခရာ {' · '.join(lg['letters'])}**\n\n"
            + _cols(k2)
        )
    if lucky_html:
        lines.append("\n\n".join(lucky_html))
    else:
        lines.append("မိမိ မွေးနေ့ အက္ခရာသည် ကံကောင်းအိမ်ထဲတွင် ပါဝင်ပြီးသား ဖြစ်သည်။")
    lines += ["", "### ရှောင်ရန် အက္ခရာများ — မရဏ · ဘင်္ဂ အိမ်", ""]
    for house in ["မရဏ", "ဘင်္ဂ"]:
        num = person["chart"]["houseToNum"][house]
        k3 = _key_of_day_num(num, False)
        ag = data.LETTER_GROUPS[k3]
        aday = baydin.DAYDATA[baydin.NUM2DAY[num]]
        lines.append(
            f"- **{house} အိမ်** — {aday['name']}နေ့ အက္ခရာများ "
            f"{' · '.join(ag['letters'])} ဖြင့် အစပြုသော နာမည်များကို ရှောင်ကြဉ်သင့်သည်။"
        )
    lines += [
        "",
        "နာမည် အပြည့်အစုံ ပေးရာတွင် မိသားစု အမည်၊ မျိုးရိုး အစဉ်အလာများနှင့်လည်း ညှိနှိုင်း ရွေးချယ်ပါ။",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- trade best-days

TRADE_RANK = {"သိုက်": 0, "ရာဇ": 0, "အဓိပတိ": 0, "အထွန်း": 1, "ပုတ္တိ": 2}
TRADE_LAND_DIRS = {
    "အရှေ့": "အရှေ့", "အနောက်": "အနောက်", "တောင်": "တောင်",
    "မြောက်": "မြောက်", "အရှေ့တောင်": "အရှေ့တောင်",
    "အရှေ့မြောက်": "အရှေ့မြောက်", "အနောက်တောင်": "အနောက်တောင်",
    "အနောက်မြောက်": "အနောက်မြောက်",
}


def trade_result(person, category, action, land_dir=None, today=None):
    """Best days to buy/sell a house/car/plot in the next 30 days, plus
    the land-entrance direction check. Port of the web app's renderTrade."""
    tj = today_jdn(today)
    days = []
    for i in range(30):
        j = tj + i
        num = baydin.DAYDATA[baydin.js_weekday(j)]["num"]
        days.append((j, person["chart"]["numToHouse"][num]))
    good = [d for d in days if d[1] in TRADE_RANK]
    good.sort(key=lambda d: (TRADE_RANK[d[1]], d[0]))
    avoid = [d for d in days if is_bad_house(d[1])]
    checks = data.TRADE_CHECKS.get(category)
    cat_label = checks["label"] if checks else category
    checks_line = ""
    if checks:
        c = checks["buy" if action == "buy" else "sell"]
        checks_line = (
            "\n\n### ဆောင်ရန် / ရှောင်ရန်\n\n" + "\n".join(f"- {x}" for x in c)
        )
    # NOTE: the web app's TRADE_REASON table has no entry for a
    # မရဏ / ဘင်္ဂ birth house (its page would render "undefined").
    # Fall back to a caution line instead of crashing.
    reason = data.TRADE_REASON[action].get(
        person["birthHouse"],
        "မွေးဖွား ဇာတာ အားနည်းသော အိမ်တွင် ကျရောက်နေသောကြောင့် အရောင်းအဝယ်တွင် "
        "အထူး သတိထားပါ။ ရက်ကောင်းကို သေချာ ရွေးချယ်၍ ကုသိုလ်ပြုပြီးမှ ဆောင်ရွက်ပါ။")
    lines = [
        f"## {cat_label} — {action} အတွက် အကောင်းဆုံး ရက်များ",
        "",
        f"ဖွားဇာတာ — **{person['birthHouse']}ဖွား**  \n{reason}",
        "",
        "### နောက် ရက် ၃၀ အတွင်း ရွေးချယ်ရမည့် ရက်များ",
        "",
    ]
    for j, h in good[:8]:
        lines.append(f"- **{greg_text(j)}** · {mm_full_date(j)} — {h} အိမ်")
    if avoid:
        lines.append("")
        lines.append("### ရှောင်ရမည့် ရက်များ")
        lines.append("")
        lines.append(
            "အောက်ပါ ရက်များသည် မရဏ / ဘင်္ဂ အိမ်တွင် ကျရောက်သော ရက်များ ဖြစ်သည်။ "
            "ဤရက်များတွင် အရောင်းအဝယ် မပြုလုပ်သင့်ပါ။")
        lines.append("")
        for j, h in avoid[:8]:
            lines.append(f"- {greg_text(j)} · {mm_full_date(j)} — {h} အိမ်")
    if land_dir and category == "land":
        lines += ["", "### မြေကွက် အဝင်ဝ အရပ် စစ်ဆေးချက်", ""]
        if land_dir in ("အနောက်တောင်", "အနောက်မြောက်"):
            danger = "စနေ" if land_dir == "အနောက်တောင်" else "ရာဟု"
            lines.append(
                f"⚠️ **အန္တရာယ် ရှိသည်** — အနောက်တောင် / အနောက်မြောက် အဝင်ဝ အရပ်သည် "
                f"**{danger}** အိမ်၏ ဂြိုဟ် အရပ် ဖြစ်သည်။ ဤအရပ်မှ ဝင်ရောက်သော "
                f"အိမ် / မြေကွက်များသည် အတားအဆီးများ ဖြစ်တတ်သည်။")
        elif land_dir == person["day"]["dir"]:
            lines.append(
                f"✅ **အထူး ကောင်း** — {land_dir} အရပ်သည် မိမိ မွေးနေ့နံ "
                f"({person['day']['name']}) ၏ အရပ် ဖြစ်သည်။ မိမိ၏ မွေးနေ့ အရပ်မှ "
                f"ဝင်ရောက်သော မြေကွက်သည် ကံကောင်း ချမ်းသာစေသည်။")
        else:
            lines.append(
                f"✅ **ကောင်းသည်** — {land_dir} အရပ်သည် မိမိ မွေးနေ့နံ "
                f"({person['day']['name']}) ၏ အရပ်နှင့် ဆန့်ကျင်ခြင်း မရှိပါ။ "
                f"အသုံးပြု၍ ရနိုင်သည်။")
    lines.append(checks_line)
    return "\n".join(lines)


# ---------------------------------------------------------------- lottery

def _biased_from(base, keep_prob, rng):
    out = []
    for ch in base:
        out.append(ch if rng.random() < keep_prob else str(rng.randrange(10)))
    return "".join(out)


def lottery_numbers(person, today=None):
    """2/3/6-digit numbers derived from the chart digits, exactly as the
    web app's chartNums."""
    t = today_house_of(person, today)
    b, tn = person["birthNum"], t["t_num"]
    h_idx = baydin.HOUSES.index(t["house"])
    d2 = (b * 10 + tn * 3 + h_idx * 7 + b + tn) % 100
    d3 = (b * 37 + tn * 53 + h_idx * 91 + b * tn) % 1000
    six = f"{d3:03d}{((b * 77 + tn * 31 + h_idx * 17) % 1000):03d}"
    return {"d2": f"{d2:02d}", "d3": f"{d3:03d}", "six": six,
            "house": t["house"], "t_num": tn, "jdn": t["jdn"]}


def lottery_text(person, today=None):
    tj = today_jdn(today)
    nums = lottery_numbers(person, today)
    days = []
    for i in range(30):
        j = tj + i
        num = baydin.DAYDATA[baydin.js_weekday(j)]["num"]
        h = person["chart"]["numToHouse"][num]
        if h in ("သိုက်", "ရာဇ"):
            days.append((j, h))
    days.sort(key=lambda d: d[0])
    lines = [
        "## 🎰 ထီ ဂဏန်းများ",
        "",
        f"ယနေ့ ကျရောက်ရာ အိမ် — **{nums['house']}**",
        "",
        f"- ၂ လုံးတွဲ — **{baydin.mm_digits(nums['d2'])}**",
        f"- ၃ လုံးတွဲ — **{baydin.mm_digits(nums['d3'])}**",
        f"- ၆ လုံးတွဲ — **{baydin.mm_digits(nums['six'])}**",
        "",
        "### နောက် ရက် ၃၀ အတွင်း အကောင်းဆုံး ရက်များ",
        "",
    ]
    for j, h in days[:5]:
        lines.append(f"- **{greg_text(j)}** · {mm_full_date(j)} — {h} အိမ်")
    lines += [
        "",
        "### ထီထိုးမည့် ယတြာ",
        "",
        "- ထီထိုးမည့် နေ့တွင် မွေးနေ့ ဘုရားထောင့်သို့ သွားရောက်၍ ဆုတောင်းပါ။",
        "- ရတနသုတ် ဂါထာကို ၂၇ ကြိမ် ရွတ်ဆိုပါ။",
        "- ထီလက်မှတ်ကို ဝယ်ယူရာတွင် မိမိ၏ ကံကောင်း အရောင် အဝတ်အစားများ ဝတ်ဆင်ပါ။",
        "- အလှူ ပြုလုပ်ပြီးမှ ထီထိုးပါ (လမ်းဘေး အလှူခံ၊ သံဃာတော်များ အလှူ)။",
        "",
        baydin.DISCLAIMER,
    ]
    return "\n".join(lines)


def lottery_draw(person, rng=None):
    """ကံစမ်း draw: each chart digit is kept with probability 0.55 /
    0.5 / 0.45 for 2/3/6 digits, the rest are random (web app's
    biasedFrom). `rng` is injectable for tests."""
    rng = rng or random.Random()
    nums = lottery_numbers(person)
    return {
        "d2": _biased_from(nums["d2"], 0.55, rng),
        "d3": _biased_from(nums["d3"], 0.5, rng),
        "six": _biased_from(nums["six"], 0.45, rng),
    }


def lottery_draw_text(person, rng=None):
    draw = lottery_draw(person, rng)
    return (
        "## 🎲 ကံစမ်း ထိုးချက်\n\n"
        f"ကံကောင်း ဂဏန်း အခြေပြု ရွေးချယ်မှု —\n\n"
        f"- ၂ လုံးတွဲ — **{baydin.mm_digits(draw['d2'])}**\n"
        f"- ၃ လုံးတွဲ — **{baydin.mm_digits(draw['d3'])}**\n"
        f"- ၆ လုံးတွဲ — **{baydin.mm_digits(draw['six'])}**\n\n"
        + baydin.DISCLAIMER
    )


# ---------------------------------------------------------------- dreams

def dream_search(query):
    """Substring search over dream subjects + keywords (web app's
    renderDreamList). Returns a list of (index, subject, good)."""
    q = (query or "").strip()
    if not q:
        return []
    results = []
    for i, d in enumerate(data.DREAMS):
        if q in d["s"] or q in d["k"]:
            results.append((i, d["s"], d["g"]))
    return results


def dream_detail(idx):
    d = data.DREAMS[idx]
    badge = "✨ ကံကောင်း" if d["g"] else "⚠️ သတိထားရန်"
    return f"## 💭 {d['s']}\n\n**{badge}**\n\n{d['m']}"


# ---------------------------------------------------------------- number luck

def number_luck(digits, person=None):
    """Sum the digits, reduce to one digit, map to a house in counting
    order (web app's renderNumber). If a person is known, show the
    relation to their birth house too."""
    raw = (digits or "").strip()
    if not raw:
        raise baydin.BaydinError("နံပါတ် ထည့်ပေးပါ။")
    ds = normalize_digits(raw)
    if not re.fullmatch(r"[0-9]+", ds):
        raise baydin.BaydinError("ကိန်းဂဏန်းများသာ ထည့်ပေးပါ။")
    total = sum(int(c) for c in ds)
    reduced = total
    while reduced >= 10:
        reduced = sum(int(c) for c in str(reduced))
    mod = total % 7
    if mod == 0:
        mod = 7
    house = COUNT_HOUSES[mod - 1]
    info = baydin.HOUSE_INFO[house]
    lines = [
        "## 🔢 နံပါတ် ကံစစ်ဆေးချက်",
        "",
        f"ဂဏန်းများ — **{baydin.mm_digits(ds)}**",
        f"ဂဏန်းပေါင်း — **{baydin.mm_digits(total)}** → တစ်လုံး အဖြစ် ချုံ့လျှင် — **{baydin.mm_digits(reduced)}**",
        "",
        f"ကျရောက်ရာ အိမ် — **{house}**{_house_badge(house)}",
        "",
        info["daily"],
    ]
    if person is not None:
        if person["birthHouse"] == house:
            lines.append(
                f"\n{person['day']['name']}နေ့ဖွား၏ မွေးအိမ် **{person['birthHouse']}** နှင့် တိုက်ဆိုင်သည်။")
        else:
            other = person["chart"]["numToHouse"][person["birthNum"]]
            lines.append(
                f"\nသင့်မွေးအိမ် **{person['birthHouse']}** နှင့် ဤအိမ်ကြား ဆက်စပ်မှု — {info['compat']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- career + travel

def career_text(person):
    key = group_key_of(person)
    cd = data.CAREER_DAY[key]
    ch = data.CAREER_HOUSE[person["birthHouse"]]
    lines = [
        "## 💼 အလုပ်အကိုင် အကြံပြုချက်များ",
        "",
        f"**{cd['trait']}**",
        "",
        "### မွေးနေ့နံ အလိုက် သင့်တော်သော အလုပ်များ",
        "",
        "\n".join(f"- {j}" for j in cd["jobs"]),
        "",
        f"### {person['birthHouse']}ဖွား ဇာတာ အလိုက် အကြံပြုချက်များ",
        "",
        "\n".join(f"- {s}" for s in ch),
        "",
        "### စုပေါင်း အကြံပြုချက်",
        "",
    ]
    if person["birthHouse"] in ("မရဏ", "ဘင်္ဂ"):
        lines.append(
            "မွေးဖွား ဇာတာ အားနည်းသော အိမ်တွင် ကျရောက်နေသောကြောင့် အလုပ်အကိုင်တွင် "
            "စိတ်ရှည်မှု အထူး လိုအပ်သည်။ မိမိ၏ မွေးနေ့ ဘုရားထောင့်တွင် ဆီမီး ပူဇော်၍ "
            "ကုသိုလ် ပြုလုပ်ခြင်းဖြင့် အတားအဆီးများ လျော့ပါးစေနိုင်သည်။")
    elif person["birthHouse"] in ("အဓိပတိ", "ရာဇ"):
        lines.append(
            "မွေးဖွား ဇာတာ အားကောင်းသော အိမ်တွင် ကျရောက်နေသောကြောင့် အလုပ်အကိုင်တွင် "
            "ခေါင်းဆောင်မှု အရည်အချင်းများ ထင်ပေါ်လာမည်။ ကိုယ်ပိုင် စီးပွားရေး စတင်ခြင်းလည်း "
            "အကျိုးရှိမည်။")
    else:
        lines.append(
            "မွေးဖွား ဇာတာ အလယ်အလတ် အိမ်တွင် ကျရောက်နေသောကြောင့် အလုပ်အကိုင်တွင် "
            "ကြိုးစားအားထုတ်မှုဖြင့် အောင်မြင်မှု ရရှိနိုင်သည်။ ပညာရပ်ဆိုင်ရာ လေ့လာမှုကို "
            "ဆက်လက် ပြုလုပ်ပါ။")
    return "\n".join(lines)


def travel_text(person, today=None):
    tj = today_jdn(today)
    today_day = baydin.DAYDATA[baydin.js_weekday(tj)]
    today_house = person["chart"]["numToHouse"][today_day["num"]]
    t_info = baydin.HOUSE_INFO[today_house]
    days = []
    for i in range(30):
        j = tj + i
        num = baydin.DAYDATA[baydin.js_weekday(j)]["num"]
        h = person["chart"]["numToHouse"][num]
        if h in ("အထွန်း", "ရာဇ", "အဓိပတိ"):
            days.append((j, h))
    days.sort(key=lambda d: d[0])
    lines = [
        "## ✈️ ခရီးသွား ကံ",
        "",
        f"ယနေ့ ခရီးသွားကံ — **{today_house}** အိမ်{_house_badge(today_house)}",
        "",
        t_info["weekly"],
        "",
    ]
    if is_bad_house(today_house):
        lines += [
            "**ယနေ့ ခရီးသွားရန် မသင့်ပါ** — ခရီးသွားရန် လိုအပ်ပါက ခရီးမထွက်မီ သမ္ဗုဒ္ဓေ ဂါထာကို ၉ ကြိမ် ရွတ်ဆို၍ မွေးနေ့ ဘုရားထောင့်သို့ ဆုတောင်းပါ။",
            "",
        ]
    lines += [
        "### နောက် ရက် ၃၀ အတွင်း ခရီးသွားရန် အကောင်းဆုံး ရက်များ",
        "",
    ]
    for j, h in days[:10]:
        lines.append(f"- **{greg_text(j)}** · {mm_full_date(j)} — {h} အိမ်")
    lines += [
        "",
        "### ခရီးသွားမည့် ယတြာ",
        "",
        "- ခရီးမထွက်မီ မိမိ၏ မွေးနေ့ ဘုရားထောင့်တွင် သမ္ဗုဒ္ဓေ ဂါထာ ၉ ကြိမ် ရွတ်ဆိုပါ။",
        "- ကံကောင်း အရောင် အဝတ်အစားများ ဝတ်ဆင်ပါ။",
        "- ခရီးလမ်းတွင် အလှူ ပြုလုပ်ပါ (လမ်းဘေး တိရစ္ဆာန်များ အစာကျွေးခြင်း၊ အလှူခံ လှူဒါန်းခြင်း)။",
        "- မွေးနေ့ ထောင့် ဘုရားကို ဆုတောင်း၍ ခရီး ထွက်ခွာပါ။",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- gatha / paritta

def gatha_audio_path(gid):
    p = os.path.join(AUDIO_DIR, f"gatha-{gid}.mp3")
    return p if os.path.exists(p) else None


def paritta_audio_path(pid):
    suffix = pid[2:] if pid.startswith("p-") else pid
    p = os.path.join(AUDIO_DIR, f"paritta-{suffix}.mp3")
    return p if os.path.exists(p) else None


def gatha_list():
    return [(g["id"], g["title"], g.get("duration", ""), g.get("sub", ""))
            for g in data.GATHAS]


def gatha_detail(gid):
    g = next((x for x in data.GATHAS if x["id"] == gid), None)
    if g is None:
        raise baydin.BaydinError("ဂါထာ မတွေ့ပါ။")
    lines = [
        f"## 📿 {g['title']}",
        "",
        f"{g.get('sub', '')}",
        "",
        f"**သင့်တော်သော အချိန် —** {g.get('rec', '')}",
        "",
        "### ပါဠိတော်",
        "",
        "```",
        g["pali"],
        "```",
        "",
        f"**အဓိပ္ပါယ် —** {g.get('meaning', '')}",
        "",
        f"အကြံပြုသော အကြိမ် အရေအတွက် — **{baydin.mm_digits(g.get('rounds', ''))}** ကြိမ်",
    ]
    return "\n".join(lines), gatha_audio_path(gid)


def paritta_list():
    return [(p["id"], p["name"], p.get("duration", ""), p.get("sub", ""))
            for p in data.PARITTAS]


def paritta_detail(pid):
    p = next((x for x in data.PARITTAS if x["id"] == pid), None)
    if p is None:
        raise baydin.BaydinError("ပရိတ် မတွေ့ပါ။")
    lines = [
        f"## 📖 {p['name']}",
        "",
        f"{p.get('sub', '')}",
        "",
        f"**သင့်တော်သော အချိန် —** {p.get('rec', '')}",
        "",
        "### ပါဠိတော်",
        "",
        "```",
        p["pali"],
        "```",
        "",
        f"**အဓိပ္ပါယ် —** {p.get('meaning', '')}",
    ]
    if p.get("benefits"):
        lines += ["", "### အကျိုးကျေးဇူးများ", "",
                  "\n".join(f"- {b}" for b in p["benefits"])]
    if p.get("xref"):
        x = next((g for g in data.GATHAS if g["id"] == p["xref"]), None)
        if x:
            lines += ["", f"ℹ️ ဤပရိတ်နှင့် ဆက်စပ်သော ဂါထာ တိုမှာ **{x['title']}** ဖြစ်သည်။"]
    return "\n".join(lines), paritta_audio_path(pid)


def paritta_extra_detail(xid):
    x = next((e for e in data.PARITTA_EXTRA if e["id"] == xid), None)
    if x is None:
        raise baydin.BaydinError("ပရိတ် မတွေ့ပါ။")
    lines = [
        f"## 📖 {x['name']}",
        "",
        f"{x.get('sub', '')}",
        "",
        f"**သင့်တော်သော အချိန် —** {x.get('rec', '')}",
        "",
        "### ပါဠိတော်",
        "",
        "```",
        x["pali"],
        "```",
        "",
        f"**အဓိပ္ပါယ် —** {x.get('meaning', '')}",
    ]
    if x.get("steps"):
        lines += ["", "### ပြုလုပ်နည်း", "",
                  "\n".join(f"- {s}" for s in x["steps"])]
    if x.get("benefits"):
        lines += ["", "### အကျိုးကျေးဇူးများ", "",
                  "\n".join(f"- {b}" for b in x["benefits"])]
    if x.get("xref"):
        g = next((gg for gg in data.GATHAS if gg["id"] == x["xref"]), None)
        if g:
            lines += ["", f"ℹ️ ဆက်စပ်သော ဂါထာ တိုမှာ **{g['title']}** ဖြစ်သည်။"]
    return "\n".join(lines), None


def gatha_counter_tap(count, target):
    """Tap-to-count: increments the count and reports progress / done."""
    count = int(count or 0) + 1
    target = int(target or 108)
    if count >= target:
        return count, f"🎉 ပြီးပါပြီ! {baydin.mm_digits(target)} ကြိမ် ပြည့်ပါပြီ။"
    return count, f"{baydin.mm_digits(count)} / {baydin.mm_digits(target)} ကြိမ် ရွတ်ဆိုပြီးပါပြီ။"


# ---------------------------------------------------------------- reading card (1080x1080 PNG)

CARD_BG = (23, 18, 56)
CARD_GOLD = (212, 175, 55)


def _load_font(name, size):
    for path in (os.path.join(FONTS_DIR, name),
                 os.path.join("/usr/share/fonts", name),
                 os.path.join("/usr/share/fonts/truetype", name)):
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default()


def reading_card(person, name, reading_type, today=None, out_dir=None):
    """Build the 1080x1080 reading card (web app's buildCardCanvas):
    dark background, gold border, title, dates, name, birth house,
    reading type + summary house, daily text of the summary house."""
    out_dir = out_dir or os.path.join(BASE_DIR, "outputs", "cards")
    os.makedirs(out_dir, exist_ok=True)
    tj = today_jdn(today)
    t = today_house_of(person, today)
    summary_house = t["house"]
    if reading_type == "yearly":
        cur_my = baydin.j2m(tj)["my"]
        age = cur_my - person["birthMyYear"]
        lord_num = age_lord_num(person, age)
        summary_house = person["chart"]["numToHouse"][lord_num]
    elif reading_type == "weekly":
        summary_house = t["house"]
    summary = baydin.HOUSE_INFO[summary_house]["daily"]
    type_label = {"daily": "နေ့စဉ် ဟောစာတမ်း", "weekly": "အပတ်စဉ် ဟောစာတမ်း",
                  "yearly": "နှစ်စဉ် ဟောစာတမ်း"}.get(reading_type, "နေ့စဉ် ဟောစာတမ်း")

    img = Image.new("RGB", (1080, 1080), CARD_BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle([14, 14, 1065, 1065], outline=CARD_GOLD, width=4)
    draw.rectangle([30, 30, 1049, 1049], outline=CARD_GOLD, width=2)

    f_title = _load_font("NotoSansMyanmar-Bold.ttf", 58)
    f_big = _load_font("NotoSansMyanmar-Bold.ttf", 46)
    f_body = _load_font("NotoSansMyanmar-Regular.ttf", 34)
    f_small = _load_font("NotoSansMyanmar-Regular.ttf", 28)

    def _center(y, text, font, fill):
        w = draw.textlength(text, font=font)
        draw.text(((1080 - w) / 2, y), text, font=font, fill=fill)
        return y + font.size + 14

    y = 70
    y = _center(y, "မြန်မာ ဗေဒင်", f_title, CARD_GOLD)
    y = _center(y, greg_text(tj), f_body, (255, 255, 255))
    y = _center(y, mm_full_date(tj), f_body, (255, 255, 255))
    y += 12
    draw.line([(120, y), (960, y)], fill=CARD_GOLD, width=2)
    y += 24
    y = _center(y, name, f_big, (255, 255, 255))
    y = _center(y, f"ဖွားဇာတာ — {person['birthHouse']}ဖွား", f_body, (255, 255, 255))
    y += 12
    y = _center(y, type_label, f_body, CARD_GOLD)
    y = _center(y, summary_house, f_big, CARD_GOLD)
    y += 20

    # Wrap the summary text to fit the card (max 7 lines).
    words = summary.split()
    lines = []
    cur = ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=f_body) <= 900:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:7]
    for ln in lines:
        y = _center(y, ln, f_body, (255, 255, 255))

    foot = f"{person['day']['name']}နေ့ဖွား · {person['day']['planet']} · {person['day']['animal']}"
    draw.text((60, 960), foot, font=f_small, fill=(200, 200, 200))
    path = os.path.join(out_dir, f"baydin_card_{person['birthHouse']}_{reading_type}.png")
    img.save(path)
    return path
