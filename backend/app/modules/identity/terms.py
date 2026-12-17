"""Seller agreement terms under the Electronic Commerce Act, 2081 (2025).
The platform must hold a written/electronic agreement with each PAN/VAT-verified
seller before enabling seller activity (AGENTS.md §3.7)."""

import hashlib

SELLER_CONTRACT_VERSION = "eca-2081-seller-agreement-v1"

SELLER_CONTRACT_TERMS = """\
Himagiri Seller Agreement (Electronic Commerce Act, 2081 / 2025)
1. The seller declares it is PAN-registered and, where applicable, VAT-registered
   with the Inland Revenue Department, and provides its registration details
   truthfully for verification.
2. Official VAT billing remains exclusively in the seller's IRD-listed
   accounting system (TallyPrime/BUSY). Himagiri never issues VAT invoices.
3. The seller makes upfront disclosures of freight, delivery charges and
   delivery timelines on every consignment, and updates order status within
   48 hours (ECA 2081 disclosure and consumer-update requirements).
4. The seller accepts that freight settlement runs through licensed rails:
   prepaid LTL freight or bank-cleared funds for dispatch, and from load 21
   agency settlement only through a licensed commercial bank's tripartite
   escrow/nodal account or an NRB-licensed PSP (NRB Payment-Related Work
   Licensing Policy 2079). Himagiri holds no self-custodied wallet.
5. Transaction records are hosted in Nepal and shared only with consented
   parties (banks, with named-bank consent that expires).
6. Acceptance is electronic and timestamped UTC; the accepted terms hash is
   retained with this record.
"""

TERMS_SHA256 = hashlib.sha256(SELLER_CONTRACT_TERMS.encode()).hexdigest()
