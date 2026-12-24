"""Made-up payslips, as LiteParse lays them out."""

from __future__ import annotations


def payslip(number: int, date: str, hours: str, gross: str, ytd: str, tax: str, net: str, bonus: str = "") -> str:
    """The text of one payslip. Rows come and go, as they do on real ones."""
    bonus_row = f"Bonus                                   {bonus:>12}   {bonus:>12}\n" if bonus else ""
    return f"""Cedar & Pine Workshop Ltd.
12 Placeholder Street

Employee              Employee ID          Pay Date
Robin Sample          E-00417              {date}

Cheque No: {number}

Earnings              Rate     Hours         Current   Year to Date
Regular pay         $31.50    {hours:>6}    {gross:>12}   {ytd:>12}
{bonus_row}
Deductions                                   Current   Year to Date
Income tax                              {tax:>12}   {"(1,204.18)":>12}
Pension                                 {"(88.20)":>12}   {"(264.60)":>12}

Net Pay   {net}
"""


PAYSLIPS = {
    "2026-01.pdf": payslip(1041, "16/01/2026", "80.00", "2,520.00", "2,520.00", "(401.39)", "$2,030.41"),
    "2026-02.pdf": payslip(1077, "13/02/2026", "76.50", "2,409.75", "4,929.75", "(377.02)", "$2,244.53", "300.00"),
    "2026-03.pdf": payslip(1102, "13/03/2026", "80.00", "2,520.00", "7,449.75", "(401.39)", "$2,030.41"),
}
