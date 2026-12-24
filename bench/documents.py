"""The made-up PDFs the benchmark reads, with the true value of every field.

Every company, person, number and amount is invented. The same seed always draws
the same files. Each value is recorded with the point where a person would click
it, taken from where it was drawn: in PDF points from the top left of its page.
"""

from __future__ import annotations

import hashlib
import io
import math
import random
import re
import subprocess
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from statistics import NormalDist

from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from core import liteparse

COUNT = 12
WIDTH, HEIGHT = letter


@dataclass(frozen=True)
class Spot:
    """A value on a page: what it says and where a person would click it."""

    value: str
    page: int
    x: float
    y: float
    line: str  # everything drawn at the same height, left to right
    nth: int  # how many times the value appears on that line before this one


@dataclass
class Document:
    """One PDF and what is true about it."""

    name: str
    path: Path
    layout: str  # the true layout: documents that share it were drawn the same way
    fields: dict[str, Spot] = field(default_factory=dict)
    rows: list[list[str]] = field(default_factory=list)  # table rows, as drawn


@dataclass
class DocSet:
    """Documents that would make one project, and the fields wanted from them."""

    name: str
    fields: tuple[str, ...]  # a document with no spot for one should show a blank
    documents: list[Document]


def find_value(value: str, text: str) -> list[re.Match[str]]:
    """Where a value stands on its own in some text, however widely it is spaced."""
    words = r"\s+".join(re.escape(w) for w in value.split())
    return list(re.finditer(rf"(?<![^\W_])(?<!\d[.,]){words}(?![^\W_])(?![.,]\d)", text))


class _Pdf:
    """A canvas that remembers where the values went."""

    def __init__(self, path: Path, layout: str, size: tuple[float, float] = letter) -> None:
        self.document = Document(path.name, path, layout)
        self.height = size[1]
        self.page = 1
        path.parent.mkdir(parents=True, exist_ok=True)
        self.canvas = canvas.Canvas(str(path), pagesize=size, invariant=1)
        self._drawn: list[tuple[int, float, float, str]] = []  # page, baseline, x, text
        self._marks: list[tuple[str, str, int, float, float, float, str]] = []
        self.font(9.5)

    def font(self, size: float, bold: bool = False, face: str = "Helvetica") -> _Pdf:
        self.face, self.size = face + ("-Bold" if bold else ""), size
        self.canvas.setFont(self.face, size)
        return self

    def width(self, text: str) -> float:
        return float(stringWidth(text, self.face, self.size))

    def left(self, x: float, y: float, text: object, **values: str) -> None:
        """Draw text from x. Each keyword names a field whose value is part of the text."""
        text = str(text)
        self.canvas.drawString(x, y, text)
        self._drawn.append((self.page, y, x, text))
        for name, value in values.items():
            at = text.index(value)
            middle = x + self.width(text[:at]) + self.width(value) / 2
            self._marks.append((name, value, self.page, y, middle, self.size, text[:at]))

    def right(self, x: float, y: float, text: object, **values: str) -> None:
        self.left(x - self.width(str(text)), y, text, **values)

    def centre(self, x: float, y: float, text: str) -> None:
        self.left(x - self.width(text) / 2, y, text)

    def new_page(self) -> None:
        self.canvas.showPage()
        self.page += 1
        self.font(self.size)

    def save(self) -> Document:
        self.canvas.save()
        for name, value, page, baseline, middle, size, lead in self._marks:
            line = sorted((x, t) for p, y, x, t in self._drawn if p == page and abs(y - baseline) < 1)
            before = [t for x, t in line if x + 0.1 < middle]
            # The last of these is the string the value is in: only its start counts
            before[-1:] = [lead]
            self.document.fields[name] = Spot(
                value,
                page,
                round(middle, 2),
                round(self.height - baseline - size * 0.35, 2),
                " ".join(t for _, t in line),
                len(find_value(value, "  ".join(before))),
            )
        return self.document


# -- What the sets share ------------------------------------------------------

PEOPLE = ["Robin Sample", "Alex Placeholder", "Sam Example", "Jo Testcase"]
ITEMS = [
    "Oak shelf", "Pine desk, 120 cm", "Hinge set", "Sanding (hourly)",
    "Delivery", "Varnish 2L", "Drawer runner 450 mm", "Design consultation",
]  # fmt: skip
MERCHANTS = [
    "Amber Fig Bakery", "Blue Heron Books", "Cobble Lane Cycles", "Daffodil Dental", "Elm Row Pharmacy",
    "Fennel & Co Deli", "Gull Point Fuel", "Harbour Kite Cafe", "Ivy Gate Florist", "Jasper Tools",
    "Kestrel Cinema", "Lantern Noodle Bar", "Mossy Stone Garden Centre", "Nettle Yard Records",
    "Otter Creek Outfitters", "Pebble Street Cleaners", "Quill Stationers", "Rowan Vet Clinic",
    "Saffron Table", "Thistle Hardware", "Umber Pottery", "Vine Arch Wines", "Wren & Sons Butchers",
    "Yarrow Yoga", "Zinnia Salon", "Acorn Toy Shop", "Bramble Farm Stand", "Clover Laundry",
    "Driftwood Surf", "Ember Grill", "Foxglove Optics", "Ginger Root Market", "Hazel Court Parking",
    "Indigo Fabric House", "Juniper Lane Bikes", "Kingfisher Ferry", "Lupin Pet Supply", "Maple Spoon Diner",
    "Nimbus Phone Repair", "Orchard Gate Cider", "Plover Press", "Quartz Gym", "Russet Shoe Works",
    "Sorrel Kitchen", "Teasel Craft Supply", "Upland Dairy", "Violet Hour Bar", "Walnut Grove Museum",
    "Xanthe Gift Room", "Yew Tree Chemist", "Alder Brook Trains", "Birchbark Coffee", "Cattail Aquatics",
    "Dune Sandwich Co", "Egret Travel", "Flint Road Motors", "Goldfinch Music", "Heather Hill Nursery",
    "Iris Print Studio", "Jetty Fish Counter", "Kelp & Salt", "Linden Hotel", "Marigold Cookware",
    "Nutmeg Sweets",
]  # fmt: skip


def usd(amount: float) -> str:
    return ("-" if amount < 0 else "") + f"${abs(amount):,.2f}"


def plain(amount: float) -> str:
    return f"{amount:,.2f}"


def euro(amount: float) -> str:
    return plain(amount).translate(str.maketrans(",.", ".,")) + " €"


def pick(values: dict[str, str], *names: str) -> dict[str, str]:
    """The values of the named fields, to mark them as they are drawn."""
    return {name: values[name] for name in names}


def long_date(day: date) -> str:
    return f"{day:%B} {day.day}, {day.year}"


def months(n: int) -> list[date]:
    return [date(2025 + i // 12, i % 12 + 1, 1) for i in range(n)]


Maker = Callable[[random.Random, Path], DocSet]


# -- Bills from one utility, and the same bills after a redesign --------------

UTILITY_FIELDS = (
    "account", "statement", "usage", "energy", "delivery", "tax",
    "previous", "current", "total", "due", "late",
)  # fmt: skip


def _bills(rng: random.Random, folder: Path, redesign_from: int) -> list[Document]:
    previous = round(rng.uniform(60, 200), 2)
    documents = []
    for i, month in enumerate(months(COUNT)):
        use = rng.randint(180, 1400)
        rate = round(rng.uniform(0.12, 0.19), 4)
        energy = round(use * rate, 2)
        delivery = round(rng.uniform(20, 70), 2)
        tax = round((energy + delivery) * 0.045, 2)
        paid = previous if rng.random() > 0.25 else round(previous / 2, 2)
        late = round(rng.uniform(3, 9), 2) if paid != previous else None
        adjustment = round(-rng.uniform(2, 15), 2) if rng.random() < 0.3 else None
        current = round(energy + delivery + tax + (late or 0) + (adjustment or 0), 2)
        total = round(previous - paid + current, 2)
        statement = month + timedelta(14)
        values = {
            "account": "40218-77305-2",
            "statement": long_date(statement),
            "usage": f"{use:,}",
            "energy": usd(energy),
            "delivery": usd(delivery),
            "tax": usd(tax),
            "previous": usd(previous),
            "current": usd(current),
            "total": usd(total),
            "due": long_date(month + timedelta(37)),
        }
        if late:
            values["late"] = usd(late)

        name = f"bill-{month:%Y-%m}.pdf"
        if i < redesign_from:
            d = _Pdf(folder / name, "juniper")
            d.font(18, bold=True).left(54, 740, "Juniper Valley Power")
            d.font(9.5)
            y = 700
            d.left(54, y, "Account Number:")
            d.left(170, y, values["account"], **pick(values, "account"))
            d.left(54, y - 16, "Statement Date:")
            d.left(170, y - 16, values["statement"], **pick(values, "statement"))
            d.left(54, y - 32, "Billing Period:")
            d.left(170, y - 32, f"{month:%m/%d/%Y} - {month + timedelta(29):%m/%d/%Y}")
            d.left(380, 700, "Robin Sample")
            d.left(380, 684, "18 Example Lane")
            y -= 72
            d.font(9.5, bold=True)
            d.left(54, y, "Description")
            d.left(260, y, "Usage")
            d.left(350, y, "Rate")
            d.right(540, y, "Amount")
            d.font(9.5)
            y -= 16
            d.left(54, y, "Electricity supply")
            d.left(260, y, f"{use:,} kWh", **pick(values, "usage"))
            d.left(350, y, f"${rate:.4f}")
            d.right(540, y, values["energy"], **pick(values, "energy"))
            y -= 16
            d.left(54, y, "Delivery")
            d.right(540, y, values["delivery"], **pick(values, "delivery"))
            y -= 16
            if adjustment:
                d.left(54, y, "Billing adjustment")
                d.right(540, y, usd(adjustment))
                y -= 16
            if late:
                d.left(54, y, "Late payment charge")
                d.right(540, y, values["late"], **pick(values, "late"))
                y -= 16
            d.left(54, y, "Sales tax")
            d.left(350, y, "4.5%")
            d.right(540, y, values["tax"], **pick(values, "tax"))
            y -= 34
            d.left(330, y, "Previous Balance")
            d.right(540, y, values["previous"], **pick(values, "previous"))
            d.left(330, y - 16, "Payment Received, Thank You")
            d.right(540, y - 16, usd(-paid))
            d.left(330, y - 32, "Current Charges")
            d.right(540, y - 32, values["current"], **pick(values, "current"))
            y -= 48
            d.font(12, bold=True).left(330, y - 4, "Total Amount Due")
            d.right(540, y - 4, values["total"], **pick(values, "total"))
            d.font(9.5)
            d.left(330, y - 22, "Due Date")
            d.right(540, y - 22, values["due"], **pick(values, "due"))
        else:
            d = _Pdf(folder / name, "jvp")
            d.font(20, bold=True).left(54, 740, "JVP Energy")
            d.font(9).left(400, 745, "Customer Robin Sample")
            headings = ("Account no.", "Bill issued", "Pay by", "You owe")
            for x, heading, key in zip((54, 190, 330, 460), headings, ("account", "statement", "due", "total")):
                d.font(8).left(x, 700, heading)
                d.font(12, bold=True).left(x, 684, values[key], **pick(values, key))
            d.font(9.5)
            lines: list[tuple[str, str, str | None]] = [
                ("Balance from last bill", values["previous"], "previous"),
                ("Payments", usd(-paid), None),
                ("Energy used (kWh)", values["usage"], "usage"),
                ("Energy charge", values["energy"], "energy"),
                ("Wires and poles", values["delivery"], "delivery"),
                *([("Late fee", values["late"], "late")] if late else []),
                ("Tax", values["tax"], "tax"),
                ("New charges", values["current"], "current"),
            ]
            for n, (label, shown, marked) in enumerate(lines):
                d.left(54, 640 - 17 * n, label)
                d.right(400, 640 - 17 * n, shown, **pick(values, *[marked] if marked else []))
        previous = total
        documents.append(d.save())
    return documents


def utility(rng: random.Random, folder: Path) -> DocSet:
    return DocSet("utility", UTILITY_FIELDS, _bills(rng, folder, COUNT))


def redesign(rng: random.Random, folder: Path) -> DocSet:
    return DocSet("redesign", UTILITY_FIELDS, _bills(rng, folder, 8))


# -- Payslips -----------------------------------------------------------------

PAYSLIP_FIELDS = (
    "employee_id", "pay_date", "period_end", "hours", "regular", "regular_ytd", "overtime",
    "bonus", "fed_tax", "fed_ytd", "gross", "gross_ytd", "net",
)  # fmt: skip


def payslips(rng: random.Random, folder: Path) -> DocSet:
    ytd = dict.fromkeys(("regular", "overtime", "bonus", "fed", "social", "retirement"), 0.0)
    documents = []
    for i in range(COUNT):
        paid_on = date(2025, 1, 10) + timedelta(14 * i)
        rate = 31.5 if i < 7 else 33.25
        hours = rng.choice([80, 80, 76.5, 72])
        extra = rng.choice([0, 0, 3.5, 6])
        now = {
            "regular": round(rate * hours, 2),
            "overtime": round(rate * 1.5 * extra, 2),
            "bonus": float(rng.choice([0, 0, 0, 500])),
        }
        gross = round(sum(now.values()), 2)
        now.update(fed=round(gross * 0.12, 2), social=round(gross * 0.062, 2), retirement=round(gross * 0.05, 2))
        for key, amount in now.items():
            ytd[key] = round(ytd[key] + amount, 2)
        net = round(gross - now["fed"] - now["social"] - now["retirement"], 2)
        gross_ytd = round(ytd["regular"] + ytd["overtime"] + ytd["bonus"], 2)

        d = _Pdf(folder / f"payslip-{paid_on:%Y-%m-%d}.pdf", "payslip")
        d.font(14, bold=True).left(40, 750, "Cedar & Pine Workshop Ltd.")
        d.font(9)
        heads: tuple[tuple[int, str, str, str | None], ...] = (
            (40, "Employee", "Robin Sample", None),
            (180, "Employee ID", "E-00417", "employee_id"),
            (300, "Period Ending", f"{paid_on - timedelta(5):%m/%d/%Y}", "period_end"),
            (430, "Pay Date", f"{paid_on:%m/%d/%Y}", "pay_date"),
        )
        for x, heading, shown, head_key in heads:
            d.left(x, 715, heading)
            d.left(x, 702, shown, **({head_key: shown} if head_key else {}))
        d.font(9, bold=True)
        d.left(40, 670, "Earnings")
        for x, heading in ((150, "Rate"), (195, "Hours"), (250, "Current"), (310, "YTD")):
            d.right(x, 670, heading)
        d.left(330, 670, "Deductions")
        d.right(500, 670, "Current")
        d.right(570, 670, "YTD")
        d.font(9)
        earnings = [("Regular", f"{rate:.2f}", f"{hours:.2f}", "regular")]
        if extra:
            earnings.append(("Overtime", f"{rate * 1.5:.2f}", f"{extra:.2f}", "overtime"))
        if now["bonus"]:
            earnings.append(("Bonus", "", "", "bonus"))
        for n, (label, per_hour, worked, key) in enumerate(earnings):
            y = 655 - 14 * n
            d.left(40, y, label)
            d.right(150, y, per_hour)
            d.right(195, y, worked, **({"hours": worked} if key == "regular" else {}))
            d.right(250, y, plain(now[key]), **{key: plain(now[key])})
            d.right(310, y, plain(ytd[key]), **({"regular_ytd": plain(ytd[key])} if key == "regular" else {}))
        deductions = (("fed", "Federal tax"), ("social", "Social security"), ("retirement", "Retirement 5%"))
        for n, (key, label) in enumerate(deductions):
            y = 655 - 14 * n
            d.left(330, y, label)
            d.right(500, y, plain(now[key]), **({"fed_tax": plain(now[key])} if key == "fed" else {}))
            d.right(570, y, plain(ytd[key]), **({"fed_ytd": plain(ytd[key])} if key == "fed" else {}))
        d.font(9, bold=True)
        d.left(40, 590, "Gross pay")
        d.right(250, 590, plain(gross), gross=plain(gross))
        d.right(310, 590, plain(gross_ytd), gross_ytd=plain(gross_ytd))
        d.left(330, 590, "Net pay")
        d.right(500, 590, usd(net), net=usd(net))
        documents.append(d.save())
    return DocSet("payslips", PAYSLIP_FIELDS, documents)


# -- Bank statements ----------------------------------------------------------


def _bank_head(d: _Pdf, y: int) -> int:
    """The headings over the transactions. Returns where the first one goes."""
    d.font(9, bold=True)
    d.left(54, y, "Date")
    d.left(110, y, "Description")
    d.right(440, y, "Amount")
    d.right(540, y, "Balance")
    d.font(9)
    return y - 14


def bank(rng: random.Random, folder: Path) -> DocSet:
    shops = [
        "Card purchase GREEN GROCER", "Transfer to savings", "Direct deposit CEDAR PINE",
        "Card purchase BOOK NOOK 0142", "ATM withdrawal 5TH ST", "Online payment JVP",
    ]  # fmt: skip
    balance = 2310.55
    documents = []
    for month in months(COUNT):
        count = rng.randint(15, 70)
        opening = balance
        transactions = []
        amounts = []
        for j in range(count):
            day = month + timedelta(int(j * 28 / count))
            amount = round(-rng.uniform(4, 140), 2) if rng.random() < 0.85 else round(rng.uniform(300, 2400), 2)
            balance = round(balance + amount, 2)
            transactions.append([f"{day:%m/%d}", rng.choice(shops), plain(amount), plain(balance)])
            amounts.append(amount)
        deposits = round(sum(a for a in amounts if a > 0), 2)
        withdrawals = round(sum(a for a in amounts if a < 0), 2)

        d = _Pdf(folder / f"statement-{month:%Y-%m}.pdf", "bank")
        d.font(16, bold=True).left(54, 745, "Placeholder Credit Union")
        d.font(9)
        end = month + timedelta(27)
        d.left(54, 722, "Statement period")
        d.left(150, 722, f"{month:%b} {month.day}, {month.year} through {end:%b} {end.day}, {end.year}")
        d.left(400, 722, "Account ending in 7714")
        for at, label, key, amount in (
            (695, "Beginning balance", "opening", opening),
            (681, "Deposits and additions", "deposits", deposits),
            (667, "Withdrawals", "withdrawals", withdrawals),
            (653, "Ending balance", "closing", balance),
        ):
            d.left(54, at, label)
            d.right(300, at, usd(amount), **{key: usd(amount)})

        y = _bank_head(d, 620)
        for row in transactions:
            if y < 60:
                d.left(280, 40, f"Page {d.page}")
                d.new_page()
                y = _bank_head(d, 740)
            d.left(54, y, row[0])
            d.left(110, y, row[1])
            d.right(440, y, row[2])
            d.right(540, y, row[3])
            d.document.rows.append(row)
            y -= 13
        d.left(280, 40, f"Page {d.page}")
        documents.append(d.save())
    return DocSet("bank", ("opening", "deposits", "withdrawals", "closing"), documents)


def bank_varied(rng: random.Random, folder: Path) -> DocSet:
    """Statements whose transactions have little text in common."""
    balance = 4120.80
    documents = []
    for month in months(COUNT):
        shops = rng.sample(MERCHANTS, rng.randint(12, 28))
        opening = balance
        transactions = []
        money_in = money_out = 0.0
        for j, shop in enumerate(shops):
            day = month + timedelta(int(j * 28 / len(shops)))
            amount = round(-rng.uniform(4, 160), 2) if rng.random() < 0.85 else round(rng.uniform(200, 1900), 2)
            money_in = round(money_in + max(amount, 0), 2)
            money_out = round(money_out - min(amount, 0), 2)
            balance = round(balance + amount, 2)
            transactions.append([f"{day:%d %b}", shop, plain(amount)])

        d = _Pdf(folder / f"harbour-{month:%Y-%m}.pdf", "harbour")
        d.font(15, bold=True).left(54, 742, "Sample Harbor Savings Bank")
        d.font(9)
        issued = long_date(month + timedelta(28))
        d.left(54, 718, "Statement date")
        d.left(160, 718, issued, statement_date=issued)
        d.left(54, 704, "Account number")
        d.left(160, 704, "5520-0193-44", account="5520-0193-44")
        for x, label, key, amount in (
            (54, "Opening balance", "opening", opening),
            (180, "Money in", "money_in", money_in),
            (306, "Money out", "money_out", money_out),
            (432, "Closing balance", "closing", balance),
        ):
            d.font(8).left(x, 676, label)
            d.font(12, bold=True).left(x, 660, usd(amount), **{key: usd(amount)})
        d.font(9, bold=True)
        d.left(54, 630, "Date")
        d.left(130, 630, "Paid to or from")
        d.right(540, 630, "Amount")
        d.font(9)
        for n, row in enumerate(transactions):
            y = 614 - 14 * n
            d.left(54, y, row[0])
            d.left(130, y, row[1])
            d.right(540, y, row[2])
            d.document.rows.append(row)
        documents.append(d.save())
    fields = ("statement_date", "account", "opening", "money_in", "money_out", "closing")
    return DocSet("bank_varied", fields, documents)


# -- Invoices -----------------------------------------------------------------

INVOICE_FIELDS = ("number", "date", "due", "subtotal", "tax", "total")


def _lines(rng: random.Random) -> list[tuple[str, int, float]]:
    return [
        (rng.choice(ITEMS), rng.randint(1, 12), round(rng.uniform(4, 260), 2))
        for _ in range(rng.randint(1, 9))
    ]


def _invoice(rng: random.Random, path: Path, style: str) -> Document:
    lines = _lines(rng)
    subtotal = round(sum(q * p for _, q, p in lines), 2)
    discount = round(subtotal * 0.1, 2) if rng.random() < 0.3 else None
    tax = round((subtotal - (discount or 0)) * 0.08, 2)
    shipping = rng.choice([0, 12.5, 30.0])
    total = round(subtotal - (discount or 0) + tax + shipping, 2)
    issued = date(2025, 1, 1) + timedelta(rng.randint(0, 330))
    due = issued + timedelta(30)
    number = f"{rng.randint(1000, 9999)}"
    who = rng.choice(PEOPLE)

    def amounts(after_discount: str, before: str, taxed: str, post: str, last: str) -> list[tuple[str, str, float]]:
        """The lines under the items, each as label, field and amount."""
        return [
            (before, "subtotal", subtotal),
            *([(after_discount, "", -discount)] if discount else []),
            (taxed, "tax", tax),
            *([(post, "", float(shipping))] if shipping else []),
            (last, "total", total),
        ]

    def put(labels: list[tuple[str, str, float]], x: int, y: float, step: int, money: Callable[[float], str]) -> None:
        for label, key, amount in labels:
            y -= step
            d.left(x, y, label)
            d.right(558, y, money(amount), **({key: money(amount)} if key else {}))

    if style == "A":
        number = "INV-" + number
        d = _Pdf(path, "alder")
        d.font(18, bold=True).left(54, 740, "Alder Joinery")
        d.font(20).right(558, 740, "INVOICE")
        d.font(9.5)
        for at, text in ((700, "Bill to"), (686, who), (672, "5 Sample Row")):
            d.left(54, at, text)
        d.left(380, 700, "Invoice number")
        d.right(558, 700, number, number=number)
        d.left(380, 686, "Invoice date")
        d.right(558, 686, f"{issued:%d %b %Y}", date=f"{issued:%d %b %Y}")
        d.left(380, 672, "Due date")
        d.right(558, 672, f"{due:%d %b %Y}", due=f"{due:%d %b %Y}")
        d.font(9.5, bold=True)
        d.left(54, 630, "Item")
        d.right(360, 630, "Qty")
        d.right(450, 630, "Unit price")
        d.right(558, 630, "Total")
        d.font(9.5)
        y = 614.0
        for item, quantity, price in lines:
            row = [item, str(quantity), usd(price), usd(round(quantity * price, 2))]
            d.left(54, y, item)
            for x, shown in zip((360, 450, 558), row[1:]):
                d.right(x, y, shown)
            d.document.rows.append(row)
            y -= 15
        put(amounts("Discount (10%)", "Subtotal", "Tax (8%)", "Shipping", "Total"), 400, y + 5, 15, usd)
    elif style == "B":
        d = _Pdf(path, "birch")
        d.font(12, face="Courier").left(54, 740, "BIRCH SUPPLY CO")
        d.font(9, face="Courier")
        shown_date, shown_due = f"{issued:%m/%d/%Y}", f"{due:%m/%d/%Y}"
        for x, heading, shown, key in (
            (54, "INVOICE NO.", number, "number"),
            (200, "DATE", shown_date, "date"),
            (320, "TERMS", "NET 30", ""),
            (440, "PAY BEFORE", shown_due, "due"),
        ):
            d.left(x, 700, heading)
            d.left(x, 687, shown, **({key: shown} if key else {}))
        d.left(54, 660, "SOLD TO: " + who)
        d.left(54, 630, "QTY  DESCRIPTION")
        d.right(558, 630, "AMOUNT")
        y = 616.0
        for item, quantity, price in lines:
            d.left(54, y, f"{quantity:>3}  {item}")
            d.right(558, y, plain(quantity * price))
            d.document.rows.append([str(quantity), item, plain(quantity * price)])
            y -= 13
        y -= 8
        for label, key, amount in amounts(
            "LESS DISCOUNT", "MERCHANDISE", "SALES TAX", "FREIGHT", "PLEASE PAY THIS AMOUNT"
        ):
            d.right(440, y, label)
            d.right(558, y, plain(amount), **({key: plain(amount)} if key else {}))
            y -= 13
    elif style == "C":
        shown_date, shown_due = long_date(issued), long_date(due)
        d = _Pdf(path, "cypress")
        d.font(16).left(54, 735, "Cypress Studio")
        d.font(10)
        d.left(54, 700, f"Invoice #{number} for {who}, issued on {shown_date}.", number=number, date=shown_date)
        d.left(54, 684, f"Please pay {usd(total)} by {shown_due}.", due=shown_due)
        y = 650.0
        for item, quantity, price in lines:
            row = [f"{item}, {quantity} at {usd(price)}", usd(round(quantity * price, 2))]
            d.left(54, y, row[0])
            d.right(558, y, row[1])
            d.document.rows.append(row)
            y -= 15
        put(amounts("Discount", "Net", "VAT 8%", "Post", "Gross"), 400, y, 15, usd)
    else:
        shown_date, shown_due = f"{issued:%d.%m.%Y}", f"{due:%d.%m.%Y}"
        d = _Pdf(path, "dogwood")
        d.font(16).left(54, 735, "Dogwood GmbH")
        d.font(9.5)
        for at, label, key, shown in (
            (700, "Rechnung Nr.", "number", number),
            (686, "Datum", "date", shown_date),
            (672, "Zahlbar bis", "due", shown_due),
        ):
            d.left(54, at, label)
            d.left(160, at, shown, **{key: shown})
        y = 638.0
        for item, quantity, price in lines:
            d.left(54, y, item)
            d.right(330, y, quantity)
            d.right(558, y, euro(quantity * price))
            d.document.rows.append([item, str(quantity), euro(quantity * price)])
            y -= 14
        put(amounts("Rabatt", "Zwischensumme", "MwSt. 8 %", "Versand", "Gesamtbetrag"), 380, y, 14, euro)
    return d.save()


def invoices(rng: random.Random, folder: Path) -> DocSet:
    documents = [_invoice(rng, folder / f"inv-{i + 1:02}.pdf", "A") for i in range(COUNT)]
    return DocSet("invoices", INVOICE_FIELDS, documents)


def mixed_vendors(rng: random.Random, folder: Path) -> DocSet:
    styles = ["ABCD"[i % 4] for i in range(COUNT)]
    documents = [_invoice(rng, folder / f"{s}-{i + 1:02}.pdf", s) for i, s in enumerate(styles)]
    return DocSet("mixed_vendors", INVOICE_FIELDS, documents)


# -- Till receipts ------------------------------------------------------------


def receipts(rng: random.Random, folder: Path) -> DocSet:
    documents = []
    for i in range(COUNT):
        lines = _lines(rng)[:7]
        subtotal = round(sum(p for *_, p in lines), 2)
        tax = round(subtotal * 0.08875, 2)
        total = round(subtotal + tax, 2)
        tip = round(total * 0.18, 2) if rng.random() < 0.5 else None
        day = date(2025, 1, 1) + timedelta(rng.randint(0, 330))
        height = 12 * 24 + 18 * len(lines)

        d = _Pdf(folder / f"receipt-{i + 1:02}.pdf", "grocer", (226, height))
        d.font(8, face="Courier")
        y = height - 20
        d.centre(113, y, "GREEN GROCER #12")
        shown = f"{day:%m/%d/%y}"
        d.left(12, y - 11, f"{shown} {rng.randint(8, 21)}:{rng.randint(10, 59)}  Reg 3", date=shown)
        number = f"{rng.randint(100000, 999999)}"
        d.left(12, y - 22, f"Trans {number}  Cashier 17", transaction=number)
        y -= 38
        for item, _, price in lines:
            d.left(12, y, item[:22])
            d.right(214, y, f"{price:.2f}")
            d.document.rows.append([item[:22], f"{price:.2f}"])
            y -= 10
        y -= 6
        foot = [("SUBTOTAL", "subtotal", subtotal), ("TAX 8.875%", "tax", tax), ("TOTAL", "total", total)]
        if tip:
            foot += [("TIP", "tip", tip), ("TOTAL WITH TIP", "", round(total + tip, 2))]
        foot.append(("VISA ****1111", "", round(total + (tip or 0), 2)))
        for label, key, amount in foot:
            d.left(12, y, label)
            d.right(214, y, f"{amount:.2f}", **({key: f"{amount:.2f}"} if key else {}))
            y -= 11
        documents.append(d.save())
    return DocSet("receipts", ("date", "transaction", "subtotal", "tax", "total", "tip"), documents)


# -- Letters ------------------------------------------------------------------

OPENINGS = [
    "We have looked again at your account, which we hold under reference {reference}.",
    "Thank you for getting in touch about the matter we filed as {reference}.",
    "Further to our last conversation, your file {reference} has now been reviewed.",
    "I am writing about the repairs recorded against reference {reference} earlier this year.",
    "Your enquiry reached us and was given the number {reference} by our front desk.",
]
REQUESTS = [
    "Please arrange for the sum of {amount} to reach us no later than {date}.",
    "Our records show that {amount} remains to be paid, and we would ask you to settle it before {date}.",
    "A refund of {amount} will be sent to you on or around {date}.",
    "From {date} the charge for your plot will be {amount}, payable each quarter.",
    "We expect the work to cost {amount} and to be finished by {date}.",
]
CLOSINGS = [
    "If any of this looks wrong, ring the office and we will go through it with you.",
    "There is nothing else you need to do for now.",
    "You can reply to this letter or call in at the desk on weekday mornings.",
    "Please keep this letter with your other papers.",
]


def _paragraph(d: _Pdf, y: float, sentences: str, values: dict[str, str]) -> float:
    """Draw wrapped text from y, keeping each value on one line. Returns the y under it."""
    words = [w.replace(" ", "\0") for w in sentences.format(**{k: f"{{{k}}}" for k in values}).split()]
    lines: list[list[str]] = [[]]
    for word in words:
        word = word.format(**values)
        if lines[-1] and d.width(" ".join([*lines[-1], word])) > 470:
            lines.append([])
        lines[-1].append(word)
    for line in lines:
        text = " ".join(line).replace("\0", " ")
        d.left(64, y, text, **{k: v for k, v in values.items() if v in text})
        y -= 15
    return y - 10


def letters(rng: random.Random, folder: Path) -> DocSet:
    documents = []
    for i in range(COUNT):
        sent = date(2025, 1, 3) + timedelta(29 * i + rng.randint(0, 9))
        values = {
            "reference": f"HHA/{rng.randint(10000, 99999)}",
            "amount": usd(round(rng.uniform(25, 1800), 2)),
            "date": long_date(sent + timedelta(rng.randint(14, 60))),
        }
        first, second = rng.choice(OPENINGS), rng.choice(REQUESTS)
        closing = rng.choice(CLOSINGS)
        d = _Pdf(folder / f"letter-{i + 1:02}.pdf", "letters")
        d.font(15, bold=True).left(64, 740, "Hollyhock Housing Association")
        d.font(10)
        d.left(64, 724, "3 Invented Square, Sampleton")
        d.left(64, 690, f"{sent:%d %B %Y}")
        d.left(64, 660, f"Dear {rng.choice(PEOPLE)},")
        if rng.random() < 0.5:
            _paragraph(d, 634, f"{first} {second} {closing}", values)
        else:
            y = _paragraph(d, 634, first, values)
            _paragraph(d, y, f"{second} {closing}", values)
        d.left(64, 480, "Yours sincerely,")
        d.left(64, 450, "The accounts team")
        documents.append(d.save())
    return DocSet("letters", ("reference", "date", "amount"), documents)


# -- Two companies with similar bills -----------------------------------------


def twins(rng: random.Random, folder: Path) -> DocSet:
    documents = []
    for i in range(COUNT):
        second_company = i % 2 == 1
        month = months(COUNT)[i]
        previous = round(rng.uniform(30, 120), 2)
        paid = previous if rng.random() > 0.3 else round(previous / 2, 2)
        current = round(rng.uniform(25, 140), 2)
        values = {
            "account": "MW-550817" if second_company else "LW-204466",
            "bill_date": long_date(month + timedelta(9)),
            "due": long_date(month + timedelta(30)),
            "previous": usd(previous),
            "current": usd(current),
            "total": usd(round(previous - paid + current, 2)),
            "payments": usd(-paid),
        }
        name = f"{'marigold' if second_company else 'larkspur'}-{month:%Y-%m}.pdf"

        if not second_company:
            d = _Pdf(folder / name, "larkspur")
            d.font(17, bold=True).left(54, 740, "Larkspur Water Company")
            d.font(9.5)
            for n, (label, key) in enumerate(
                (("Account number", "account"), ("Bill date", "bill_date"), ("Due date", "due"))
            ):
                d.left(54, 704 - 16 * n, label)
                d.left(170, 704 - 16 * n, values[key], **pick(values, key))
            for n, (label, key) in enumerate(
                (
                    ("Previous balance", "previous"),
                    ("Payments", "payments"),
                    ("Current charges", "current"),
                    ("Total due", "total"),
                )
            ):
                d.left(300, 620 - 17 * n, label)
                d.right(540, 620 - 17 * n, values[key], **pick(values, key))
        else:
            d = _Pdf(folder / name, "marigold")
            d.font(17, bold=True).right(558, 748, "Marigold Water District")
            d.font(9.5)
            for x, label, key in ((54, "Total due", "total"), (200, "Due date", "due"), (380, "Account number", "account")):
                d.font(8).left(x, 710, label)
                d.font(12, bold=True).left(x, 694, values[key], **pick(values, key))
            d.font(9.5)
            d.left(54, 660, "Bill date")
            d.left(130, 660, values["bill_date"], **pick(values, "bill_date"))
            d.font(9.5, bold=True).left(54, 620, "Your charges")
            d.font(9.5)
            for n, (label, key) in enumerate(
                (("Current charges", "current"), ("Previous balance", "previous"), ("Payments", "payments"))
            ):
                d.left(54, 600 - 17 * n, label)
                d.right(300, 600 - 17 * n, values[key], **pick(values, key))
        documents.append(d.save())
    fields = ("account", "bill_date", "due", "previous", "payments", "current", "total")
    return DocSet("twins", fields, documents)


DIGITAL: tuple[Maker, ...] = (
    utility, redesign, payslips, bank, invoices, mixed_vendors, receipts, bank_varied, letters, twins,
)  # fmt: skip


# -- Scans --------------------------------------------------------------------


class Scan:
    """How a set of digital documents is printed and scanned again."""

    def __init__(self, name: str, source: Maker, dpi: int, tilt: float, noisy: bool) -> None:
        self.name, self.source, self.dpi, self.tilt, self.noisy = name, source, dpi, tilt, noisy


SCANS = (
    Scan("scan_clean", utility, 200, 0.3, False),
    Scan("scan_poor", utility, 130, 1.2, True),
    Scan("scan_payslips", payslips, 200, 0.3, False),
)

# Grey speckle with a spread of 60, made from evenly spread random bytes
_SPECKLE = [min(255, max(0, round(NormalDist(128, 60).inv_cdf((i + 0.5) / 256)))) for i in range(256)]


def _page_count(pdf: Path) -> int:
    return len(re.findall(rb"/Type\s*/Page\b", pdf.read_bytes()))


def _turn(spot: Spot, degrees: float, width: float, height: float) -> Spot:
    """Where a spot lands when its page is turned anticlockwise about the middle."""
    cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    x, y = spot.x - width / 2, spot.y - height / 2
    return replace(
        spot, x=round(width / 2 + x * cos + y * sin, 2), y=round(height / 2 - x * sin + y * cos, 2)
    )


def _print_and_scan(source: Path, out: Path, scan: Scan, angles: list[float], rng: random.Random) -> None:
    lit = liteparse.command()
    if not lit:
        raise RuntimeError("LiteParse is needed to make scans. Run ./setup.sh, or use --digital.")
    with tempfile.TemporaryDirectory() as temp:
        subprocess.run(
            [lit, "screenshot", str(source), "--dpi", str(scan.dpi), "-o", temp, "--quiet"],
            check=True,
            capture_output=True,
        )
        partial = out.with_suffix(".partial")
        c = canvas.Canvas(str(partial), pagesize=letter, invariant=1)
        for number, angle in enumerate(angles, 1):
            with Image.open(Path(temp) / f"page_{number}.png") as page:
                image = page.convert("L").rotate(angle, fillcolor=250, resample=Image.Resampling.BICUBIC)
            if scan.noisy:
                size = image.size
                raw = rng.getrandbits(8 * size[0] * size[1]).to_bytes(size[0] * size[1], "little")
                speckle = Image.frombytes("L", size, raw).point(_SPECKLE)
                image = Image.blend(image, speckle, 0.12).filter(ImageFilter.GaussianBlur(0.6))
            jpeg = io.BytesIO()
            image.save(jpeg, "JPEG", quality=70)
            jpeg.seek(0)
            c.drawImage(ImageReader(jpeg), 0, 0, WIDTH, HEIGHT)
            c.showPage()
        c.save()
        partial.replace(out)


def _scanned(scan: Scan, source: DocSet, seed: int, cache: Path, pool: ThreadPoolExecutor) -> DocSet:
    """A set as scans, drawn once and then taken from the cache."""
    recipe = Path(__file__).read_bytes() + str(liteparse.version()).encode()
    documents, jobs = [], []
    for d in source.documents:
        rng = random.Random(f"{seed}/{scan.name}/{d.name}")
        angles = [rng.uniform(-scan.tilt, scan.tilt) for _ in range(_page_count(d.path))]
        key = hashlib.sha256(recipe + d.path.read_bytes() + f"{seed}/{scan.name}".encode()).hexdigest()
        out = cache / f"{key}.pdf"
        if not out.exists():
            jobs.append(pool.submit(_print_and_scan, d.path, out, scan, angles, rng))
        fields = {k: _turn(s, angles[s.page - 1], WIDTH, HEIGHT) for k, s in d.fields.items()}
        documents.append(replace(d, path=out, fields=fields))
    for job in jobs:
        job.result()
    return DocSet(scan.name, source.fields, documents)


def generate(work: Path, seed: int = 7, scans: bool = True) -> list[DocSet]:
    """Draw every set into a folder.

    Args:
        work: Where the PDFs go. Scans already there are reused.
        seed: Chooses the made-up values.
        scans: Whether to make the scanned sets, which needs LiteParse.
    """
    made = {
        make: make(random.Random(f"{seed}/{make.__name__}"), work / f"seed-{seed}" / make.__name__)
        for make in DIGITAL
    }
    sets = list(made.values())
    if scans:
        cache = work / "scans"
        cache.mkdir(parents=True, exist_ok=True)
        with ThreadPoolExecutor(3) as pool:
            sets += [_scanned(s, made[s.source], seed, cache, pool) for s in SCANS]
    return sets
