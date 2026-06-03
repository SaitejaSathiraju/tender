"""Pre-defined keyword library organised by business category."""

KEYWORD_CATEGORIES = {
    "AI & Technology": [
        "Artificial Intelligence", "Machine Learning", "Web Application Firewall", "Deep Learning",
        "Neural Networks", "Natural Language Processing", "Robotics",
        "Algorithm Development", "Data Analytics", "Big Data",
        "Predictive Analytics", "Computer Vision", "Image Processing",
        "Speech Recognition", "AI Ethics", "AI Governance",
        "Autonomous Systems", "Reinforcement Learning", "Supervised Learning",
        "Unsupervised Learning", "AI Infrastructure", "Cloud Computing",
        "Edge Computing", "Internet of Things", "Smart Cities", "Blockchain",
        "Data Privacy", "AI Policy", "AI Regulation", "AI Strategy",
        "AI Implementation", "AI Integration", "AI Models", "AI Platforms",
        "AI Services", "AI Solutions", "AI Systems", "AI Research",
        "AI Development", "AI Procurement", "AI Powered", "AI Based",
        "Battery Energy Storage System",
    ],

    "Cybersecurity": [
        "Cybersecurity", "Email Security", "Web Gateway",
        "Security Operation Centre", "SOC as service",
        "Vulnerability Assessment", "Penetration Testing",
        "Application Audit", "Endpoint Detection and Response", "EDR",
        "Endpoint Security", "Endpoint Protection", "EPS EPP",
        "Vulnerability Management", "NextGen Firewall", "Firewall", "UTM Firewall",
        "Spear Phishing", "Incident Response", "Cyber Security Audit",
        "Cyber Security Assessment", "Antivirus", "Centralized Antivirus",
        "SIEM", "SOAR", "UEBA", "Threat Intelligence Platform",
        "Web Application Firewall", "WAF", "Data Loss Prevention", "DLP",
        "Secure Web Gateway", "Secure Email Gateway",
    ],

    "AgriTech": [
        "Precision Farming", "Precision Agriculture",
        "AI ML Agriculture", "Agriculture Platform", "Agriculture Dashboard",
        "Crop Yield Estimation", "Crop Loss Estimation",
        "Crop Growth Monitoring", "Crop Health Monitoring",
        "Soil Sensors", "Soil Health", "IoT Sensors Agriculture",
        "Farmer Database", "Farmer Advisory", "Farmer App",
        "Disease Early Warning", "Crop Diversification",
        "Smart Irrigation", "Drone Farming", "Blockchain Agriculture",
        "Geo Tagging Farm", "Kisan Database", "Satellite Imagery Agriculture",
    ],

    "E-Gov & Web Development": [
        "Mobile Application Development", "Web Application Development",
        "Application Development", "Software Development",
        "e-Governance", "e-Government", "Digital India",
        "Government Portal", "Citizen Services Portal",
        "Online Services", "Digital Platform", "IT Infrastructure",
        "System Integration", "API Development", "Database Management",
        "ERP Implementation", "CRM System", "Cloud Migration",
    ],

    "Manpower & Staffing": [
        "Manpower", "Technical Manpower", "Skilled Manpower",
        "Semi Skilled Manpower", "Unskilled Manpower",
        "National Informatics Centre", "NICSI",
        "Hiring", "HR Services", "Human Resource Services",
        "Staffing Services", "Outsourcing", "Contract Staffing",
        "IT Staffing", "Consultant Hiring",
    ],
}

# Flat list for quick lookup
ALL_KEYWORDS = [kw for kws in KEYWORD_CATEGORIES.values() for kw in kws]
