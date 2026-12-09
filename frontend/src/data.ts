export type Src = { label: string; url: string };

export const SOURCES = {
  parliamentAug26: { label: "Free Press Journal, 12 Aug 2026", url: "https://www.freepressjournal.in/business/flipkart-amazon-among-top-e-commerce-platforms-with-highest-consumer-complaints-in-2025-govt" },
  businessToday: { label: "Business Today, 13 Aug 2026", url: "https://www.businesstoday.in/latest/trends/story/think-your-online-order-is-safe-flipkart-tops-consumer-complaints-list-amazon-meesho-follow-548918-2026-08-13" },
  inc42: { label: "Inc42", url: "https://inc42.com/buzz/5-1-lakh-complaints-filed-against-ecommerce-platforms-in-2025-govt/" },
  pibFeb26: { label: "PIB, 17 Feb 2026", url: "https://pib.gov.in/PressReleasePage.aspx?PRID=2229099" },
  pibJul25: { label: "PIB, Aug 2025", url: "https://pib.gov.in/PressReleasePage.aspx?PRID=2159698" },
  asianet: { label: "Asianet Newsable, Dec 2025", url: "https://newsable.asianetnews.com/business/national-consumer-helpline-helps-indians-get-back-rs-45-crore-in-refunds-articleshow-d1gp3ou" },
  gsma: { label: "Business Standard, 12 Oct 2026", url: "https://www.business-standard.com/finance/personal-finance/shopping-scams-how-to-spot-and-avoid-falling-prey-this-festive-season-126101200647_1.html" },
  etv: { label: "ETV Bharat, Nov 2026", url: "https://www.etvbharat.com/en/bharat/fake-customer-care-numbers-how-cyber-fraudsters-are-targeting-consumers-searching-for-refunds-on-google-enn26111403277" },
  curly: { label: "Curly Tales", url: "https://curlytales.com/trending/scam-alert-bengaluru-woman-loses-while-seeking-refund-for-damaged-curd-packet/" },
  medDialogues: { label: "Medical Dialogues, 5 Nov 2026", url: "https://medicaldialogues.in/news/health/doctors/bengaluru-doctor-loses-rs-99000-in-fake-customer-care-scam-182757" },
  phishing: { label: "Business Today, 22 Feb 2026", url: "https://www.businesstoday.in/technology/story/phishing-scam-targets-india-ai-impact-summit-attendees-govt-warns-against-fake-refund-messages-517452-2026-02-22" },
  storyboard: { label: "Storyboard18, 9 Feb 2026", url: "https://www.storyboard18.com/digital/refund-delays-become-new-bait-for-cyber-fraud-targeting-online-shoppers-89185.htm" },
  sbi: { label: "SBI advisory via MENAFN", url: "https://menafn.com/1111854721/Dont-Fall-Prey-To-Cyber-Frauds-Searching-For-Bank-Customer-Care-Numbers-Warning-From-SBI-Heres-How-To-Stay-Safe" },
} satisfies Record<string, Src>;

export const STATS = [
  { value: "5.1 lakh+", label: "complaints against e-commerce & quick-commerce platforms on the National Consumer Helpline in 2025", src: SOURCES.inc42 },
  { value: "₹91 crore+", label: "refunds facilitated by NCH between 25 Apr 2025 and 30 Jun 2026 (₹63 crore+ from e-commerce)", src: SOURCES.businessToday },
  { value: "67,265", label: "refund grievances resolved before litigation, 25 Apr – 26 Dec 2025 (₹45 crore recovered)", src: SOURCES.asianet },
  { value: "33%", label: "of scam types reported in India are online shopping scams (GSMA India Consumer Scam Report 2026)", src: SOURCES.gsma },
];

export const PLATFORM_COMPLAINTS = [
  { name: "Myntra", n: 25384 }, { name: "Netmeds", n: 19895 }, { name: "Zepto", n: 5774 },
  { name: "Blinkit", n: 5102 }, { name: "Naaptol", n: 4079 }, { name: "VLE Bazaar", n: 3907 }, { name: "Nykaa", n: 3405 },
];

export const SECTOR_REFUNDS = [
  { sector: "E-Commerce", grievances: 47743, crore: 36.8 },
  { sector: "Travel & Tourism", grievances: 5149, crore: 4.16 },
  { sector: "Agency Services", grievances: 1103, crore: 1.54 },
  { sector: "Electronic Products", grievances: 788, crore: 1.45 },
  { sector: "General Insurance", grievances: 293, crore: 1.18 },
];

export const INCIDENTS = [
  { date: "Oct 2026", tag: "Fake helpline", title: "₹98,000 lost while chasing a refund for a damaged curd packet",
    text: "A Bengaluru woman received a damaged curd packet on a quick-commerce order. She searched online for the company's support number, called one she found and was sent a link on WhatsApp. She lost about ₹98,000.", src: SOURCES.curly },
  { date: "Nov 2026", tag: "Fake helpline", title: "Bengaluru doctor loses ₹99,000",
    text: "Unable to find a support contact inside the app, a doctor searched for the helpline online and ended up losing about ₹99,000 to a fake customer-care scam.", src: SOURCES.medDialogues },
  { date: "Nov 2026", tag: "Official alert", title: "I4C's CyberDost warns refund seekers",
    text: "India's cyber-safety awareness platform warned that people searching Google for refund or missing-item support numbers are being targeted by fraudsters.", src: SOURCES.etv },
  { date: "Feb 2026", tag: "Phishing", title: "Fake refund messages via SMS and WhatsApp",
    text: "The government warned attendees of the India AI Impact Summit 2026 about a phishing campaign using fraudulent refund messages.", src: SOURCES.phishing },
  { date: "2026", tag: "Resolved case", title: "Repeated delivery delays, no refund, then resolved",
    text: "In an example published by the Ministry, a consumer's delivery was rescheduled repeatedly without a refund. After the National Consumer Helpline stepped in, the refund was processed.", src: SOURCES.pibFeb26 },
];

export const NEWS = [
  { date: "12 Aug 2026", title: "Government tells Parliament: Flipkart, Amazon and Meesho among top-10 platforms by 2025 NCH complaints; CCPA has penalised 47 e-commerce platforms about ₹1.12 crore.", src: SOURCES.parliamentAug26 },
  { date: "12 Oct 2026", title: "GSMA India Consumer Scam Report 2026: 12% of Indian respondents were scammed in the previous year.", src: SOURCES.gsma },
  { date: "Nov 2026", title: "Cyber-safety agencies advise fetching customer-care numbers only from official websites or apps.", src: SOURCES.etv },
  { date: "17 Feb 2026", title: "79,521 grievances resolved at the pre-litigation stage; e-commerce accounts for the highest share.", src: SOURCES.pibFeb26 },
  { date: "27 Dec 2025", title: "NCH facilitated ₹45 crore in refunds across 31 sectors; e-commerce led with ₹32 crore.", src: SOURCES.asianet },
];

export const SAFETY_RULES = [
  "Get customer-care numbers only from the company's official website or app, never from a search result or ad.",
  "Never share OTP, CVV, card number, UPI PIN or passwords with anyone who says they are 'support'.",
  "A real refund never needs you to scan a QR code, approve a collect request or install a screen-sharing app.",
  "Do not tap links sent over WhatsApp or SMS by an unknown 'executive', even if they know your order details.",
  "Urgency is a tactic. Stop, hang up, and contact the company through its own app.",
];

export const FEATURES = [
  { title: "Guided case creation", text: "Describe the problem, product, seller, dates and the outcome you want.", live: true },
  { title: "Case dashboard & activity log", text: "Every case is saved with a timestamped history of what happened.", live: true },
  { title: "Document vault", text: "Upload invoices, warranties, chats and photos to private storage.", live: false },
  { title: "Fact extraction with sources", text: "AI pulls dates, amounts and defects and links each fact to its document.", live: false },
  { title: "Policy clause matching", text: "Finds the clauses in your own warranty that apply to the problem.", live: false },
  { title: "Contradiction detection", text: "Flags mismatched dates, amounts and defects across documents.", live: false },
  { title: "Dynamic replanning agent", text: "New evidence re-opens earlier conclusions and the plan is updated.", live: false },
  { title: "Readiness score + PDF package", text: "A transparent preparation score and a verified complaint package.", live: false },
];

export const CASE_TYPES = [
  "Warranty & repair", "Defective product", "Product return", "Delayed refund",
  "Missing / delayed delivery", "Repeated repair failures", "Subscription & service",
];
