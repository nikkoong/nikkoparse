"""The names documents tend to give things, so suggestions can use good labels.

Each entry is a category, a value type, a label, and the wordings that appear on
paper. The first wording that matches wins, so put the specific ones first.
"""

from __future__ import annotations

from typing import NamedTuple


class KnownField(NamedTuple):
    """A field that turns up in many documents."""

    category: str
    value_type: str
    label: str
    wordings: tuple[str, ...]
    # Too general to look for in running text, but clear when they are a whole label
    labels: tuple[str, ...] = ()


KNOWN_FIELDS: list[KnownField] = [
    # Billing
    KnownField("billing", "money", "Total Amount Due", ("total amount due", "amount due", "total due",), ("please pay", "amount to pay", "total to pay",)),
    KnownField("billing", "money", "Amount Due", ("amount due", "balance due",)),
    KnownField("billing", "money", "Balance Due", ("balance due", "balance owing",)),
    KnownField("billing", "money", "Amount Owed", ("amount owed", "you owe",)),
    KnownField("billing", "money", "Previous Balance", ("previous balance", "prior balance", "balance forward",)),
    KnownField("billing", "money", "Current Charges", ("current charges", "new charges", "charges this period",)),
    KnownField("billing", "money", "Payments Received", ("payments received", "payment applied", "credit applied",), ("payments",)),
    KnownField("billing", "money", "Past Due Amount", ("past due amount", "past due", "overdue balance", "overdue amount",)),
    KnownField("billing", "money", "Subtotal", ("subtotal", "sub total", "pre-tax total",), ("net", "net amount", "merchandise", "goods total", "zwischensumme", "sous-total", "netto",)),
    KnownField("billing", "money", "Tax Amount", ("tax amount", "tax", "sales tax",), ("vat", "gst", "hst", "mwst", "ust", "tva", "iva", "total tax", "total vat",)),
    KnownField("billing", "money", "Sales Tax", ("sales tax", "state tax",)),
    KnownField("billing", "money", "Grand Total", ("grand total", "invoice total", "total",), ("gross", "gross amount", "total amount", "please pay this amount", "gesamtbetrag", "gesamtsumme", "total ttc",)),
    KnownField("billing", "text", "Invoice Number", ("invoice number", "invoice #", "invoice no",), ("invoice", "inv no", "inv #", "invoice num", "rechnung nr", "rechnungsnummer", "facture no",)),
    KnownField("billing", "date", "Invoice Date", ("invoice date", "billing date", "statement date",), ("date", "date of issue", "issue date", "date issued", "bill date", "datum", "rechnungsdatum",)),
    KnownField("billing", "date", "Due Date", ("due date", "payment due", "please pay by",), ("pay by", "pay before", "due", "payment due date", "due by", "zahlbar bis", "fällig am",)),
    KnownField("billing", "date_range", "Billing Period", ("billing period", "service period", "statement period",)),
    KnownField("billing", "text", "Account Number", ("account number", "account #", "acct no",), ("account no", "a/c no",)),
    KnownField("billing", "text", "Customer Number", ("customer number", "customer #", "customer id",)),
    KnownField("billing", "text", "PO Number", ("po number", "purchase order", "p.o. number",)),
    KnownField("billing", "text", "Vendor Name", ("vendor name", "vendor", "supplier", "from",)),
    KnownField("billing", "money", "Late Fee", ("late fee", "late charge", "penalty",)),
    KnownField("billing", "money", "Discount Applied", ("discount applied", "discount", "early pay discount",)),
    KnownField("billing", "text", "Meter Number", ("meter number", "meter #", "meter id",)),
    KnownField("billing", "number", "Usage", ("usage", "consumption", "units used",)),
    KnownField("billing", "money", "Service Charge", ("service charge", "delivery charge", "base charge",)),
    # Payroll
    KnownField("payroll", "money", "Gross Pay", ("gross pay", "gross earnings", "total gross",)),
    KnownField("payroll", "money", "Net Pay", ("net pay", "net check", "take home",)),
    KnownField("payroll", "date_range", "Pay Period", ("pay period", "period ending", "pay period end",)),
    KnownField("payroll", "date", "Pay Date", ("pay date", "check date", "payment date",)),
    KnownField("payroll", "number", "Regular Hours", ("regular hours", "hours worked",)),
    KnownField("payroll", "number", "Overtime Hours", ("overtime hours", "overtime", "ot hours",)),
    KnownField("payroll", "money", "Hourly Rate", ("hourly rate", "rate of pay", "pay rate",)),
    KnownField("payroll", "money", "Federal Tax Withheld", ("federal tax withheld", "federal tax", "federal income tax", "fed tax withheld",)),
    KnownField("payroll", "money", "State Tax Withheld", ("state tax withheld", "state tax", "state income tax",)),
    KnownField("payroll", "money", "Social Security Tax", ("social security tax", "social security", "fica social security", "ss tax",)),
    KnownField("payroll", "money", "Medicare Tax", ("medicare tax", "medicare", "fica medicare",)),
    KnownField("payroll", "money", "Total Deductions", ("total deductions", "deductions total",)),
    KnownField("payroll", "money", "Health Insurance", ("health insurance", "medical deduction", "medical premium",)),
    KnownField("payroll", "money", "401(k) Contribution", ("401k", "401(k)", "retirement contribution",)),
    KnownField("payroll", "money", "YTD Gross", ("ytd gross", "year to date gross", "ytd earnings",)),
    KnownField("payroll", "text", "Employee ID", ("employee id", "employee #", "employee number",)),
    KnownField("payroll", "text", "Employee Name", ("employee name", "employee",)),
    KnownField("payroll", "text", "Employer Name", ("employer name", "employer", "company name",)),
    KnownField("payroll", "money", "Bonus", ("bonus", "incentive pay",)),
    KnownField("payroll", "number", "Vacation Hours", ("vacation hours", "vacation", "pto balance",)),
    # Insurance
    KnownField("insurance", "text", "Policy Number", ("policy number", "policy #", "policy id",)),
    KnownField("insurance", "text", "Policy Holder", ("policy holder", "named insured", "insured",)),
    KnownField("insurance", "date", "Policy Effective Date", ("policy effective date", "effective date", "coverage start", "policy effective",)),
    KnownField("insurance", "date", "Policy Expiration Date", ("policy expiration date", "expiration date", "coverage end", "expires",)),
    KnownField("insurance", "money", "Premium Amount", ("premium amount", "premium", "monthly premium", "annual premium",)),
    KnownField("insurance", "money", "Deductible", ("deductible", "annual deductible",)),
    KnownField("insurance", "money", "Copay", ("copay", "co-payment", "office visit copay",)),
    KnownField("insurance", "money", "Out-of-Pocket Maximum", ("out-of-pocket maximum", "out-of-pocket", "oop max", "maximum out-of-pocket",)),
    KnownField("insurance", "money", "Coverage Amount", ("coverage amount", "coverage limit", "policy limit",)),
    KnownField("insurance", "text", "Member ID", ("member id", "subscriber id", "member #",)),
    KnownField("insurance", "text", "Claim Number", ("claim number", "claim #", "claim id",)),
    KnownField("insurance", "date", "Date of Service", ("date of service", "service date", "dos",)),
    KnownField("insurance", "text", "Provider Name", ("provider name", "provider", "doctor", "physician",)),
    KnownField("insurance", "money", "Billed Amount", ("billed amount", "charged amount", "charges",)),
    KnownField("insurance", "money", "Plan Paid", ("plan paid", "insurance paid", "amount paid",)),
    KnownField("insurance", "money", "Patient Responsibility", ("patient responsibility", "member responsibility", "you owe",)),
    KnownField("insurance", "text", "Vehicle Make", ("vehicle make", "make", "auto make",)),
    KnownField("insurance", "text", "Vehicle Model", ("vehicle model", "model",)),
    KnownField("insurance", "text", "VIN", ("vin", "vehicle identification number",)),
    KnownField("insurance", "text", "Insurance Company", ("insurance company", "insurer", "carrier",)),
    # Legal
    KnownField("legal", "text", "Case Number", ("case number", "docket number", "case #",)),
    KnownField("legal", "text", "Court Name", ("court name", "court", "jurisdiction", "venue",)),
    KnownField("legal", "text", "Plaintiff", ("plaintiff", "claimant", "petitioner",)),
    KnownField("legal", "text", "Defendant", ("defendant", "respondent",)),
    KnownField("legal", "date", "Filing Date", ("filing date", "date filed", "filed",)),
    KnownField("legal", "date", "Hearing Date", ("hearing date", "court date", "appearance date",)),
    KnownField("legal", "money", "Judgment Amount", ("judgment amount", "judgment", "award",)),
    KnownField("legal", "money", "Settlement Amount", ("settlement amount", "settlement",)),
    KnownField("legal", "text", "Attorney Name", ("attorney name", "attorney", "counsel", "lawyer",)),
    KnownField("legal", "date", "Lease Start Date", ("lease start date", "lease start", "commencement date", "move-in date",)),
    KnownField("legal", "date", "Lease End Date", ("lease end date", "lease end", "expiration", "move-out date",)),
    KnownField("legal", "money", "Monthly Rent", ("monthly rent", "rent", "rent amount",)),
    KnownField("legal", "money", "Security Deposit", ("security deposit", "deposit",)),
    KnownField("legal", "text", "Landlord Name", ("landlord name", "landlord", "lessor", "property owner",)),
    KnownField("legal", "text", "Tenant Name", ("tenant name", "tenant", "lessee", "renter",)),
    # Real estate
    KnownField("real_estate", "text", "Property Address", ("property address", "subject property", "property",)),
    KnownField("real_estate", "money", "Purchase Price", ("purchase price", "sale price", "contract price",)),
    KnownField("real_estate", "money", "Down Payment", ("down payment", "earnest money",)),
    KnownField("real_estate", "money", "Loan Amount", ("loan amount", "mortgage amount", "principal balance",)),
    KnownField("real_estate", "percent", "Interest Rate", ("interest rate", "apr", "rate",)),
    KnownField("real_estate", "money", "Monthly Payment", ("monthly payment", "payment", "piti",)),
    KnownField("real_estate", "date", "Closing Date", ("closing date", "settlement date", "close of escrow",)),
    KnownField("real_estate", "money", "Closing Costs", ("closing costs", "total closing costs",)),
    KnownField("real_estate", "money", "Property Tax", ("property tax", "annual property tax",)),
    KnownField("real_estate", "text", "Parcel Number", ("parcel number", "parcel", "apn", "tax id",)),
    KnownField("real_estate", "number", "Square Footage", ("square footage", "square feet", "sq ft", "living area",)),
    KnownField("real_estate", "text", "Lot Size", ("lot size", "acreage", "acres",)),
    # Medical
    KnownField("medical", "text", "Patient Name", ("patient name", "patient",)),
    KnownField("medical", "text", "Patient ID", ("patient id", "medical record number", "mrn",)),
    KnownField("medical", "date", "Date of Birth", ("date of birth", "dob", "birthdate",)),
    KnownField("medical", "date", "Visit Date", ("visit date", "encounter date", "service date",)),
    KnownField("medical", "text", "Facility Name", ("facility name", "facility", "hospital", "clinic",)),
    KnownField("medical", "text", "Attending Physician", ("attending physician", "attending", "doctor", "physician",)),
    KnownField("medical", "text", "Diagnosis", ("diagnosis", "primary diagnosis",)),
    KnownField("medical", "text", "Procedure Code", ("procedure code", "cpt", "cpt code",)),
    KnownField("medical", "money", "Total Charges", ("total charges", "billed amount",)),
    KnownField("medical", "money", "Patient Balance", ("patient balance", "amount due", "you owe",)),
    KnownField("medical", "text", "Prescription Name", ("prescription name", "prescription", "medication", "drug name",)),
    KnownField("medical", "text", "Dosage", ("dosage", "strength", "dose",)),
    # Tax
    KnownField("tax", "number", "Tax Year", ("tax year", "filing year",)),
    KnownField("tax", "text", "Employer EIN", ("employer ein", "ein", "federal id",)),
    KnownField("tax", "text", "Employee SSN", ("employee ssn", "ssn", "social security", "taxpayer id",)),
    KnownField("tax", "money", "Wages (Box 1)", ("box 1", "wages", "federal taxable wages",)),
    KnownField("tax", "money", "Federal Tax Withheld (Box 2)", ("box 2", "federal tax withheld", "federal withholding",)),
    KnownField("tax", "money", "Refund Amount", ("refund amount", "refund",)),
    KnownField("tax", "money", "Amount Owed to IRS", ("amount owed to irs", "amount owed", "balance due", "you owe",)),
    KnownField("tax", "money", "Adjusted Gross Income", ("adjusted gross income", "agi",)),
    # Banking
    KnownField("banking", "text", "Account Number", ("account number", "account #", "acct",)),
    KnownField("banking", "date", "Statement Date", ("statement date", "as of date",)),
    KnownField("banking", "money", "Beginning Balance", ("beginning balance", "opening balance", "balance forward",)),
    KnownField("banking", "money", "Ending Balance", ("ending balance", "closing balance", "current balance",)),
    KnownField("banking", "money", "Total Deposits", ("total deposits", "total credits", "deposits",)),
    KnownField("banking", "money", "Total Withdrawals", ("total withdrawals", "total debits", "withdrawals",)),
    KnownField("banking", "money", "Interest Earned", ("interest earned", "interest paid",)),
    KnownField("banking", "text", "Routing Number", ("routing number", "aba", "routing #",)),
    KnownField("banking", "money", "Credit Limit", ("credit limit", "credit line",)),
    KnownField("banking", "money", "Minimum Payment Due", ("minimum payment due", "minimum payment", "minimum due",)),
    # Utilities
    KnownField("utilities", "text", "Service Address", ("service address", "premises address",)),
    KnownField("utilities", "money", "Electric Charges", ("electric charges", "electric", "electricity",)),
    KnownField("utilities", "money", "Gas Charges", ("gas charges", "gas", "natural gas",)),
    KnownField("utilities", "money", "Water Charges", ("water charges", "water",)),
    KnownField("utilities", "number", "Usage (kWh)", ("kwh", "usage kwh", "kilowatt hours",)),
    KnownField("utilities", "number", "Previous Read", ("previous read", "prior read",)),
    KnownField("utilities", "number", "Current Read", ("current read", "present read",)),
    # Travel
    KnownField("travel", "text", "Reservation Number", ("reservation number", "reservation", "confirmation number", "booking id",)),
    KnownField("travel", "date", "Check-In Date", ("check-in date", "check-in", "arrival date", "check in date",)),
    KnownField("travel", "date", "Check-Out Date", ("check-out date", "check-out", "departure date", "check out date",)),
    KnownField("travel", "number", "Number of Nights", ("number of nights", "nights", "length of stay",)),
    KnownField("travel", "money", "Room Rate", ("room rate", "nightly rate", "daily rate",)),
    KnownField("travel", "text", "Guest Name", ("guest name", "guest", "traveler",)),
    KnownField("travel", "text", "Flight Number", ("flight number", "flight", "flight #",)),
    KnownField("travel", "text", "Ticket Number", ("ticket number", "ticket", "e-ticket",)),
]
