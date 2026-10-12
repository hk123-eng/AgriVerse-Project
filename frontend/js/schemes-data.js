// Government scheme reference data carried over from the original app (emoji removed).
// Last reviewed January 2025 - scheme rules change; users are told to confirm on the official site.
export const SCHEMES = [
  {
    "id": "pmfby",
    "name": "PM Fasal Bima Yojana",
    "nameHindi": "प्रधानमंत्री फसल बीमा योजना",
    "ministry": "Agriculture",
    "category": "Insurance",
    "description": "Crop insurance scheme to provide financial support to farmers in case of crop failure due to natural calamities, pests, and diseases.",
    "benefits": [
      "Premium: 2% Kharif, 1.5% Rabi, 5% Commercial",
      "Coverage for all food & oilseed crops",
      "Claims settled within 2 months",
      "Smartphone-based crop cutting"
    ],
    "eligibility": [
      "All farmers (landowners/tenants/sharecroppers)",
      "Crop loan borrowers (compulsory till 2020, now voluntary)",
      "Non-loanee farmers voluntary"
    ],
    "documents": [
      "Aadhaar Card",
      "Land Records (Khatauni/ROR)",
      "Bank Account Details",
      "Sowing Certificate from Patwari"
    ],
    "applyLink": "https://pmfby.gov.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "pmkisan",
    "name": "PM-KISAN Samman Nidhi",
    "nameHindi": "पीएम-किसान सम्मान निधि",
    "ministry": "Agriculture",
    "category": "Subsidy",
    "description": "Direct income support of ₹6,000 per year to all landholding farmer families to supplement their financial needs.",
    "benefits": [
      "₹6,000 per year in 3 installments of ₹2,000",
      "Direct Bank Transfer (DBT)",
      "100% Central Government funded",
      "No middlemen involvement"
    ],
    "eligibility": [
      "All landholding farmer families",
      "Subject to exclusion criteria (IT payees, govt employees excluded)",
      "Valid Aadhaar linked bank account"
    ],
    "documents": [
      "Aadhaar Card",
      "Land ownership documents",
      "Bank Passbook with IFSC"
    ],
    "applyLink": "https://pmkisan.gov.in",
    "helpline": "155261 / 011-24300606"
  },
  {
    "id": "kcc",
    "name": "Kisan Credit Card (KCC)",
    "nameHindi": "किसान क्रेडिट कार्ड",
    "ministry": "Finance",
    "category": "Credit",
    "description": "Provides farmers with affordable credit for agricultural needs, including crop production, post-harvest expenses, and allied activities.",
    "benefits": [
      "Credit limit up to ₹3 lakh at 4% interest",
      "2% interest subvention + 3% prompt repayment bonus",
      "Covers crop production, allied activities, consumption",
      "Personal accident insurance up to ₹50,000"
    ],
    "eligibility": [
      "Owner cultivators",
      "Tenant farmers & sharecroppers",
      "SHGs & JLGs of farmers",
      "Fisheries & animal husbandry farmers"
    ],
    "documents": [
      "Identity Proof (Aadhaar/Voter ID)",
      "Address Proof",
      "Land Documents/Tenancy Agreement",
      "2 Passport Photos"
    ],
    "applyLink": "https://pmkisan.gov.in/KCC.aspx",
    "helpline": "1800-180-1551"
  },
  {
    "id": "pmksy",
    "name": "PM Krishi Sinchayee Yojana",
    "nameHindi": "प्रधानमंत्री कृषि सिंचाई योजना",
    "ministry": "Agriculture",
    "category": "Irrigation",
    "description": "Har Khet Ko Paani - Ensuring water availability to every farm through micro irrigation and water management.",
    "benefits": [
      "55% subsidy for small/marginal farmers",
      "45% subsidy for other farmers",
      "Drip & sprinkler system support",
      "Per Drop More Crop component"
    ],
    "eligibility": [
      "All categories of farmers",
      "Priority to drought-prone areas",
      "Farmers with assured water source"
    ],
    "documents": [
      "Land Records",
      "Aadhaar Card",
      "Bank Account",
      "Water source proof",
      "Quotation from authorized dealer"
    ],
    "applyLink": "https://pmksy.gov.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "soil",
    "name": "Soil Health Card Scheme",
    "nameHindi": "मृदा स्वास्थ्य कार्ड योजना",
    "ministry": "Agriculture",
    "category": "Subsidy",
    "description": "Provides soil health cards to farmers with crop-wise nutrient recommendations to improve productivity and reduce fertilizer costs.",
    "benefits": [
      "Free soil testing every 2 years",
      "12 parameters tested (N, P, K, S, Zn, Fe, Cu, Mn, Bo, pH, EC, OC)",
      "Crop-wise fertilizer recommendations",
      "Reduces input costs by 8-10%"
    ],
    "eligibility": [
      "All farmers across India",
      "Any size of land holding",
      "No income criteria"
    ],
    "documents": [
      "Aadhaar Card",
      "Land Details",
      "Mobile Number"
    ],
    "applyLink": "https://soilhealth.dac.gov.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "enam",
    "name": "e-NAM (National Agriculture Market)",
    "nameHindi": "राष्ट्रीय कृषि बाज़ार",
    "ministry": "Agriculture",
    "category": "Market",
    "description": "Pan-India electronic trading portal linking APMCs across states to create unified national market for agricultural commodities.",
    "benefits": [
      "Better price discovery",
      "Transparent auction process",
      "Online payment within 24-48 hours",
      "Reduced intermediaries",
      "Access to more buyers"
    ],
    "eligibility": [
      "All farmers with produce to sell",
      "Traders & commission agents",
      "FPOs & cooperatives"
    ],
    "documents": [
      "Aadhaar Card",
      "Bank Account",
      "Mobile Number",
      "Mandi registration (if trader)"
    ],
    "applyLink": "https://enam.gov.in",
    "helpline": "1800-270-0224"
  },
  {
    "id": "pkvy",
    "name": "Paramparagat Krishi Vikas Yojana",
    "nameHindi": "परम्परागत कृषि विकास योजना",
    "ministry": "Agriculture",
    "category": "Organic",
    "description": "Promotes organic farming through cluster approach with PGS (Participatory Guarantee System) certification.",
    "benefits": [
      "₹50,000 per hectare over 3 years",
      "Covers inputs, certification, marketing",
      "Premium prices for organic produce",
      "Training & capacity building"
    ],
    "eligibility": [
      "Groups of 50+ farmers in cluster",
      "Minimum 20 hectares contiguous land",
      "Commitment to organic practices"
    ],
    "documents": [
      "Group registration",
      "Land Records",
      "Aadhaar of all members",
      "Bank Account"
    ],
    "applyLink": "https://pgsindia-ncof.gov.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "pmkmy",
    "name": "PM Kisan Maandhan Yojana",
    "nameHindi": "पीएम किसान मानधन योजना",
    "ministry": "Agriculture",
    "category": "Pension",
    "description": "Voluntary pension scheme for small and marginal farmers providing ₹3,000 monthly pension after age 60.",
    "benefits": [
      "₹3,000 monthly pension after 60",
      "Govt contributes equal amount",
      "Family pension to spouse",
      "Nominal contribution ₹55-200/month"
    ],
    "eligibility": [
      "Small & marginal farmers (land up to 2 hectares)",
      "Age 18-40 years",
      "Not covered under other pension schemes"
    ],
    "documents": [
      "Aadhaar Card",
      "Land Records",
      "Bank Account",
      "Age Proof"
    ],
    "applyLink": "https://maandhan.in",
    "helpline": "1800-267-6888"
  },
  {
    "id": "aif",
    "name": "Agriculture Infrastructure Fund",
    "nameHindi": "कृषि अवसंरचना कोष",
    "ministry": "Agriculture",
    "category": "Credit",
    "description": "₹1 lakh crore financing facility for post-harvest management & community farming assets.",
    "benefits": [
      "3% interest subvention on loans up to ₹2 crore",
      "Credit guarantee coverage",
      "15-year repayment with 2-year moratorium",
      "Covers warehouses, cold storage, processing units"
    ],
    "eligibility": [
      "Farmers",
      "FPOs, PACS, Cooperatives",
      "Agri-entrepreneurs",
      "Startups & joint ventures"
    ],
    "documents": [
      "Project Report",
      "Land Documents",
      "Bank Account",
      "GST Registration (if applicable)"
    ],
    "applyLink": "https://agriinfra.dac.gov.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "pmfme",
    "name": "PM Formalisation of Micro Food Enterprises",
    "nameHindi": "पीएम सूक्ष्म खाद्य उद्योग उन्नयन योजना",
    "ministry": "Food Processing",
    "category": "Subsidy",
    "description": "Support for upgradation of existing micro food processing enterprises with One District One Product approach.",
    "benefits": [
      "35% credit-linked subsidy (max ₹10 lakh)",
      "Seed capital for SHGs (₹40,000/member)",
      "Free training & handholding",
      "Marketing & branding support"
    ],
    "eligibility": [
      "Existing micro food processing units",
      "SHGs, FPOs, Cooperatives",
      "Individual entrepreneurs"
    ],
    "documents": [
      "Udyam Registration",
      "Project Report",
      "Bank Account",
      "Land/Rent Agreement"
    ],
    "applyLink": "https://pmfme.mofpi.gov.in",
    "helpline": "1800-111-175"
  },
  {
    "id": "smam",
    "name": "Sub-Mission on Agricultural Mechanization",
    "nameHindi": "कृषि यंत्रीकरण उप-मिशन",
    "ministry": "Agriculture",
    "category": "Subsidy",
    "description": "Promoting farm mechanization through subsidized farm machinery and custom hiring centres.",
    "benefits": [
      "40-50% subsidy on farm machinery",
      "80% subsidy for CHCs (Custom Hiring Centres)",
      "Covers tractors, harvesters, implements",
      "Training on machinery operation"
    ],
    "eligibility": [
      "Individual farmers",
      "FPOs, Cooperatives, SHGs",
      "Entrepreneurs for CHC",
      "Priority to SC/ST & small farmers"
    ],
    "documents": [
      "Aadhaar Card",
      "Land Records",
      "Bank Account",
      "Caste Certificate (if SC/ST)"
    ],
    "applyLink": "https://agrimachinery.nic.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "rkvy",
    "name": "Rashtriya Krishi Vikas Yojana",
    "nameHindi": "राष्ट्रीय कृषि विकास योजना",
    "ministry": "Agriculture",
    "category": "Subsidy",
    "description": "Incentivizes states to increase investment in agriculture and allied sectors for overall growth.",
    "benefits": [
      "Flexible funding for state priorities",
      "Covers crops, horticulture, livestock",
      "Infrastructure development",
      "Agri-business promotion"
    ],
    "eligibility": [
      "Through state agriculture departments",
      "Farmers benefit indirectly",
      "Project-based implementation"
    ],
    "documents": [
      "Apply through state schemes",
      "Requirements vary by project"
    ],
    "applyLink": "https://rkvy.nic.in",
    "helpline": "011-23382651"
  },
  {
    "id": "nfsm",
    "name": "National Food Security Mission",
    "nameHindi": "राष्ट्रीय खाद्य सुरक्षा मिशन",
    "ministry": "Agriculture",
    "category": "Subsidy",
    "description": "Increasing production of rice, wheat, pulses, coarse cereals & commercial crops through area expansion and productivity enhancement.",
    "benefits": [
      "Subsidized certified seeds (50%)",
      "INM/IPM demonstrations",
      "Farm machinery assistance",
      "Cluster demonstrations"
    ],
    "eligibility": [
      "Farmers in identified districts",
      "Focus on pulses & oilseeds",
      "SC/ST farmers priority"
    ],
    "documents": [
      "Aadhaar Card",
      "Land Records",
      "Bank Account"
    ],
    "applyLink": "https://nfsm.gov.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "midh",
    "name": "Mission for Integrated Development of Horticulture",
    "nameHindi": "एकीकृत बागवानी विकास मिशन",
    "ministry": "Agriculture",
    "category": "Horticulture",
    "description": "Holistic development of horticulture sector including fruits, vegetables, flowers, spices, and plantation crops.",
    "benefits": [
      "Subsidy for orchard establishment (40-75%)",
      "Protected cultivation support",
      "Post-harvest infrastructure",
      "INM/IPM support"
    ],
    "eligibility": [
      "All farmers",
      "Priority to NE & Himalayan states",
      "FPOs & cooperatives"
    ],
    "documents": [
      "Land Records",
      "Aadhaar Card",
      "Bank Account",
      "Project Proposal"
    ],
    "applyLink": "https://midh.gov.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "acabc",
    "name": "Agri-Clinics & Agri-Business Centres",
    "nameHindi": "कृषि क्लिनिक एवं कृषि व्यवसाय केंद्र",
    "ministry": "Agriculture",
    "category": "Credit",
    "description": "Supports agriculture graduates to set up agri-ventures providing extension services to farmers.",
    "benefits": [
      "Free 2-month training (MANAGE)",
      "44% subsidy on project cost",
      "Loans up to ₹20 lakh individuals, ₹1 crore groups",
      "Handholding support for 5 years"
    ],
    "eligibility": [
      "Agriculture graduates/diploma holders",
      "Age: no limit",
      "Biological science graduates with relevant experience"
    ],
    "documents": [
      "Degree/Diploma Certificate",
      "Project Report",
      "Bank Account",
      "Aadhaar Card"
    ],
    "applyLink": "https://acabcmis.gov.in",
    "helpline": "1800-425-1556"
  },
  {
    "id": "nmsa",
    "name": "National Mission for Sustainable Agriculture",
    "nameHindi": "राष्ट्रीय सतत कृषि मिशन",
    "ministry": "Agriculture",
    "category": "Climate",
    "description": "Promotes sustainable agriculture through climate change adaptation, water use efficiency, and soil health management.",
    "benefits": [
      "Rainfed area development",
      "On-farm water management",
      "Soil health management",
      "Climate resilient practices"
    ],
    "eligibility": [
      "Farmers in rainfed areas",
      "Priority to resource-poor farmers",
      "Focus on 100 most vulnerable districts"
    ],
    "documents": [
      "Aadhaar Card",
      "Land Records",
      "Bank Account"
    ],
    "applyLink": "https://nmsa.dac.gov.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "deds",
    "name": "Dairy Entrepreneurship Development Scheme",
    "nameHindi": "डेयरी उद्यमिता विकास योजना",
    "ministry": "Animal Husbandry",
    "category": "Dairy",
    "description": "Promotes modern dairy farms and infrastructure for milk production, processing and marketing.",
    "benefits": [
      "25% subsidy (33% for SC/ST)",
      "Covers dairy units, milk processing, cold chain",
      "Back-ended subsidy through banks",
      "NABARD refinance available"
    ],
    "eligibility": [
      "Farmers, entrepreneurs, SHGs",
      "Dairy cooperatives",
      "Companies & NGOs"
    ],
    "documents": [
      "Project Report",
      "Land Documents",
      "Bank Account",
      "Caste Certificate (if applicable)"
    ],
    "applyLink": "https://dahd.nic.in",
    "helpline": "1800-180-1551"
  },
  {
    "id": "gobar",
    "name": "GOBAR-Dhan (Galvanizing Organic Bio-Agro Resources)",
    "nameHindi": "गोबर-धन योजना",
    "ministry": "Jal Shakti",
    "category": "Organic",
    "description": "Converting cattle dung and solid waste into compost, biogas, and bio-CNG for additional income and clean energy.",
    "benefits": [
      "Support for biogas plants",
      "Organic fertilizer production",
      "Additional farmer income",
      "Clean cooking fuel"
    ],
    "eligibility": [
      "Individual households",
      "Dairy cooperatives",
      "Village clusters",
      "Entrepreneurs"
    ],
    "documents": [
      "Aadhaar Card",
      "Land/Space availability proof",
      "Bank Account"
    ],
    "applyLink": "https://sbm.gov.in/gbdw20",
    "helpline": "1800-180-1551"
  }
];

export const ELIGIBILITY_QUESTIONS = [
  {
    "id": "land_size",
    "question": "What is your total agricultural land holding?",
    "type": "select",
    "options": [
      {
        "value": "marginal",
        "label": "Less than 1 hectare (Marginal)"
      },
      {
        "value": "small",
        "label": "1-2 hectares (Small)"
      },
      {
        "value": "medium",
        "label": "2-4 hectares (Medium)"
      },
      {
        "value": "large",
        "label": "More than 4 hectares (Large)"
      }
    ]
  },
  {
    "id": "farmer_type",
    "question": "What is your farming status?",
    "type": "options",
    "options": [
      {
        "value": "owner",
        "label": "Owner Cultivator"
      },
      {
        "value": "tenant",
        "label": "Tenant Farmer"
      },
      {
        "value": "sharecropper",
        "label": "Sharecropper"
      },
      {
        "value": "landless",
        "label": "Landless Laborer"
      }
    ]
  },
  {
    "id": "age",
    "question": "What is your age group?",
    "type": "options",
    "options": [
      {
        "value": "18-30",
        "label": "18-30 years"
      },
      {
        "value": "30-40",
        "label": "30-40 years"
      },
      {
        "value": "40-60",
        "label": "40-60 years"
      },
      {
        "value": "60+",
        "label": "Above 60 years"
      }
    ]
  },
  {
    "id": "interests",
    "question": "What are you looking for? (Select all that apply)",
    "type": "multi",
    "options": [
      {
        "value": "credit",
        "label": "Credit/Loan"
      },
      {
        "value": "insurance",
        "label": "Crop Insurance"
      },
      {
        "value": "subsidy",
        "label": "Subsidies"
      },
      {
        "value": "pension",
        "label": "Pension"
      },
      {
        "value": "irrigation",
        "label": "Irrigation"
      },
      {
        "value": "organic",
        "label": "Organic Farming"
      }
    ]
  },
  {
    "id": "category",
    "question": "Do you belong to any special category?",
    "type": "options",
    "options": [
      {
        "value": "general",
        "label": "General"
      },
      {
        "value": "sc",
        "label": "SC (Scheduled Caste)"
      },
      {
        "value": "st",
        "label": "ST (Scheduled Tribe)"
      },
      {
        "value": "obc",
        "label": "OBC"
      },
      {
        "value": "woman",
        "label": "Woman Farmer"
      }
    ]
  }
];
