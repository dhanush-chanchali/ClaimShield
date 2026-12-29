import type { LanguageCode } from "../types";

/**
 * The gateway returns its reasons, alerts, document names and errors in English only.
 * This file translates the ones it is known to send, plus the wording of the bundled sample
 * PDFs, and tidies a few of its log-style messages in English. Anything else, such as a line from your own bill, is shown exactly as received.
 */
type Translated = Record<Exclude<LanguageCode, "en">, string>;

const PHRASES: Record<string, Translated> = {
  // Line-item reasons (services/gateway/app.py)
  "Admissible internal surgical implant with barcode/invoice verified.": {
    te: "శరీరంలో అమర్చిన ఇంప్లాంట్‌కు బీమా వర్తిస్తుంది. బార్‌కోడ్, ఇన్వాయిస్ సరిచూశాం.",
    hi: "शरीर में लगाया गया इम्प्लांट कवर है। बारकोड और इनवॉइस जाँच लिए गए हैं।",
  },
  "Admissible medical expense (exempt from room-rent proportionate deduction).": {
    te: "బీమా వర్తించే వైద్య ఖర్చు. గది అద్దె వల్ల వచ్చే కోత దీనికి వర్తించదు.",
    hi: "यह चिकित्सा खर्च कवर है। कमरे के किराए वाली कटौती इस पर लागू नहीं होती।",
  },
  "Within eligible policy limits and admissible.": {
    te: "పాలసీ పరిమితిలోనే ఉంది, బీమా వర్తిస్తుంది.",
    hi: "पॉलिसी की सीमा के अंदर है और कवर है।",
  },
  "Consumables Shield Rider ACTIVE covers medically utilized List-I items.": {
    te: "కన్జ్యూమబుల్స్ రైడర్ అమల్లో ఉంది కాబట్టి చికిత్సలో వాడిన List-I వస్తువులకు బీమా వర్తిస్తుంది.",
    hi: "कंज़्यूमेबल्स राइडर चालू है, इसलिए इलाज में इस्तेमाल हुआ List-I का सामान कवर है।",
  },
  "Implant is covered under CL-5.3, but manufacturer barcode sticker is missing.": {
    te: "CL-5.3 ప్రకారం ఇంప్లాంట్‌కు బీమా వర్తిస్తుంది, కానీ తయారీదారు బార్‌కోడ్ స్టిక్కర్ లేదు.",
    hi: "CL-5.3 के तहत इम्प्लांट कवर है, लेकिन निर्माता का बारकोड स्टिकर नहीं है।",
  },
  "Pharmacy slips are unstamped / missing batch numbers & GSTIN.": {
    te: "మందుల బిల్లులపై ముద్ర, బ్యాచ్ నంబర్లు, GSTIN లేవు.",
    hi: "दवा की पर्चियों पर मुहर, बैच नंबर और GSTIN नहीं हैं।",
  },

  // Claim documents
  "Signed & Stamped Final Hospital Bill + Payment Receipt": {
    te: "సంతకం, ముద్ర ఉన్న తుది ఆసుపత్రి బిల్లు + చెల్లింపు రసీదు",
    hi: "हस्ताक्षर और मुहर वाला अंतिम अस्पताल बिल + भुगतान रसीद",
  },
  "Signed Discharge Summary": {
    te: "సంతకం చేసిన డిశ్చార్జ్ సమ్మరీ",
    hi: "हस्ताक्षर वाली डिस्चार्ज समरी",
  },
  "Original GST Pharmacy Invoices with Batch Numbers": {
    te: "బ్యాచ్ నంబర్లు ఉన్న అసలు GST మందుల బిల్లులు",
    hi: "बैच नंबर वाले दवाइयों के असली GST बिल",
  },
  "Implant Manufacturer Barcode Sticker & Vendor Invoice": {
    te: "ఇంప్లాంట్ తయారీదారు బార్‌కోడ్ స్టిక్కర్, విక్రేత ఇన్వాయిస్",
    hi: "इम्प्लांट निर्माता का बारकोड स्टिकर और विक्रेता का इनवॉइस",
  },
  "Hospital MLC / Police FIR Copy (Road Traffic Accident)": {
    te: "ఆసుపత్రి MLC / పోలీస్ FIR కాపీ (రోడ్డు ప్రమాదం)",
    hi: "अस्पताल की MLC / पुलिस FIR की कॉपी (सड़क दुर्घटना)",
  },

  // Notes and reasons this UI submits by default. They are sent and stored in English.
  "Citations and deductions checked by reviewer.": {
    te: "ఆధారాలు, కోతలను సమీక్షకులు పరిశీలించారు.",
    hi: "समीक्षक ने सबूत और कटौतियाँ जाँच ली हैं।",
  },
  "Manual override applied by reviewer.": {
    te: "సమీక్షకులు నిర్ణయాన్ని మార్చారు.",
    hi: "समीक्षक ने फ़ैसला बदल दिया है।",
  },
  "Emergency halt by operator.": {
    te: "ఆపరేటర్ అత్యవసరంగా ఆపారు.",
    hi: "ऑपरेटर ने आपातकाल में रोका।",
  },
  "Emergency maintenance halt.": {
    te: "అత్యవసర నిర్వహణ కోసం ఆపారు.",
    hi: "ज़रूरी मरम्मत के लिए रोका गया।",
  },

  // Errors
  "Failed to prepare a demo bill": {
    te: "డెమో బిల్లును సిద్ధం చేయలేకపోయాం. మళ్లీ ప్రయత్నించండి.",
    hi: "डेमो बिल तैयार नहीं हो सका। फिर कोशिश करें।",
  },
  "This PDF appears scanned/image-based. Enable OCR or upload a text-searchable PDF.": {
    te: "ఈ PDF స్కాన్ చేసిన చిత్రంలా ఉంది. OCR వాడండి లేదా అక్షరాలు వెతకగలిగే PDF అప్‌లోడ్ చేయండి.",
    hi: "यह PDF स्कैन की हुई तस्वीर लगती है। OCR चालू करें या ऐसा PDF अपलोड करें जिसमें टेक्स्ट खोजा जा सके।",
  },
  "Policy not found. Upload the PDF again.": {
    te: "పాలసీ దొరకలేదు. PDFను మళ్లీ అప్‌లోడ్ చేయండి.",
    hi: "पॉलिसी नहीं मिली। PDF दोबारा अपलोड करें।",
  },
  "The question could not be answered.": {
    te: "ప్రశ్నకు జవాబు ఇవ్వలేకపోయాం. మళ్లీ ప్రయత్నించండి.",
    hi: "सवाल का जवाब नहीं दिया जा सका। फिर कोशिश करें।",
  },
  "Could not read this policy PDF.": {
    te: "ఈ పాలసీ PDFను చదవలేకపోయాం.",
    hi: "यह पॉलिसी PDF पढ़ी नहीं जा सकी।",
  },
  "The plan could not be prepared.": {
    te: "ప్లాన్ సిద్ధం చేయలేకపోయాం. మళ్లీ ప్రయత్నించండి.",
    hi: "प्लान तैयार नहीं हो सका। फिर कोशिश करें।",
  },
  "Could not read this bill PDF.": {
    te: "ఈ బిల్లు PDFను చదవలేకపోయాం.",
    hi: "यह बिल PDF पढ़ा नहीं जा सका।",
  },
  "This bill appears scanned/image-based. Upload a text-searchable PDF.": {
    te: "ఈ బిల్లు స్కాన్ చేసిన చిత్రంలా ఉంది. అక్షరాలు వెతకగలిగే PDF అప్‌లోడ్ చేయండి.",
    hi: "यह बिल स्कैन की हुई तस्वीर लगता है। टेक्स्ट वाला PDF अपलोड करें।",
  },
  "No itemised charges found. Upload a bill with a list of items and amounts.": {
    te: "బిల్లులో ఛార్జీల వివరాలు దొరకలేదు. అంశాలు, మొత్తాల జాబితా ఉన్న బిల్లు అప్‌లోడ్ చేయండి.",
    hi: "बिल में चार्ज का ब्योरा नहीं मिला। आइटम और रकम की सूची वाला बिल अपलोड करें।",
  },
  "This looks like a policy document, not a hospital bill.": {
    te: "ఇది ఆసుపత్రి బిల్లు కాదు, పాలసీ పత్రంలా ఉంది.",
    hi: "यह अस्पताल का बिल नहीं, पॉलिसी का दस्तावेज़ लगता है।",
  },
  "This looks like a hospital bill, not a policy. Upload your policy wording.": {
    te: "ఇది పాలసీ కాదు, ఆసుపత్రి బిల్లులా ఉంది. మీ పాలసీ పత్రం అప్‌లోడ్ చేయండి.",
    hi: "यह पॉलिसी नहीं, अस्पताल का बिल लगता है। अपनी पॉलिसी का दस्तावेज़ अपलोड करें।",
  },
  "Not stated in this policy": {
    te: "ఈ పాలసీలో లేదు",
    hi: "इस पॉलिसी में नहीं",
  },
  "Implant: the manufacturer barcode sticker is missing.": {
    te: "ఇంప్లాంట్: తయారీదారు బార్‌కోడ్ స్టిక్కర్ లేదు.",
    hi: "इम्प्लांट: निर्माता का बारकोड स्टिकर नहीं है।",
  },
  "Listed twice with no date or reference. Check that both charges are real.": {
    te: "తేదీ, రిఫరెన్స్ లేకుండా రెండుసార్లు ఉంది. రెండు ఛార్జీలూ నిజమో చూడండి.",
    hi: "बिना तारीख़ या संदर्भ के दो बार लिखा है। देख लें कि दोनों चार्ज सही हैं।",
  },
  "Room rent was not checked: the policy's limit depends on a sum insured this bill does not state.": {
    te: "గది అద్దెను సరిచూడలేదు: పాలసీ పరిమితి బీమా మొత్తంపై ఆధారపడుతుంది, అది బిల్లులో లేదు.",
    hi: "कमरे का किराया नहीं जाँचा गया: पॉलिसी की सीमा बीमा राशि पर निर्भर है, जो बिल में नहीं लिखी।",
  },
  "Room rent was not checked: no daily limit was found in the policy or on the bill.": {
    te: "గది అద్దెను సరిచూడలేదు: పాలసీలో గానీ బిల్లులో గానీ రోజువారీ పరిమితి కనిపించలేదు.",
    hi: "कमरे का किराया नहीं जाँचा गया: पॉलिसी या बिल में रोज़ की सीमा नहीं मिली।",
  },
  "Failed to load governance dashboard": {
    te: "నియంత్రణ వివరాలు లోడ్ కాలేదు. గేట్‌వే నడుస్తోందో లేదో చూడండి.",
    hi: "नियंत्रण की जानकारी लोड नहीं हुई। देखें कि गेटवे चल रहा है या नहीं।",
  },
  "Failed to resolve HITL queue item": {
    te: "మీ నిర్ణయం నమోదు కాలేదు. మళ్లీ ప్రయత్నించండి.",
    hi: "आपका फ़ैसला दर्ज नहीं हुआ। फिर कोशिश करें।",
  },
  "Failed to update kill switch": {
    te: "కిల్ స్విచ్ మారలేదు. మళ్లీ ప్రయత్నించండి.",
    hi: "किल स्विच नहीं बदला। फिर कोशिश करें।",
  },
  "Stream ended before complete audit report was received.": {
    te: "పూర్తి నివేదిక అందకముందే కనెక్షన్ తెగిపోయింది. మళ్లీ ప్రయత్నించండి.",
    hi: "पूरी रिपोर्ट मिलने से पहले कनेक्शन टूट गया। फिर कोशिश करें।",
  },
  "Invalid or missing X-API-Key.": {
    te: "X-API-Key తప్పుగా ఉంది లేదా లేదు.",
    hi: "X-API-Key ग़लत है या नहीं दी गई।",
  },

  // Line items in the bundled sample bills. The gateway cuts long ones off, so the keys end mid-word.
  "Admission Kit, Digital Thermometer & Adult Diapers (Li": {
    te: "అడ్మిషన్ కిట్, డిజిటల్ థర్మామీటర్, పెద్దల డైపర్లు",
    hi: "एडमिशन किट, डिजिटल थर्मामीटर और बड़ों के डायपर",
  },
  "Anaesthetist & OT Charges": {
    te: "మత్తు డాక్టర్, ఆపరేషన్ థియేటర్ ఛార్జీలు",
    hi: "एनेस्थीसिया डॉक्टर और ऑपरेशन थिएटर चार्ज",
  },
  "Anaesthetist Charges": {
    te: "మత్తు డాక్టర్ ఛార్జీలు",
    hi: "एनेस्थीसिया डॉक्टर का चार्ज",
  },
  "Anaesthetist Consultation & OT Charge": {
    te: "మత్తు డాక్టర్ సంప్రదింపు, ఆపరేషన్ థియేటర్ ఛార్జీ",
    hi: "एनेस्थीसिया डॉक्टर की सलाह और ऑपरेशन थिएटर चार्ज",
  },
  "Attendant Food Coupons, Tissue Rolls & Housekeepin": {
    te: "సహాయకుల భోజన కూపన్లు, టిష్యూ రోల్స్, శుభ్రత సామగ్రి",
    hi: "साथ रहने वाले के खाने के कूपन, टिशू रोल और साफ़-सफ़ाई",
  },
  "CT Abdomen & CBC Lab Panel (Exempt from prop. de": {
    te: "పొట్ట CT స్కాన్, CBC రక్త పరీక్ష (అద్దె కోత వర్తించదు)",
    hi: "पेट का CT स्कैन और CBC ख़ून की जाँच (किराए वाली कटौती से बाहर)",
  },
  "Handwritten unstamped pharmacy slips (without batch": {
    te: "ముద్ర, బ్యాచ్ నంబర్ లేని చేతిరాత మందుల చీటీలు",
    hi: "बिना मुहर और बैच नंबर की हाथ से लिखी दवा पर्चियाँ",
  },
  "IV Antibiotics & Analgesics (GST Batch Verified)": {
    te: "IV యాంటీబయాటిక్స్, నొప్పి మందులు (GST బ్యాచ్ సరిచూశారు)",
    hi: "IV एंटीबायोटिक और दर्द की दवाएँ (GST बैच जाँचा गया)",
  },
  "IV Antibiotics & Discharge Medicines (Exempt from pro": {
    te: "IV యాంటీబయాటిక్స్, డిశ్చార్జ్ మందులు (అద్దె కోత వర్తించదు)",
    hi: "IV एंटीबायोटिक और डिस्चार्ज की दवाएँ (किराए वाली कटौती से बाहर)",
  },
  "IV Antibiotics & Discharge Medicines (GST Batch Verifie": {
    te: "IV యాంటీబయాటిక్స్, డిశ్చార్జ్ మందులు (GST బ్యాచ్ సరిచూశారు)",
    hi: "IV एंटीबायोटिक और डिस्चार्ज की दवाएँ (GST बैच जाँचा गया)",
  },
  "Intramedullary Tibial Nail Implant (barcode sticker missi": {
    te: "కాలి ఎముకలో అమర్చే నెయిల్ ఇంప్లాంట్ (బార్‌కోడ్ స్టిక్కర్ లేదు)",
    hi: "पैर की हड्डी में लगने वाला नेल इम्प्लांट (बारकोड स्टिकर नहीं है)",
  },
  "Laparoscopic Surgeon & OT Charges": {
    te: "ల్యాపరోస్కోపిక్ సర్జన్, ఆపరేషన్ థియేటర్ ఛార్జీలు",
    hi: "लैप्रोस्कोपिक सर्जन और ऑपरेशन थिएटर चार्ज",
  },
  "Laparoscopic Surgeon Fee": {
    te: "ల్యాపరోస్కోపిక్ సర్జన్ ఫీజు",
    hi: "लैप्रोस्कोपिक सर्जन की फ़ीस",
  },
  "Laparoscopic Surgeon Fee (associated medical charge": {
    te: "ల్యాపరోస్కోపిక్ సర్జన్ ఫీజు (అనుబంధ వైద్య ఛార్జీ)",
    hi: "लैप्रोस्कोपिक सर्जन की फ़ीस (संबंधित चिकित्सा चार्ज)",
  },
  "Nitrile Examination Gloves, Face Masks & Hand Sanitiz": {
    te: "నైట్రైల్ గ్లోవ్స్, ఫేస్ మాస్కులు, హ్యాండ్ శానిటైజర్",
    hi: "नाइट्राइल दस्ताने, फ़ेस मास्क और हैंड सैनिटाइज़र",
  },
  "Nitrile Examination Gloves, Face Masks, Hand Sanitizer": {
    te: "నైట్రైల్ గ్లోవ్స్, ఫేస్ మాస్కులు, హ్యాండ్ శానిటైజర్",
    hi: "नाइट्राइल दस्ताने, फ़ेस मास्क, हैंड सैनिटाइज़र",
  },
  "Orthopaedic Surgeon & OT Charges": {
    te: "ఎముకల సర్జన్, ఆపరేషన్ థియేటర్ ఛార్జీలు",
    hi: "हड्डी के सर्जन और ऑपरेशन थिएटर चार्ज",
  },
  "Pre-Op LFT, CBC & Ultrasound Abdomen": {
    te: "ఆపరేషన్‌కు ముందు LFT, CBC, పొట్ట అల్ట్రాసౌండ్",
    hi: "ऑपरेशन से पहले LFT, CBC और पेट का अल्ट्रासाउंड",
  },
  "Single Ward Room Rent (simultaneously billed during I": {
    te: "సింగిల్ వార్డు గది అద్దె (ICUలో ఉన్న సమయంలోనే వేశారు)",
    hi: "सिंगल वार्ड कमरे का किराया (ICU के दौरान ही लगाया गया)",
  },
  "Titanium Locking Plate & Screws (invoice + sticker atta": {
    te: "టైటానియం ప్లేట్, స్క్రూలు (ఇన్వాయిస్, స్టిక్కర్ జోడించారు)",
    hi: "टाइटेनियम प्लेट और स्क्रू (इनवॉइस और स्टिकर साथ हैं)",
  },
  "Trauma Orthopaedic Surgeon & OT Fee": {
    te: "ప్రమాద చికిత్స ఎముకల సర్జన్, ఆపరేషన్ థియేటర్ ఫీజు",
    hi: "दुर्घटना के इलाज के हड्डी सर्जन और ऑपरेशन थिएटर की फ़ीस",
  },
};

/** Item names used by the generated demo bills (services/gateway/demo_bills.py) */
const DEMO_ITEMS: Record<string, Translated> = {
  "Orthopaedic Surgeon Fee": { te: "ఎముకల సర్జన్ ఫీజు", hi: "हड्डी के सर्जन की फ़ीस" },
  "Cardiologist & Cath Lab Charges": {
    te: "గుండె డాక్టర్, క్యాథ్ ల్యాబ్ ఛార్జీలు",
    hi: "दिल के डॉक्टर और कैथ लैब के चार्ज",
  },
  "Specialist Physician Visits": { te: "స్పెషలిస్ట్ డాక్టర్ విజిట్లు", hi: "विशेषज्ञ डॉक्टर की विज़िट" },
  "Urology Surgeon Fee": { te: "యూరాలజీ సర్జన్ ఫీజు", hi: "यूरोलॉजी सर्जन की फ़ीस" },
  "Examination Gloves & Face Masks": { te: "గ్లోవ్స్, ఫేస్ మాస్కులు", hi: "दस्ताने और फ़ेस मास्क" },
  "Admission Kit & Digital Thermometer": {
    te: "అడ్మిషన్ కిట్, డిజిటల్ థర్మామీటర్",
    hi: "एडमिशन किट और डिजिटल थर्मामीटर",
  },
  "Tissue Rolls & Adult Diapers": {
    te: "టిష్యూ రోల్స్, పెద్దల డైపర్లు",
    hi: "टिशू रोल और बड़ों के डायपर",
  },
  "Hand Sanitizer & Shoe Covers": {
    te: "హ్యాండ్ శానిటైజర్, షూ కవర్లు",
    hi: "हैंड सैनिटाइज़र और जूते के कवर",
  },
  "Attendant Food & Mineral Water": {
    te: "సహాయకుల భోజనం, మినరల్ వాటర్",
    hi: "साथ रहने वाले का खाना और मिनरल वाटर",
  },
  "Unstamped Pharmacy Slips (no batch numbers)": {
    te: "ముద్ర లేని మందుల చీటీలు (బ్యాచ్ నంబర్లు లేవు)",
    hi: "बिना मुहर की दवा पर्चियाँ (बैच नंबर नहीं हैं)",
  },
  "Complete Blood Count (CBC)": { te: "CBC రక్త పరీక్ష", hi: "CBC ख़ून की जाँच" },
  "Liver Function Test (LFT)": { te: "LFT కాలేయ పరీక్ష", hi: "LFT लिवर की जाँच" },
  "Ultrasound Abdomen": { te: "పొట్ట అల్ట్రాసౌండ్", hi: "पेट का अल्ट्रासाउंड" },
  "X-Ray Leg": { te: "కాలి ఎక్స్-రే", hi: "पैर का एक्स-रे" },
  "ECG & 2D Echo": { te: "ECG, 2D ఎకో", hi: "ECG और 2D इको" },
  "Troponin Blood Test": { te: "ట్రోపోనిన్ రక్త పరీక్ష", hi: "ट्रोपोनिन ख़ून की जाँच" },
  "Dengue NS1 & Platelet Count": {
    te: "డెంగ్యూ NS1, ప్లేట్‌లెట్ పరీక్ష",
    hi: "डेंगू NS1 और प्लेटलेट जाँच",
  },
  "Urine Culture": { te: "యూరిన్ కల్చర్ పరీక్ష", hi: "यूरिन कल्चर जाँच" },
  "IV Antibiotics & Pain Medicines": {
    te: "IV యాంటీబయాటిక్స్, నొప్పి మందులు",
    hi: "IV एंटीबायोटिक और दर्द की दवाइयाँ",
  },
  "Blood Thinners & Heart Medicines": {
    te: "రక్తం పలుచబరిచే మందులు, గుండె మందులు",
    hi: "ख़ून पतला करने और दिल की दवाइयाँ",
  },
  "IV Fluids & Fever Medicines": {
    te: "IV ఫ్లూయిడ్స్, జ్వరం మందులు",
    hi: "IV फ़्लूइड और बुख़ार की दवाइयाँ",
  },
  "Titanium Locking Plate & Screws": {
    te: "టైటానియం ప్లేట్, స్క్రూలు",
    hi: "टाइटेनियम प्लेट और स्क्रू",
  },
  "Drug-Eluting Cardiac Stent": { te: "గుండె స్టెంట్ (మందు పూతతో)", hi: "दिल का स्टेंट (दवा वाला)" },
};

const ROOMS: Record<string, Translated> = {
  "Suite Room": { te: "సూట్ గది", hi: "सुइट कमरा" },
  "Single Deluxe AC Room": { te: "సింగిల్ డీలక్స్ AC గది", hi: "सिंगल डीलक्स AC कमरा" },
  "Standard AC Room": { te: "స్టాండర్డ్ AC గది", hi: "स्टैंडर्ड AC कमरा" },
  "Twin-Sharing AC Room": { te: "ఇద్దరు ఉండే AC గది", hi: "दो लोगों वाला AC कमरा" },
};

/** IRDAI_LIST_1_NON_PAYABLE_KEYWORDS in services/model_service/tools.py */
const CONSUMABLES: Record<string, Translated> = {
  "examination gloves": { te: "గ్లోవ్స్", hi: "दस्ताने" },
  "nitrile gloves": { te: "నైట్రైల్ గ్లోవ్స్", hi: "नाइट्राइल दस्ताने" },
  "non-sterile gloves": { te: "స్టెరైల్ కాని గ్లోవ్స్", hi: "नॉन-स्टेराइल दस्ताने" },
  gloves: { te: "గ్లోవ్స్", hi: "दस्ताने" },
  "face mask": { te: "ఫేస్ మాస్క్", hi: "फ़ेस मास्क" },
  "surgical mask": { te: "సర్జికల్ మాస్క్", hi: "सर्जिकल मास्क" },
  "hand sanitizer": { te: "హ్యాండ్ శానిటైజర్", hi: "हैंड सैनिटाइज़र" },
  sanitizer: { te: "శానిటైజర్", hi: "सैनिटाइज़र" },
  "admission kit": { te: "అడ్మిషన్ కిట్", hi: "एडमिशन किट" },
  "registration kit": { te: "రిజిస్ట్రేషన్ కిట్", hi: "रजिस्ट्रेशन किट" },
  "digital thermometer": { te: "డిజిటల్ థర్మామీటర్", hi: "डिजिटल थर्मामीटर" },
  thermometer: { te: "థర్మామీటర్", hi: "थर्मामीटर" },
  "tissue roll": { te: "టిష్యూ రోల్", hi: "टिशू रोल" },
  "tissue paper": { te: "టిష్యూ పేపర్", hi: "टिशू पेपर" },
  "adult diaper": { te: "పెద్దల డైపర్", hi: "बड़ों का डायपर" },
  "baby diaper": { te: "పిల్లల డైపర్", hi: "बच्चों का डायपर" },
  diaper: { te: "డైపర్", hi: "डायपर" },
  toiletries: { te: "టాయిలెట్ సామగ్రి", hi: "नहाने-धोने का सामान" },
  "attendant food": { te: "సహాయకుల భోజనం", hi: "साथ रहने वाले का खाना" },
  "attendant meal": { te: "సహాయకుల భోజనం", hi: "साथ रहने वाले का खाना" },
  "mineral water": { te: "మినరల్ వాటర్", hi: "मिनरल वाटर" },
  "housekeeping kit": { te: "శుభ్రత కిట్", hi: "साफ़-सफ़ाई किट" },
  "shoe cover": { te: "షూ కవర్", hi: "जूते का कवर" },
  "bed underpad": { te: "బెడ్ అండర్‌ప్యాడ్", hi: "बेड अंडरपैड" },
  underpad: { te: "అండర్‌ప్యాడ్", hi: "अंडरपैड" },
  "shaving kit": { te: "షేవింగ్ కిట్", hi: "शेविंग किट" },
  "razor kit": { te: "రేజర్ కిట్", hi: "रेज़र किट" },
  "plastic apron": { te: "ప్లాస్టిక్ ఏప్రాన్", hi: "प्लास्टिक एप्रन" },
};

type Rule = [
  pattern: RegExp,
  te: (...parts: string[]) => string,
  hi: (...parts: string[]) => string,
  /** Only where the gateway's own English reads like a log line. */
  en?: (...parts: string[]) => string
];

/** Messages with values in them. Each capture group is passed on in order. */
const RULES: Rule[] = [
  // Line-item reasons
  [
    /^Daily rent INR ([\d,]+) exceeds policy cap INR ([\d,]+)\/day \((\d+)d\)\.$/,
    (rent, cap, days) =>
      `గది అద్దె రోజుకు ₹${rent}; పాలసీ పరిమితి రోజుకు ₹${cap} మాత్రమే (${days} రోజులు).`,
    (rent, cap, days) =>
      `कमरे का किराया ₹${rent}/दिन है, जबकि पॉलिसी की सीमा ₹${cap}/दिन है (${days} दिन)।`,
    (rent, cap, days) =>
      `Daily rent of ₹${rent} is over the policy cap of ₹${cap} per day (${days} days).`,
  ],
  [
    /^Proportionate deduction \(([\d.]+)%\) triggered by room-rent cap breach\.$/,
    (pct) => `గది అద్దె పరిమితి దాటినందున ఈ ఛార్జీలో కూడా అదే నిష్పత్తిలో ${pct}% కోత పడింది.`,
    (pct) => `कमरे के किराए की सीमा पार होने से इस चार्ज में भी उसी अनुपात में ${pct}% कटौती हुई।`,
    (pct) => `Cut by ${pct}%, in proportion to the room rent over the cap.`,
  ],
  [
    /^IRDAI Annexure-I List-I non-payable item \((.+)\); Rider INACTIVE\.$/,
    (item) =>
      `IRDAI Annexure-I List-I ప్రకారం బీమా చెల్లించని వస్తువు (${named(
        CONSUMABLES,
        item,
        "te"
      )}); రైడర్ అమల్లో లేదు.`,
    (item) =>
      `IRDAI Annexure-I List-I के अनुसार इस सामान का पैसा बीमा नहीं देता (${named(
        CONSUMABLES,
        item,
        "hi"
      )}); राइडर चालू नहीं है।`,
  ],
  [
    /^Duplicate billing reference ID '(.+)' on identical charge$/,
    (id) => `ఒకే ఛార్జీని '${id}' నంబర్‌తో రెండుసార్లు వేశారు.`,
    (id) => `एक ही चार्ज '${id}' नंबर से दो बार लगाया गया है।`,
    (id) => `The same charge was billed twice under reference ${id}.`,
  ],
  [
    /^Duplicate charge for '(.+)' at timestamp '(.+)'$/,
    (item, when) =>
      `'${serverText(item, "te")}' ఛార్జీని ఒకే సమయానికి (${sameWindow(
        when,
        "te"
      )}) రెండుసార్లు వేశారు.`,
    (item, when) =>
      `'${serverText(item, "hi")}' का चार्ज एक ही समय (${sameWindow(
        when,
        "hi"
      )}) पर दो बार लगाया गया है।`,
  ],
  [
    /^Overlapping Ward room rent billed simultaneously during ICU occupancy \((.+)\)$/,
    (date) => `ICUలో ఉన్న రోజే (${date}) వార్డు గది అద్దె కూడా వేశారు.`,
    (date) => `ICU में रहने के दिन (${date}) ही वार्ड के कमरे का किराया भी लगाया गया है।`,
  ],
  [
    /^Unbundled fee already included in package line #(\d+)$/,
    (line) => `ఈ ఫీజు ప్యాకేజీలో (వరుస #${line}) ఇప్పటికే కలిసి ఉంది.`,
    (line) => `यह फ़ीस पैकेज (पंक्ति #${line}) में पहले से शामिल है।`,
  ],

  // Security alerts
  [
    /^Blocked (\d+) hidden prompt-injection directive\(s\) inside bill PDF \(.*\)\.$/,
    (n) => `బిల్లు PDFలో దాచిన ${n} మోసపూరిత సూచనలను అడ్డుకున్నాం. వాటి ప్రభావం తనిఖీపై పడలేదు.`,
    (n) => `बिल के PDF में छिपे ${n} धोखे वाले निर्देश रोक दिए गए। जाँच पर उनका कोई असर नहीं पड़ा।`,
    (n) =>
      `${n} hidden instruction${
        n === "1" ? "" : "s"
      } in the bill PDF removed. The audit was not affected.`,
  ],
  [
    /^Daily cost cap \((\$[\d.]+)\) reached — gracefully degraded to local zero-cost mode\.$/,
    (cap) => `రోజువారీ ఖర్చు పరిమితి (${cap}) చేరింది. అందుకే ఖర్చు లేని లోకల్ మోడ్‌కు మారాం.`,
    (cap) =>
      `रोज़ के खर्च की सीमा (${cap}) पूरी हो गई, इसलिए बिना खर्च वाला लोकल मोड इस्तेमाल हुआ।`,
  ],

  // Audit notices
  [
    /^Ignored (\d+) hidden instruction line\(s\) inside the policy PDF\.$/,
    (n) => `పాలసీ PDFలో దాచిన ${n} సూచన వరుసలను పట్టించుకోలేదు.`,
    (n) => `पॉलिसी PDF में छिपी ${n} निर्देश पंक्तियाँ अनदेखी की गईं।`,
  ],
  [
    /^Line items add up to INR ([\d,]+) but the bill states INR ([\d,]+)\.$/,
    (sum, total) => `ఛార్జీల మొత్తం ₹${sum}, కానీ బిల్లులో ₹${total} అని ఉంది.`,
    (sum, total) => `चार्ज का जोड़ ₹${sum} है, पर बिल में ₹${total} लिखा है।`,
  ],

  // Progress messages
  [
    /^Masked (\d+) local PII entities\.$/,
    (n) => `${n} వ్యక్తిగత వివరాలను మీ కంప్యూటర్‌లోనే దాచాం.`,
    (n) => `${n} निजी जानकारियाँ आपके कंप्यूटर पर ही छिपाई गईं।`,
    (n) => `${n} personal details masked on this machine.`,
  ],
  [
    /^Retrieved (\d+) verified policy citations from Chroma HNSW\.$/,
    (n) => `పాలసీలో ${n} సంబంధిత నిబంధనలు దొరికాయి.`,
    (n) => `पॉलिसी में ${n} संबंधित शर्तें मिलीं।`,
    (n) => `${n} matching policy clauses found.`,
  ],
  [
    /^Routed to \S+; verified (\d+) line items via Python math tools\.$/,
    (n) => `Python టూల్స్‌తో ${n} ఛార్జీలను సరిచూశాం.`,
    (n) => `Python टूल से ${n} चार्ज जाँचे गए।`,
    (n) => `${n} charges checked with Python tools.`,
  ],

  // Human review queue
  [
    /^High-value claim \(INR ([\d,]+)\) with INR ([\d,]+) disallowed & (\d+) missing doc\(s\)\.$/,
    (total, cut, docs) => `పెద్ద మొత్తం క్లెయిమ్ (₹${total}): కోత ₹${cut}, లేని పత్రాలు: ${docs}.`,
    (total, cut, docs) => `बड़ी रकम का क्लेम (₹${total}): कटौती ₹${cut}, बाकी दस्तावेज़: ${docs}।`,
    (total, cut, docs) =>
      `High-value claim of ₹${total}: ₹${cut} disallowed, ${docs} missing documents.`,
  ],

  // Errors
  [
    /^ClaimShield Global Kill Switch is ACTIVE: (.*)$/,
    (reason) => `కిల్ స్విచ్ ఆన్‌లో ఉంది, అందుకే తనిఖీ జరగలేదు. కారణం: ${serverText(reason, "te")}`,
    (reason) => `किल स्विच ऑन है, इसलिए जाँच नहीं हुई। वजह: ${serverText(reason, "hi")}`,
  ],
  [
    /^Rate limit exceeded \((\d+) req\/min\)\. Retry shortly\.$/,
    (n) => `నిమిషానికి ${n} అభ్యర్థనల పరిమితి దాటింది. కాసేపటి తర్వాత ప్రయత్నించండి.`,
    (n) => `एक मिनट में ${n} अनुरोधों की सीमा पार हो गई। थोड़ी देर बाद कोशिश करें।`,
  ],
  [
    /^Sample PDF not found: (.+)$/,
    (name) => `నమూనా PDF దొరకలేదు: ${name}`,
    (name) => `नमूना PDF नहीं मिला: ${name}`,
  ],
  [
    /^(?:Failed to fetch|Load failed|NetworkError when attempting to fetch resource\.|Bad Gateway|Service Unavailable|Gateway Timeout)$/,
    () => "గేట్‌వేను చేరుకోలేకపోయాం. అది నడుస్తోందో లేదో చూసి మళ్లీ ప్రయత్నించండి.",
    () => "गेटवे से संपर्क नहीं हो सका। देखें कि वह चल रहा है या नहीं, फिर कोशिश करें।",
  ],
  [
    /^(?:Internal Server Error|(?:Audit request|Streaming audit) failed \(\d+\))$/,
    () => "సర్వర్‌లో సమస్య వచ్చింది. మళ్లీ ప్రయత్నించండి.",
    () => "सर्वर में समस्या आई। फिर कोशिश करें।",
  ],

  // Line items in the bundled sample bills
  [
    /^(Suite Room|Single Deluxe AC Room|Standard AC Room|Twin-Sharing AC Room) \((\d+) days @ INR ([\d,]+)\/day.*$/,
    (room, days, rent) => `${named(ROOMS, room, "te")} (${days} రోజులు, రోజుకు ₹${rent})`,
    (room, days, rent) => `${named(ROOMS, room, "hi")} (${days} दिन, ₹${rent}/दिन)`,
  ],
  [
    /^Medical ICU Bed Rent \((.+)\)$/,
    (when) => `ICU బెడ్ అద్దె (${when})`,
    (when) => `ICU बेड का किराया (${when})`,
  ],
  [
    /^Complete Blood Count \(CBC\) Lab Order #(L-\d+)$/,
    (id) => `CBC రక్త పరీక్ష, ల్యాబ్ ఆర్డర్ #${id}`,
    (id) => `CBC ख़ून की जाँच, लैब ऑर्डर #${id}`,
  ],
  [
    /^Complete Blood Count \(CBC\) Lab Order #(L-\d+) \(billed.*$/,
    (id) => `CBC రక్త పరీక్ష, ల్యాబ్ ఆర్డర్ #${id} (రెండుసార్లు వేశారు)`,
    (id) => `CBC ख़ून की जाँच, लैब ऑर्डर #${id} (दो बार लगाया गया)`,
  ],
  [
    /^Meropenem 1g x 6 vials Invoice #(PH-\d+)$/,
    (id) => `మెరోపెనెమ్ 1g ఇంజెక్షన్, 6 వయల్స్, ఇన్వాయిస్ #${id}`,
    (id) => `मेरोपेनम 1g इंजेक्शन, 6 शीशियाँ, इनवॉइस #${id}`,
  ],
  [
    /^Meropenem 1g x 6 vials Invoice #(PH-\d+) \(duplicate.*$/,
    (id) => `మెరోపెనెమ్ 1g ఇంజెక్షన్, 6 వయల్స్, ఇన్వాయిస్ #${id} (రెండుసార్లు వేశారు)`,
    (id) => `मेरोपेनम 1g इंजेक्शन, 6 शीशियाँ, इनवॉइस #${id} (दो बार लगाया गया)`,
  ],

  // Line items in the generated demo bills
  [
    /^(.+) Lab Order #(L-\d+)( \(billed twice\))?$/,
    (test, id, twice) =>
      `${named(DEMO_ITEMS, test, "te")}, ల్యాబ్ ఆర్డర్ #${id}${twice ? " (రెండుసార్లు వేశారు)" : ""}`,
    (test, id, twice) =>
      `${named(DEMO_ITEMS, test, "hi")}, लैब ऑर्डर #${id}${twice ? " (दो बार लगाया गया)" : ""}`,
  ],
  [
    /^(.+) Invoice #(PH-\d+)( \(duplicate posting\))?$/,
    (item, id, twice) =>
      `${named(DEMO_ITEMS, item, "te")}, ఇన్వాయిస్ #${id}${twice ? " (రెండుసార్లు వేశారు)" : ""}`,
    (item, id, twice) =>
      `${named(DEMO_ITEMS, item, "hi")}, इनवॉइस #${id}${twice ? " (दो बार लगाया गया)" : ""}`,
  ],
  [
    /^(.+) \(sticker attached\)$/,
    (item) => `${named(DEMO_ITEMS, item, "te")} (స్టిక్కర్ జోడించారు)`,
    (item) => `${named(DEMO_ITEMS, item, "hi")} (स्टिकर साथ है)`,
  ],
  [
    /^(.+) \(barcode sticker missing\)$/,
    (item) => `${named(DEMO_ITEMS, item, "te")} (బార్‌కోడ్ స్టిక్కర్ లేదు)`,
    (item) => `${named(DEMO_ITEMS, item, "hi")} (बारकोड स्टिकर नहीं है)`,
  ],
];

function named(names: Record<string, Translated>, name: string, lang: keyof Translated): string {
  return names[name]?.[lang] ?? name;
}

function sameWindow(when: string, lang: keyof Translated): string {
  if (when !== "same window") return when;
  return lang === "te" ? "అదే సమయం" : "वही समय";
}

/** Translate text returned by the gateway; unknown text comes back unchanged. */
export function serverText(text: string, lang: LanguageCode): string {
  const phrase = lang !== "en" && (PHRASES[text] ?? DEMO_ITEMS[text])?.[lang];
  if (phrase) return phrase;
  for (const [pattern, te, hi, en] of RULES) {
    const match = pattern.exec(text);
    if (match) return { te, hi, en }[lang]?.(...match.slice(1)) ?? text;
  }
  return text;
}

/**
 * Plain-language meaning of the clauses the auditor cites from the two sample policies that
 * share this numbering. Clause numbers mean something else in other policies, hence the check.
 */
const SAMPLE_POLICIES = ["TRAP_POLICY_5000_CAP", "STARSHIELD_GOLD_POLICY_V2026"];

const CLAUSE_MEANINGS: Record<string, Translated> = {
  "CL-3.1": {
    te: "గది అద్దెకు రోజుకు బీమా మొత్తంలో 1% వరకే పరిమితి. అంతకంటే ఖరీదైన గది తీసుకుంటే అదనపు అద్దెతో పాటు సర్జన్, మత్తు డాక్టర్, ఆపరేషన్ థియేటర్ ఛార్జీల్లో కూడా అదే నిష్పత్తిలో కోత పడుతుంది. మందులు, పరీక్షలు, ఇంప్లాంట్లు, ICU ఛార్జీలకు ఈ కోత వర్తించదు.",
    hi: "कमरे का किराया रोज़ बीमा राशि के 1% तक ही मिलता है। इससे महँगा कमरा लेने पर अतिरिक्त किराए के साथ सर्जन, एनेस्थीसिया डॉक्टर और ऑपरेशन थिएटर के चार्ज में भी उसी अनुपात में कटौती होती है। दवाइयों, जाँच, इम्प्लांट और ICU पर यह कटौती लागू नहीं होती।",
  },
  "CL-5.2": {
    te: "గ్లోవ్స్, మాస్కులు, శానిటైజర్, అడ్మిషన్ కిట్, థర్మామీటర్, టిష్యూ రోల్స్, డైపర్లు వంటి IRDAI List-I వస్తువులకు బీమా చెల్లించదు. కన్జ్యూమబుల్స్ రైడర్ అమల్లో ఉంటే మాత్రం చెల్లిస్తుంది.",
    hi: "दस्ताने, मास्क, सैनिटाइज़र, एडमिशन किट, थर्मामीटर, टिशू रोल और डायपर जैसे IRDAI List-I के सामान का पैसा बीमा नहीं देता। कंज़्यूमेबल्स राइडर चालू हो तभी यह पैसा मिलता है।",
  },
  "CL-5.3": {
    te: "ఆపరేషన్‌లో శరీరంలో అమర్చే టైటానియం ప్లేట్లు, స్క్రూలు, నెయిల్స్, కంటి లెన్సులు, గుండె స్టెంట్ల వంటి ఇంప్లాంట్లకు బీమా మొత్తం వరకు చెల్లిస్తారు (NPPA ధర పరిమితికి లోబడి). వీటిని List-I వస్తువులుగా పరిగణించరు.",
    hi: "ऑपरेशन में शरीर में लगने वाली टाइटेनियम प्लेट, स्क्रू, नेल, आँख के लेंस और दिल के स्टेंट जैसे इम्प्लांट का पैसा बीमा राशि तक मिलता है (NPPA की तय कीमत के अंदर)। इन्हें List-I का सामान नहीं माना जाता।",
  },
  "CL-6.1": {
    te: "ప్రతి క్లెయిమ్‌కు సంతకం, ముద్ర ఉన్న తుది బిల్లు, సంతకం చేసిన డిశ్చార్జ్ సమ్మరీ, బ్యాచ్ నంబర్లు ఉన్న అసలు GST మందుల బిల్లులు తప్పనిసరి.",
    hi: "हर क्लेम के लिए हस्ताक्षर और मुहर वाला अंतिम बिल, हस्ताक्षर वाली डिस्चार्ज समरी, और बैच नंबर वाले दवाइयों के असली GST बिल ज़रूरी हैं।",
  },
  "CL-6.3": {
    te: "ఒకే సమయం, ఒకే ల్యాబ్ ఆర్డర్ నంబర్‌తో ఉన్న పరీక్షను రెండుసార్లు బిల్లు చేస్తే దాన్ని రెండుసార్లు వేసిన ఛార్జీగా గుర్తించి, ఆ మొత్తాన్ని తిరస్కరిస్తారు.",
    hi: "एक ही समय और एक ही लैब ऑर्डर नंबर वाली जाँच का बिल दो बार लगे तो उसे दोहराया गया चार्ज मानकर उसकी रकम नहीं दी जाती।",
  },
};

/** Null in English, and for clauses with no prepared translation. */
export function clauseMeaning(docId: string, section: string, lang: LanguageCode): string | null {
  if (lang === "en" || !SAMPLE_POLICIES.includes(docId)) return null;
  return CLAUSE_MEANINGS[section]?.[lang] ?? null;
}
