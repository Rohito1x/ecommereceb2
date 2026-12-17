H I M A G I R I · B I R G U N J – K A T H M A N D U 

# **Business Model** 

Clients, pricing and how the revenue is actually earned 

One corridor. Three revenue lines. Three payers. This document describes the business precisely enough to sell it, fund it and audit it: who the client is, what they buy, what they refuse to buy, what each transaction earns, and which assumptions would break the model if wrong. It is the commercial companion to the system design. 

**WHAT WE SELL** Supplier workflow software, shared-cargo capacity, and consented credit data. No goods, no trucks, no loans. 

**WHO PAYS YEAR 1** Shippers pay freight. Suppliers 215 trips, 1,000 consignments, 8 pay software. Banks pay for the suppliers, 60 wholesalers, NPR data file. Carriers are paid, never 7.95 lakh revenue. charged. 

**Version** 1.1 (Nepal Market Patched)  · **December 2026** · **Status** For pilot  · **Owner** Founder Companion documents: _Himagiri Business Plan_ , _Target Customer Deep Research_ , _Nepal Market Deep Research_ , _System Design_ . Where this document disagrees with the fact-check log on a number, the fact-check wins. 

## **<mark>Contents</mark>** 

- 1 The model in one page 

- 2 The market we are actually addressing 

- 3 The client map: five segments, three payers 

- 4 Segment A — the anchor supplier 

- 5 Segment B — the wholesaler 

- 6 Segment C — the contractor 

- 7 Segment D — the carrier and broker 

- 8 Segment E — the bank 

- 9 Who we do not sell to 

- 10 Revenue model and pricing 

- 11 Unit economics 

- 12 Revenue build, Year 1 to Year 3 

- 13 Pricing evidence and willingness to pay 

- 14 Sensitivity and what breaks the model 

- 15 Go-to-market sequence 

- 16 Client validation plan 

- 17 Kill criteria and sources 

|**3**|**3**|**7.95**|**3,186**|**48h**|
|---|---|---|---|---|
|REVENUE LINES|PAYERS|NPR LAKH, YEAR 1|NPR TAKE PER TRIP,|CARRIER|
||||Y1 AVG|SETTLEMENT|



**How to read this document.** Sections 1–3 are the shape of the business. Sections 4–9 are the client, in enough detail to qualify one in a fifteen-minute meeting. Sections 10–14 are the money. Sections 15–17 are how it gets tested and when it should stop. 

## **<mark>1. The model in one page</mark>** 

Himagiri is the operating system of one trade corridor. It does not sell goods and it does not lend money. It sells the workflow that makes a consignment move, and the record that makes it financeable. 

|**Layer**|**Who buys**|**What they get**|**Price**|**Year 1**|
|---|---|---|---|---|
|**Supplier SaaS**|Factories, authorised<br>importers, large<br>distributors|Order capture, catalogue, bilty,<br>VCTS manifest, udharo ledger,<br>Tally export|NPR 2,500/month<br>per tenant|NPR 0.90<br>lakh|
|**Shared cargo**|The same suppliers and<br>their wholesalers|LTL pooling, carrier assignment,<br>POD, 48-hour settlement after<br>cleared funds|10% of freight (8–<br>12% band)|NPR 6.85<br>lakh|
|**Credit data**|Banks and BFIs|Consented cash-flow and delivery<br>file on a borrower|NPR 5k–15k flat fee<br>(base) or 1–1.5%<br>origination (upside)|— (Year 3)|
|**Other / pilot**<br>**setup**|Anchor suppliers|Initial catalogue migration & Tally<br>mapping|Fixed pilot setup|NPR 0.20<br>lakh|
|**Total Year 1**||||**NPR 7.95**<br>**lakh**|



##### **Four rules that define the model:** 

1. **No goods commission.** Wholesale margins are 3–8% for distributors and 3–6% on cement and rod. A 2– 5% take on goods invites immediate bypass. We never touch the goods price. 

2. **No balance sheet.** The bank funds credit; we supply the file. Lending without a licence is not a growth strategy, it is an exit event. 

3. **No assets.** No trucks, no godowns, no inventory. Capacity is bought per trip from carriers who already own it. 

4. **NRB-safe settlement & prepaid LTL gate.** The first 10–20 concierge loads run on clean principal freight-forwarding invoices with prepaid or ≤7-day anchor shipper terms and a hard float cap of 2× monthly gross margin. From load 21, agency settlement runs strictly through a **licensed commercial bank's tripartite escrow/nodal account or an NRB-licensed PSP partner** (ConnectIPS/Fonepay) — never a self-managed escrow, to stay compliant with NRB's Payment-Related Work Licensing Policy 2079 (2023). On pooled LTL trucks, freight is prepaid by the anchor supplier or cleared via ConnectIPS/QR prior to dispatch so a single wholesaler's delayed cheque never breaks the 48-hour carrier payout. 

**The one sentence.** Shippers — suppliers and the wholesalers who buy from them — pay for the freight that moves; suppliers also pay to run their counter on Himagiri; the bank pays for the record that comes out. Carriers are paid, never charged. Wholesalers alone pay nothing, because they are the demand that makes the other three work. 

### **1.1 What the client is actually buying** 

No supplier wakes up wanting software. He buys one of four outcomes, in this order: 

|**Outcome**|**What it replaces**|**How it is priced against**|
|---|---|---|
|Cash recovered from udharo|Verbal credit, notebook ageing, post-dated<br>cheques|One avoided bad debt pays for years<br>of subscription|
|A filled truck at a known rate|Phone calls to three brokers, syndicate pricing|10% of a freight bill that is already<br>being paid|
|Bilty, POD & VCTS<br>compliance|Manual paperwork, shortage disputes,<br>domestic/LTL VCTS errors|One NPR 50,000 VCTS fine equals 20<br>months of SaaS|
|A rep's time back|Order errors, re-keying, site visits that do not<br>convert|One sales rep costs NPR 25,000–<br>40,000/month|



**Policy watch (November 2026 VCTS–Customs proposal):** The Ministry of Finance has proposed autolinking Customs declarations directly to VCTS for imported goods. If enacted, manual VCTS entry pain will shrink for Birgunj border importers while remaining mandatory for domestic manufacturers and secondary LTL redistribution. Lead every sales pitch with **udharo recovery and pooled freight savings** ; treat VCTS/bilty automation as a compliance safeguard rather than the sole wedge. 

### **1.2 Improved Nepali-market system & operational design** 

The platform architecture is deliberately trimmed to match how Nepali distributors, wholesalers, and carriers actually operate—avoiding portal bloat and multi-channel maintenance overhead. 

|**Design Pillar**|**Nepal-Market Rule**|**What Is Deferred (Phase 2+)**|
|---|---|---|
|**Channels**|**WhatsApp + mobile PWA link**(zero app<br>install, phone-OTP login). Covers buyers,|Viber bot and native mobile apps (only add<br>Viber if an anchor explicitly requires it).|
||reps, and driver POD check-ins.||



|**Design Pillar**|**Nepal-Market Rule**|**What Is Deferred (Phase 2+)**|
|---|---|---|
|**Catalog & pricing**|**Tally/BUSY Excel import**+ WhatsApp<br>photo-to-order. KYC-gated dealer-tier rate<br>cards and SKU unit conversions (kg, coil,<br>bundle, piece). Sellers keep official VAT<br>billing in IRD-listed software.|Public open-marketplace pricing or<br>replacing Tally/BUSY accounting.|
|**Zone LTL pooling**|Pool**compatible categories**(mixed<br>hardware, electricals, pipes, fasteners —<br>never waiting for identical SKUs) on fixed<br>weekly dispatch cutoffs, capped at**2–3**<br>**adjacent Kathmandu drop zones**(e.g.,<br>Kalanki–Balkhu or Teku–Tripureshwor) or a<br>mini-truck local split to prevent 10-tonne<br>detention.|Automated multi-stop VRPs and live GPS<br>telematics (WhatsApp check-post updates<br>at Mugling/Thankot suffice in Phase 1).|
|**Core monolith (5**<br>**modules)**|1. Identity & PAN/VAT KYC · 2. Catalog &<br>Orders · 3. Zone LTL Pooling · 4. Docs (Bilty,<br>VCTS, Photo+OTP POD) · 5. Udharo Ledger<br>& Tally Export. Backed by**PostgreSQL**<br>(outbox queue) + object storage.|Microservices, separate message brokers,<br>and live bank credit APIs.|
|**Compliance boundary**|Written/electronic PAN/VAT seller contracts,<br>upfront freight/delivery disclosures, and 48-<br>hour business-detail updates per the<br>**Electronic Commerce Act, 2081 (2025)**;<br>NRB-licensed bank/PSP settlement rails.|Self-custodied escrow wallets or balance-<br>sheet lending.|



## **<mark>2. The market we are actually addressing</mark>** 

The addressable market is not "Nepal's GDP". It is the movement and financing of imported goods into Kathmandu through one gateway, in one vertical. That is a smaller, denser, more honest number. 

### **2.1 Top-down: the corridor** 

|**Step**|**Value**|**Basis**|
|---|---|---|
|Nepal imports, FY 2025/26|NPR 2,096B|Department of Customs|
|Birgunj share of import value|46.9%|Customs; not the often-quoted 60%|
|Birgunj-origin import value|~NPR 983B|46.9% × 2,096B|
|Inbound road freight as share of cargo<br>value|4–6%|Plan assumption; ADB logistics cost is<br>higher but includes more than line-haul|
|Birgunj-origin freight spend|NPR 39–59B|4–6% × 983B|
|Hardware, electricals and construction<br>materials share|15–20%|Assumption to validate against import line<br>items|
|Vertical freight spend on the corridor|NPR 6–12B|15–20% × 39–59B|
|Platform take|8–12%|Model|
|Revenue at 100% share|NPR 0.5–1.4B|Not a forecast|
|**Revenue at a realistic 10–20% share,**<br>**five years**|**NPR 5–28 crore**|The range that matters|



The business plan's own long-term estimate (NPR 2–2.5 crore at roughly 1% of corridor freight) is deliberately below this range. Conservative is the correct direction for a plan that has to survive contact with a corridor. 

### **2.2 Bottom-up: the businesses that exist** 

|**Indicator**|**Value**|**Why it matters**|
|---|---|---|
|Business establishments|923,356|The census universe; 95.4% are micro|
|Wholesale and retail share of GDP|14.09%|The sector we serve is large, thin-<br>margined and informal|
|Wholesale/retail share of MSMEs|53.9%|Most MSMEs are traders, not makers|
|VAT-registered taxpayers|378,268|The realistic formal universe|
|MSMEs using formal credit|~17%|The information gap the credit line<br>monetises|
|MSME finance gap|USD 3.6–6B|Large, but only a bank can close it|
|MSME NPL ratio|~8.5% vs 5.07% system|Why banks want better data, not more<br>borrowers|
|VCTS-registered firms|6,100+|Compliance is already a habit in the<br>target segment|



**What this means for the client definition:** target the top 1–3% of wholesalers by turnover, not the census. A corridor platform with 60 active wholesalers in Year 1 is not a small business; it is the right density for one lane. 

## **<mark>3. The client map: f</mark> i** **<mark>ve segments, three payers</mark>** 

|**Segment**|**Who they are**|**Year 1 count**|**What they get**|**Pay?**|
|---|---|---|---|---|
|**A. Anchor**<br>**supplier**|Factory, authorised importer<br>or large distributor of<br>hardware and electricals|8 live, 3 paying<br>average|Order-to-bilty console,<br>freight, udharo ledger|**Yes**— SaaS and<br>freight|
|**B. Wholesaler**|Hardware shop, 2–10 staff,<br>500–5,000 SKUs|60|Ordering, quotations,<br>delivery notes, site<br>ledger|Freight only; no<br>software fee|
|**C. Contractor**|The wholesaler's real<br>customer; builds houses,<br>shops, small projects|No account|WhatsApp quotation,<br>delivery on site, running<br>ledger|No — stays on<br>WhatsApp|
|**D. Carrier /**<br>**broker**|1–10 truck owners, Birgunj<br>and Kathmandu; brokers who<br>match loads|3–5 carriers|Filled loads, backhaul,<br>48-hour payment,<br>detention proof|No —**paid by us**|
|**E. Bank**|Commercial bank or BFI with<br>MSME and priority-sector<br>targets|1 pilot|Consented, verified<br>cash-flow and delivery<br>file|**Yes**— origination<br>fee|



**The three payers are A, B and E.** A pays software and freight; B pays freight but never a subscription; E pays per credit file. D is paid, never charged — the freight take is earned on the shipper side and the carrier receives the full negotiated rate. C is the end demand and never becomes a payer or a user. 

**Why not charge the buyer?** Wholesalers compare every product to a NPR 299/month khata app or a free notebook. They will pay for freight because it is already a cash cost, but they will not pay for software. Charging them would trade a small fee for the demand density that makes the corridor work. 

## **<mark>4. Segment A — the anchor supplier</mark>** 

### **4.1 Profile** 

|**Attribute**|**Typical**|
|---|---|
|Legal form|Pvt. Ltd., PAN and VAT registered|
|Turnover|NPR 1–10 crore/month; sweet spot NPR 2–6 crore|
|Staff|10–40, including 4–12 field sales reps|
|SKUs|300–3,000|
|Customers|150–800 dealers and wholesalers|
|Systems|Tally or BUSY for accounts; notebook or Excel for orders; WhatsApp for everything<br>else|
|Fleet|None, or 1–3 trucks; mostly hired|
|Credit given|30–90 days to dealers, sometimes more|
|Margin|8–22% depending on category; cement thin, electricals and fittings better|



### **4.2 A day in the life** 

Orders arrive by phone and WhatsApp from 8am. A counter clerk writes them in a book, then re-types them into Tally at night. Two reps are on the road; nobody knows which dealers they actually visited. A truck is booked by calling a broker, who quotes a rate that moves with the day. The bilty is written by hand. The VCTS entry is done by one person who knows the portal, and when it is down, the truck waits. At month end the accountant produces an ageing report that is already three weeks old, and the owner calls the five dealers he remembers owing the most. 

### **4.3 Pain, ranked by what they will pay to fix** 

|**Pain**|**Frequency**|**Cost**|**Will they pay?**|
|---|---|---|---|
|Overdue udharo and bad debt|Daily|Very high|**Yes — this is the wallet**|
|Order errors: wrong SKU, wrong rate|Daily|Medium–high|Yes, if it saves a rep's time|
|Stockouts on fast movers|Weekly|High|Yes|
|Freight cost and empty return|Weekly|High|**Yes — measurable**|
|VCTS and bilty paperwork, fines|Per<br>consignment|Medium, with<br>tail risk|**Yes — fear-driven**|
|Reps not visiting, or fake visits|Weekly|Medium|Yes; Byapar Sayogi already sells this|
|Dead stock|Quarterly|High|Maybe|
|Demand visibility by area|Monthly|Medium|Later|



### **4.4 Buying triggers** 

1. A dealer defaults or a cheque bounces, and the owner cannot reconstruct the ledger. 

2. A VCTS penalty or a truck held at the check post. 

3. A big project order arrives and he cannot fill a truck alone. 

4. A competitor starts delivering in two days instead of five. 

5. A bank asks for statements he cannot produce in a usable form. 

### **4.5 Decision unit and sales cycle** 

|**Role**|**Position**|
|---|---|
|Owner or managing director|**Decides.**One person, no committee.|
|Accountant or CA|Influencer. Fears change and audit exposure; win him with Tally export and clean VAT.|
|Senior sales rep|Influencer. Fears surveillance; win him with fewer order errors and better collection.|
|Godown keeper|Influencer. Fears extra work; win him with a scan, not a spreadsheet.|



**Cycle:** 2–6 weeks to a paid pilot, 2–8 weeks to expand. The winning move is to get the CA on side early and give the senior rep a visible win. 

### **4.6 Objections, and the honest answer** 

|**Objection**|**What it means, and the answer**|
|---|---|
|"Tally already does this."|"We do not touch your books. We sit before Tally: orders, bilty, freight, udharo<br>follow-up. One-click export."|
|"My reps won't use it."|"Your rep sends a WhatsApp link; the order lands in your console. The dealer<br>installs nothing."|
|"IRD will see everything."|"VCTS is already mandatory and separate. We are not your billing software;<br>you keep issuing bills in your listed system."|
|"What if my dealers buy direct?"|"The dealer orders from you, not from us. You own the price and the<br>relationship. We never sell goods."|
|"Give me a discount."|Anchor to one avoided fine or one filled truck, never to a software list price.|
|"Come after Dashain."|"Then give me one consignment now, not a rollout."|



### **4.7 The fifteen-minute qualification** 

A supplier is worth a second visit only if all seven answers are yes: 

|**#**|**Question**|**Pass**|
|---|---|---|
|1|Does the owner decide, without a board?|Yes|
|2|More than 150 active dealers?|Yes|
|3|More than 300 SKUs with units that need conversion (kg,<br>piece, foot, coil)?|Yes|
|4|Runs Tally or BUSY, and will export?|Yes|
|5|Books at least one hired truck a week to Kathmandu?|Yes|
|6|Gives 30 days or more of credit to dealers?|Yes|
|7|Will commit to three paid consignments in 90 days if the<br>software is free during the pilot?|Yes|



## **<mark>5. Segment B — the wholesaler</mark>** 

### **5.1 Profile** 

|**Attribute**|**Typical**|
|---|---|
|Legal form|Proprietorship or Pvt. Ltd.; PAN, often VAT|
|Turnover|NPR 20 lakh–2 crore/month|



|**Attribute**|**Typical**|
|---|---|
|Staff|2–10: owner, counter staff, helper, tempo driver|
|SKUs|500–5,000|
|Customers|Contractors, masons, small retailers, walk-in|
|Credit given|Heavy, per contractor and per site; 30–120 days|
|Margin|3–6% on cement and rod; 15–30% on fittings and electricals|



### **5.2 Why they are free, and why that is not charity** 

A wholesaler who orders through Himagiri does three things that no marketing budget can buy: he gives the supplier a reason to stay, he creates the consignment volume that makes pooling work, and he generates the payment record that becomes the bank file. Charging him NPR 299/month would cost more in lost density than it earns. 

##### **What he gets, at no charge:** 

- Order from a supplier without a phone call or a visit. 

- A written quotation he can forward to the contractor. 

- 

- A delivery note and POD that ends the "I ordered 20, you sent 18" argument. 

- 

- A site ledger per contractor, so udharo is visible. 

- 

- Freight that is cheaper than his own broker, because the truck is pooled. 

### **5.3 What he will not do** 

|**Refusal**|**Design response**|
|---|---|
|Install an app|WhatsApp link and a browser page; no install, no password on first use|
|Pay a subscription|Free forever; monetise the supplier and the truck|
|Enter data twice|One order creates the quotation, delivery note and ledger entry|
|Change his khata|We add a site ledger; we do not replace his book|
|Reveal his contractor list|The supplier sees orders, not the wholesaler's customer book|



**How a wholesaler becomes revenue without paying:** 60 wholesalers produce roughly 1,000 consignments in Year 1, about 17 each. At a NPR 680 take per consignment that is roughly NPR 11,300 of freight gross margin per wholesaler per year. Acquisition cost is a field visit, not a media budget. 

## **<mark>6. Segment C — the contractor</mark>** 

The contractor is the end demand and never becomes a user. He buys on udharo against a site, negotiates hard, orders in mixed units by phone, and pays in instalments after his client pays him. 

|**What he needs**|**Where it lives in the product**|
|---|---|
|A written quotation he can show his<br>client|Quotation generated by the wholesaler, sent on WhatsApp|
|A running site ledger|Site-level account under the wholesaler, not a contractor login|
|Delivery on site, not at the shop|Delivery address on the consignment, POD with photo and OTP|
|A record of what was ordered and<br>delivered|Immutable order and POD, visible to both sides|



**Do not build a contractor app.** The contractor's phone is a WhatsApp phone. Every attempt to move him onto a login adds friction to the wholesaler's counter, which is where the order is actually placed. 

## **<mark>7. Segment D — the carrier and broker</mark>** 

### **7.1 The carrier's economics** 

|**Item**|**Value**|
|---|---|
|Fleet|1–10 trucks; 10–11 tonne two-axle is common|
|Official freight benchmark, Birgunj–|NPR 31,446 per 10-tonne trip|
|Kathmandu||
|Negotiated carrier cost in the plan|~NPR 28,300 per trip|
|Payment terms today|15–60 days from shipper; faster from a good broker|
|Utilisation|Empty or partial return is the norm|



### **7.2 The broker is the incumbent, not the enemy** 

A Birgunj broker matches loads by phone, takes NPR 500–2,000 per load or 10–25% of freight, and provides the thing software cannot: he knows the truck and the shipper, and he handles the dispute. Himagiri does not remove him. It gives him a second lane and a payment guarantee. 

### **7.3 Why a carrier cooperates** 

|**What we offer**|**What it is worth to him**|
|---|---|
|Filled backhaul|His single largest source of lost revenue|
|Payment in 48 hours after cleared<br>funds|Versus 15–60 days; worth more than a 2% rate cut|
|Detention proof from timestamped<br>events|Waiting time becomes a paid line instead of an argument|
|POD evidence against false damage<br>claims|Protects him from the shipper's claim|
|No undercutting of base rates|We position as a load filler, not a rate war|



The freight take is earned on the shipper side. The carrier is paid the negotiated rate; the spread is the platform's revenue. The carrier never sees a deduction called "commission". 

## **<mark>8. Segment E — the bank</mark>** 

### **8.1 What the bank buys** 

Not a score, not a guarantee, not a lead list. A consented file on a named borrower containing twelve months of orders, delivery performance, payment behaviour and disputes, assembled from records the bank cannot otherwise see. 

|**Bank problem**|**What the file answers**|
|---|---|
|MSME lending is expensive to<br>underwrite|Cash-flow and delivery history in one pack instead of three visits|
|Collateral is missing|Verified trade record substitutes for part of the assessment|



|**Bank problem**|**What the file answers**|
|---|---|
|CIB is negative-only|Positive repayment and delivery behaviour, not just defaults|
|Priority-sector targets|A pipeline of formal, VAT-registered traders|
|Portfolio NPL around 8.5% for MSMEs|Behavioural data that separates good from bad within the segment|



### **8.2 The economics of one referral** 

|**Item**|**Value**|
|---|---|
|Minimum SME ticket at a commercial bank|~NPR 2.5 million (UNESCAP, 2020)|
|Working assumption for a corridor borrower|NPR 20–30 lakh|
|Fee structure (NRB-safe base / upside)|**NPR 5,000–15,000 flat per verified file**(base) or 1–1.5%<br>origination (upside)|
|Revenue per file|**NPR 10,000–15,000 (flat) / NPR 20,000–45,000**<br>**(percentage)**|
|Year 1 credit revenue|Nil — the pilot starts in Month 12 and the LOI is targeted at Month<br>15–18|
|First credit revenue, Year 3|NPR 20.0 lakh, implying ~NPR 13.3 crore financed|



**Why 1–1.5% is the right order of magnitude, and why it is not yet proven.** It is priced against the bank's cost of originating and monitoring a small business loan, not against a software licence. No Nepali benchmark for platform origination fees was found in this research, so the rate must be agreed in the pilot contract. Because NRB tightly regulates BFI service charges and third-party commissions, treat a **flat verification fee (NPR 5,000–15,000/file)** or bank-sponsored supplier SaaS subsidies as the realistic Year 3 base, with 1–1.5% origination as contractual upside. 

### **8.3 What the bank will insist on** 

- Consent that names the bank and expires. 

- 

- Data hosted in Nepal, or a contractual equivalent. 

- 

- No recommendation language: the file presents facts, the bank decides. 

- 

- Audit access and a named contact for disputes. 

- 

- Deletion on revocation, with a written certificate. 

- 

## **<mark>9. Who we do not sell to</mark>** 

A business model is also a list of refusals. These are the clients that look attractive and are not. 

|**Not a client**|**Why not**|**What to do instead**|
|---|---|---|
|Single-shop retailer|No freight volume, no dealer network,<br>price-sensitive to zero|Serve through the wholesaler he already buys<br>from|
|Manufacturer with own fleet<br>and ERP|Already has the workflow;<br>procurement cycle is 9–18 months|Revisit at 50+ tenants, not before|
|Large FMCG with distributor<br>management software|Global system, no local decision power|Partner as a supplier later, not a tenant|
|Pure importer with no<br>distribution|Needs customs and clearing, not<br>order-to-bilty|Refer to a CHA partner|
|Government or public<br>procurement|Tender cycles, payment delays,<br>political risk|Ignore in Year 1–2|



|**Not a client**|**Why not**|**What to do instead**|
|---|---|---|
|Anyone asking for credit|We are not a lender and will not|Route to the bank pilot, with consent|
|from us|become one||



## **<mark>10. Revenue model and pricing</mark>** 

### **10.1 Three lines, three formulas** 

|**Line**|**Formula**|**Year 1**|**Year 2**|**Year 3**|
|---|---|---|---|---|
|SaaS|Paying tenants × NPR 2,500 × 12|0.90|3.60|10.50|
|Freight|Trips × take per trip|6.85|27.30|59.30|
|Credit data|Verified files (flat fee base) / 1.5%|—|—|20.00|
||upside||||
|Other (pilot setup)|Catalogue & Tally onboarding|0.20|—|—|
|**Total, NPR lakh**||**7.95**|**30.90**|**89.80**|



Year 1 and Year 2 carry no credit revenue. The bank pilot starts in Month 12 and the LOI is targeted at Month 15–18, so the first referral fees land in Year 3; remove them and Year 3 is NPR 69.8 lakh. Gross freight moved is roughly NPR 67 lakh in Year 1 and is never revenue. 

### **10.2 SaaS pricing** 

|**Tier**|**Monthly**|**Included**|**Who it fits**|
|---|---|---|---|
|Starter|NPR 2,500|1 branch, 500 SKUs, 3 users, bilty|Base case; most Year 1 tenants|
|||and VCTS||
|Growth|NPR 5,000|3 branches, 2,000 SKUs, 10 users,|Mid distributor with field reps|
|||udharo reminders||
|Multi-branch|NPR 9,000|Unlimited SKUs, 25 users,|Only where the owner already pays|
|||consolidated stock|for field software|



**Terms:** first 90 days free for an anchor supplier who commits to a three-consignment paid freight pilot. No lane exclusivity is required, and none is promised. Monthly billing, no annual lock-in, cancel with 30 days' notice. The plan recognises NPR 2,500 per tenant and does not assume upsell. 

### **10.3 Freight pricing** 

The list price is **10% of freight spend** , inside an 8–12% band. On the official benchmark of NPR 31,446 per 10-tonne Birgunj–Kathmandu trip, that is about **NPR 3,150 per truck** . For LTL, the same money is expressed per consignment: 

```
2–3 adjacent Kathmandu drop zones (4–6 consignments) × NPR 525–790 each  ≈  NPR 3,150 per truck
flat alternative: NPR 750–1,500 per consignment, prepaid via anchor / ConnectIPS before dispatch
(if drops exceed 3 stops, factor a Tata Ace/pickup last-mile split to avoid 10-tonne detention)
```

**Why a shipper accepts it:** pooling 4–6 wholesalers onto one truck saves each buyer 15–25% against a solo booking. A 10% take is invisible inside that saving, and the shipper sees one invoice instead of four. 

### **10.4 Credit-data pricing** 

1–1.5% of origination, paid by the bank, with an optional monitoring subscription of NPR 2,000–5,000/month per borrower added only after the pilot. The base case uses 1.5% and no subscription. The bank funds the loan; Himagiri never guarantees it and never holds the receivable. 

### **10.5 The later line: analytics** 

District-level stockout and demand data sold to factories, and volume rebates on fast-moving SKUs. This is a Year 3 line. It is listed here so it is not accidentally built in Year 1. 

## **<mark>11. Unit economics</mark>** 

### **11.1 Per trip and per consignment** 

|**Item**|**Value**|**Note**|
|---|---|---|
|Freight billed to shippers|NPR 31,446|Official benchmark, 10-tonne trip|
|Carrier cost|NPR 28,300|Negotiated, ~10% below benchmark|
|Gross take per trip, at benchmark|NPR 3,146|Revenue; carrier cost is pass-through|
|Gross take per trip, Year 1 average|NPR 3,186|Ramps from NPR 2,450 in Q1 to NPR 3,505 in Q4 as<br>pooling tightens|
|Consignments per trip|4–6|LTL pooling|
|Gross take per consignment|NPR 525–790|≈ NPR 680 at 4.6 per truck|
|Ops cost per trip|NPR 300–600|Booking, chasing, settlement; labour, not cash per<br>trip|
|Contribution per trip|NPR 2,500–3,000|Plan uses NPR 2,500–3,500|



### **11.2 Per client** 

|**Client**|**Annual revenue**|**Acquisition cost**<br>**(estimate)**|**Payback**|
|---|---|---|---|
|Anchor supplier|NPR 30,000 SaaS +<br>~NPR 85,000 freight<br>share ≈**NPR 1.15 lakh**|NPR 15,000–25,000|2–3 months|
|Wholesaler|~NPR 11,300 freight<br>share (no fee)|NPR 2,000–4,000|3–5 months|
|Carrier|0 direct; supplies<br>capacity|Relationship time|n/a|
|Bank|NPR 20,000–45,000 per<br>file|Pilot cost, shared|First file|



Acquisition costs are planning estimates, not measured. They assume founder-led selling and field visits inside Kathmandu and Birgunj. Measure them in the first 90 days. 

### **11.3 The corridor contribution** 

|`Freight revenue, Year 1`|`NPR 6.85 lakh   (215 trips, avg NPR 3,186)`|
|---|---|
|`Less ops cost per trip`|`NPR 0.86 lakh   (215 × NPR 400)`|
|`Contribution from freight`|`NPR 5.99 lakh`|
|`SaaS, Year 1`|`NPR 0.90 lakh`|
|`Other, Year 1`|`NPR 0.20 lakh`|
|`Total contribution`|`NPR 7.09 lakh`|
|`Fixed cost`|`NPR 15.14 lakh  (total 16.00 less per-trip ops)`|
|`Year 1 EBITDA`|`NPR (8.05) lakh`|



The corridor is contribution-positive from the first full quarter. The loss is the cost of building the corridor and the team, not a unit-economics problem. 

## **<mark>12. Revenue build, Year 1 to Year 3</mark>** 

### **12.1 Year 1, quarter by quarter** 

|**Line**|**Q1**|**Q2**|**Q3**|**Q4**|**Year**|
|---|---|---|---|---|---|
|Trucks per week (average)|1.5|3|5|7|4.1|
|Trips|20|39|65|91|215|
|Freight revenue, NPR lakh|0.49|1.09|2.08|3.19|6.85|
|SaaS revenue, NPR lakh|0.00|0.00|0.30|0.60|0.90|
|Other, NPR lakh|0.05|0.05|0.05|0.05|0.20|
|**Total revenue**|**0.54**|**1.14**|**2.43**|**3.84**|**7.95**|
|Paying tenants (end of quarter)|0|0|4|8|8|
|Active wholesalers (end of<br>quarter)|8|20|40|60|60|



**The ramp is not a straight line.** Q2 is the monsoon quarter: the Narayanghat–Mugling closure, landslide days and the pre-Dashain stock build all land in it, which is why it adds only one truck a week while orders double. Q3 carries the festival peak and is the easiest quarter to fill. Q4 flattens because the post-festival trough offsets the higher exit run-rate. Treat the quarterly trip counts as the average that survives that shape. 

### **12.2 Three years** 

|**Line**|**Year 1**|**Year 2**|**Year 3**|
|---|---|---|---|
|Trips|215|780|1,560|
|Take per trip, NPR|3,186|3,500|3,800|
|Freight revenue, NPR lakh|6.85|27.30|59.30|
|Paying tenants|3 average (8 at exit)|12|35|
|SaaS revenue, NPR lakh|0.90|3.60|10.50|
|Credit revenue, NPR lakh|—|—|20.00|
|**Total revenue, NPR lakh**|**7.95**|**30.90**|**89.80**|
|EBITDA, NPR lakh|(8.05)|0.9|18.8|
|EBITDA margin|—|3%|21%|



Year 2 credit of NPR 6.0 lakh is upside, not base: with it, Year 2 EBITDA is NPR 6.9 lakh. Year 3 includes NPR 20.0 lakh of credit fees; without them it is NPR 69.8 lakh of revenue and NPR (1.2) lakh of EBITDA. 

### **12.3 What has to be true for Year 1** 

|**Driver**|**Target**|**If missed**|
|---|---|---|
|Average trucks per week|4.1 (exit 8)|Freight revenue falls roughly in proportion|
|Take per trip|NPR 3,186 (Y1<br>average)|Below NPR 2,500 the corridor stops covering ops|
|Paying tenants at exit|8|SaaS becomes a rounding error, not a line|
|Active wholesalers|60|Load factor falls, freight cost per consignment<br>rises|



|**Driver**|**Target**|**If missed**|
|---|---|---|
|Carrier cost|≤ NPR 28,300|Every NPR 1,000 above wipes out a third of the<br>take|
|POD within 2 hours|90%|Settlement slips, carriers leave|
|Bank pilot signed|Month 12–15; LOI<br>Month 15–18|Year 3 credit line is delayed, not lost|



## **<mark>13. Pricing evidence and willingness to pay</mark>** 

### **13.1 What the market already charges** 

|**Product**|**Price**|**What it tells us**|
|---|---|---|
|Daibill (billing, stock, udharo)|NPR 2,300/year|Billing alone is nearly free; do not sell<br>billing|
|Digital Khata|NPR 299/month|Basic ledger is a commodity|
|Aafno Hisab|NPR 500/month|Premium ledger has a ceiling near NPR<br>500|
|Byapar Sayogi Starter (5 reps)|NPR 1,500/month|Field-sales software anchor|
|Byapar Sayogi Growth (15 reps)|NPR 4,000/month|Realistic ceiling for a mid distributor|
|Byapar Sayogi Business|NPR 9,000/month|Multi-branch only|
|TallyPrime Silver|NPR 42,500 one-time|Accounting is a capital purchase, not a<br>subscription|



### **13.2 The conclusion the evidence supports** 

An anchor supplier will pay **NPR 2,000–6,000 per month** for something that visibly recovers money or saves a rep. Above NPR 9,000 he compares it to a junior employee's salary and stops. The plan's NPR 2,500 sits at the low end of the credible band, which is deliberate: the software is the wedge, the freight and credit are the business. 

### **13.3 Why the freight price holds** 

|**Comparison**|**Number**|
|---|---|
|Solo booking by a small shipper|Benchmark rate, often above|
|Pooled rate through Himagiri|15–25% lower per buyer|
|Platform take|10% of freight|
|Buyer's net saving after the take|5–15%|
|Broker commission today|NPR 500–2,000 per load, or 10–25%|



In other words, the platform prices inside the commission the market already pays a broker, and gives the shipper a document trail the broker does not. 

## **<mark>14. Sensitivity and what breaks the model</mark>** 

### **14.1 Downside cases** 

|**Case**|**Year 1 revenue**|**Year 3 revenue**|**Comment**|
|---|---|---|---|
|Base plan|NPR 7.95 lakh|NPR 89.8 lakh|—|
|Trips 30% below plan|NPR 5.9 lakh|NPR 72.0 lakh|Most likely miss in Year 1|
|Take at 8%, not 10%|NPR 6.6 lakh|NPR 77.9 lakh|Competitive pressure or carrier<br>pushback|
|SaaS at NPR 1,500|NPR 7.6 lakh|NPR 85.6 lakh|Little effect; SaaS is not the<br>business|
|Bank pilot slips one year|NPR 7.95 lakh|NPR 69.8 lakh|Year 3 loses the credit line|
|Combined: trips −30%, take −20%,<br>SaaS NPR 1,500, credit nil|NPR 4.6 lakh|NPR 39.5 lakh|Still contribution-positive per trip|



Each row is computed from the same formula, not copied from the row above: Year 1 = freight + SaaS + NPR 0.20 lakh other; Year 3 = freight + SaaS + credit. The take row multiplies freight by 0.8; the trip row by 0.7; SaaS scales linearly from NPR 2,500. 

### **14.2 The four ways this model dies** 

|**Failure**|**How it shows up**|**Early warning**|
|---|---|---|
|**Bypass**|Supplier and buyer trade on WhatsApp<br>after the first pooled load|Repeat consignment rate falls below 25%|
|**Carrier capture**|A large carrier or broker undercuts and<br>refuses to fill pooled loads|Fill rate below 60% for two weeks|
|**Thin freight margin**|Rates compress; take falls below NPR<br>2,500 per trip|Contribution per trip under NPR 2,000|
|**Credit never lands**|Bank wants a guarantee, a licence, or<br>a score|No LOI by Month 18|



**The asymmetry to remember.** SaaS can fail and the business survives. Freight can compress and the business survives at lower margin. Credit can fail and the business is still a logistics platform. But if the corridor loses density, nothing else works — which is why the plan spends its first year on 60 wholesalers, not on 600. 

## **<mark>15. Go-to-market sequence</mark>** 

### **15.1 Order of operations** 

|**Window**|**What happens**|**Target**|
|---|---|---|
|Weeks 1–4|Field discovery in Kalimati, Balkhu, Kalanki,<br>Asan and the Birgunj belt;**25 structured**<br>**interviews**— 10 suppliers, 10 wholesalers, 3<br>carriers/brokers, 2 bank MSME officers|3 anchor suppliers signed with price lists|
|Weeks 5–8|Concierge MVP: orders brokered by hand, 2<br>dhuwani partners, two fixed weekly LTL trucks|10–15 consignments, first freight revenue|
|Weeks 9–12|Software live for anchors; wholesaler<br>onboarding; POD and settlement|30 orders, 30% repeat, positive unit margin|



|**Window**|**What happens**|**Target**|
|---|---|---|
|Months 4–6|60 wholesalers, 3–5 carriers, ~3 trucks/week|Corridor contribution positive|
||average||
|Months 10–12|Exit run-rate 8 trucks/week, 8 paying tenants|NPR 3.8 lakh in Q4|
|Months 12–15|Bank pilot, consent flow, first 20 files|LOI signed Month 15–18|



### **15.2 Who to sign first, and why** 

1. **One anchor supplier with clean data.** Without a catalogue that has unit conversion, nothing downstream works. 

2. **Two carriers, not one.** A single carrier is a single point of failure on the lane. 

3. **Ten wholesalers who already buy from that supplier.** They are pre-qualified demand. 

4. **One bank, late.** The file is worthless before six months of transactions exist. 

### **15.3 The channel that makes it cheap** 

Transport associations and existing brokers are the load fillers, not the enemy. A broker who brings three trucks a week is worth more than a Facebook campaign, and he is paid in fill rate, not in equity. The same logic applies to clearing agents: they already sit with the importer at the point where the consignment is born. 

## **<mark>16. Client validation plan</mark>** 

The model is a set of claims about people. Test the claims before building the software. 

### **16.1 The 25 interviews** 

|**Group**|**Count**|**Where**|
|---|---|---|
|Anchor suppliers|10|Birgunj industrial belt, Kathmandu distributors|
|Wholesalers|10|Kalimati, Balkhu, Kalanki, Asan, Teku|
|Carriers and brokers|3|Birgunj counter, Kathmandu transport yard|
|Bank MSME officers|2|Two commercial banks|



### **16.2 The ten questions that decide the model** 

1. How many active dealers, and how often do they order? 

2. How does an order arrive today, and who re-types it? 

3. What did you lose last quarter to order errors, returns or bad debt? 

4. Who pays freight, how much per trip, and how is the truck booked? 

5. How long does a bilty and a VCTS entry take, and what happens when the portal is down? 

6. Which bank lends to you, at what rate, against what collateral? 

7. What happens when a dealer pays thirty days late? 

8. Which software do you use, who owns it, and would you export from it? 

9. What would make you switch in thirty days? 

10. What would make you say no? 

### **16.3 The evidence gates** 

|**Gate**|**Evidence required**|**If not met**|
|---|---|---|
|Day 30|3 suppliers signed, 10 wholesalers interviewed, 5<br>orders placed|Suppliers refuse transparent pricing: change<br>vertical|
|Day 60|15 orders, ≥20% repeat, positive contribution per<br>consignment|One-time orders only: change incentive or<br>pricing|
|Day 90|30 orders, ≥30% repeat, 2 carriers, 85% on time, 1<br>bank conversation|Carrier failure or no bank interest: change<br>corridor|
|Month 6|~3 trucks/week (Q2 plan), ~NPR 0.4 lakh monthly<br>revenue, contribution positive|Burn above NPR 10 lakh with no repeat: stop|
|Month 12|8 trucks/week, 8 paying tenants, 60 wholesalers,<br>corridor contribution positive|Stay niche and optimise; do not add a corridor|



## **<mark>17. Kill criteria and sources</mark>** 

### **17.1 Kill criteria** 

|**Signal**|**Threshold**|**Action**|
|---|---|---|
|Consignments moved|under 10 by Month 3|Stop building; sell manually and re-test demand|
|Repeat rate|under 20% by Month 5|Bypass is winning; fix the reason to return|
|Take per trip|under NPR 2,000|Freight is not a business at this density|
|Days sales outstanding|above 30 days for eight<br>weeks|Convert to agency; stop carrying the receivable|
|Bank LOI|none by Month 18|Credit moves to Year 3 or out|
|Fixed cost|above NPR 2.1 lakh/month|Freeze hiring; the corridor cannot carry it|



### **17.2 Sources** 

#### **NEPAL MARKET AND TRADE** 

- Department of Customs, FY 2025/26 trade statistics (imports NPR 2,096.38B; Birgunj 46.9% of import value). 

- National Statistics Office, FY 2025/26 national accounts (nominal GDP NPR 6,600.099B; wholesale and retail 14.09%). 

- Department of Transport Management, freight fare benchmarks, October 2026 (NPR 31,446 per 10-tonne Birgunj– Kathmandu trip). 

- Nepal Rastra Bank, FY 2025/26 monetary and financial statistics; VAT-registered taxpayers 378,268. 

- 

#### **CLIENT AND PRICING EVIDENCE** 

- IFC / Nepal Economic Census, MSME base (923,356 establishments; 95.4% micro; ~2.7M jobs). 

- Governance Lab and UNCDF, wholesale/retail share of MSMEs and establishment size. 

- Published 2026 price lists: Daibill, Digital Khata, Aafno Hisab, Byapar Sayogi, TallyPrime. 

- 

- UNESCAP, _Access to Finance of MSMEs in Nepal_ (2020): bank SME minimum ticket ~NPR 2.5 million; priority-sector mandate. 

- NRB, MSME NPL and formal-credit statistics, March 2026. 

#### **FREIGHT AND CREDIT** 

- DRI VCTS manual and enforcement notices (NPR 50,000 first / NPR 100,000 repeat fine); 6,100+ registered firms; Ministry of Finance Nov 2026 proposal to auto-link Customs Information System with VCTS for imports. 

- Electronic Commerce Act, 2081 (2025) — intermediary platform listing, PAN/VAT seller agreements, disclosure, and penalty provisions. 

- Nepal Rastra Bank, Licensing Policy for Institutions that Perform Payment-Related Work 2079 (2023) — PSP/PSO boundaries for escrow and settlement. 

- Kathmandu Post, 25-point economic reform package (1 December 2026), including verified-invoice discounting. 

- World Bank, USD 95 million for the Deposit and Credit Guarantee Fund and Credit Information Bureau (February 2026). 

- ADB and DFID trade-cost and logistics studies; Nepal Rastra Bank monetary policy statements. 

Himagiri · Business Model v1.1 (Nepal Market Patched) · December 2026. Prices, conversion rates and acquisition costs marked as estimates must be measured in the 90-day pilot. This is an internal planning document, not legal, tax or investment advice. 

