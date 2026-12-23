/**
 * Complete navigation map covering ALL 35 required owner dashboard pages (Section 8).
 * Milestone 1 pages link to live API-backed routes; M2–M7 pages link to honest roadmap views.
 */

export interface NavItem {
  id: number;
  label: string;
  labelHi: string;
  href: string;
  milestone: string;
  live: boolean;
  slug?: string;
  description?: string;
  tables?: string[];
  ownerOnly?: boolean;
}

export interface NavGroup {
  title: string;
  titleHi: string;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    title: "Home & Bots",
    titleHi: "होम और बॉट्स",
    items: [
      { id: 1, label: "Overview", labelHi: "ओवरव्यू", href: "/", milestone: "M1", live: true },
      { id: 2, label: "Connected Bots", labelHi: "कनेक्टेड बॉट्स", href: "/bots", milestone: "M1", live: true },
      { id: 3, label: "Bot Profile & Settings", labelHi: "बॉट प्रोफ़ाइल और सेटिंग्स", href: "/bot-settings", milestone: "M1", live: true },
    ],
  },
  {
    title: "Bot Builder",
    titleHi: "बॉट बिल्डर",
    items: [
      { id: 4, label: "Welcome Messages", labelHi: "वेलकम संदेश", href: "/welcome-messages", milestone: "M2", live: true },
      { id: 5, label: "Menu Builder", labelHi: "मेन्यू बिल्डर", href: "/menu-builder", milestone: "M2", live: true },
      { id: 6, label: "Form Builder", labelHi: "फ़ॉर्म बिल्डर", href: "/form-builder", milestone: "M3", live: true },
      { id: 17, label: "Templates & Quick Replies", labelHi: "टेम्प्लेट्स", href: "/templates", milestone: "M2", live: true },
      { id: 18, label: "Automatic Replies", labelHi: "ऑटो रिप्लाई", href: "/auto-replies", milestone: "M2", live: true },
      { id: 26, label: "Automation Workflows", labelHi: "ऑटोमेशन वर्कफ़्लो", href: "/workflows", milestone: "M7", live: true },
    ],
  },
  {
    title: "Education & Tests",
    titleHi: "शिक्षा और टेस्ट",
    items: [
      { id: 7, label: "Student Registration", labelHi: "छात्र पंजीकरण", href: "/student-registration", milestone: "M3", live: true },
      { id: 8, label: "Courses & Content", labelHi: "कोर्स और सामग्री", href: "/courses", milestone: "M4", live: true },
      { id: 9, label: "Subjects / Chapters / Lessons", labelHi: "विषय / अध्याय / पाठ", href: "/curriculum", milestone: "M4", live: true },
      { id: 21, label: "Quiz Builder", labelHi: "क्विज़ बिल्डर", href: "/quiz-builder", milestone: "M4", live: true },
      { id: 22, label: "Question Bank", labelHi: "प्रश्न बैंक", href: "/question-bank", milestone: "M4", live: true },
      { id: 23, label: "Test Series", labelHi: "टेस्ट सीरीज़", href: "/test-series", milestone: "M4", live: true },
      { id: 24, label: "Test Attempts & Results", labelHi: "टेस्ट परिणाम", href: "/test-results", milestone: "M4", live: true },
    ],
  },
  {
    title: "Shop & Stars (XTR)",
    titleHi: "शॉप और स्टार्स (XTR)",
    items: [
      { id: 10, label: "Digital Shop", labelHi: "डिजिटल शॉप", href: "/shop", milestone: "M5", live: true },
      { id: 11, label: "Products & Categories", labelHi: "प्रोडक्ट्स", href: "/products", milestone: "M5", live: true },
      { id: 12, label: "Orders & Fulfilment", labelHi: "ऑर्डर और डिलीवरी", href: "/orders", milestone: "M5", live: true },
      { id: 13, label: "Stars Ledger & Refunds", labelHi: "स्टार्स लेनदेन और रिफ़ंड", href: "/stars-transactions", milestone: "M5", live: true },
      { id: 27, label: "Referrals & Coupons", labelHi: "रेफ़रल और कूपन", href: "/referrals-coupons", milestone: "M7", live: true },
    ],
  },
  {
    title: "Audience & Operations",
    titleHi: "यूज़र और संचालन",
    items: [
      { id: 14, label: "Students / Users", labelHi: "छात्र / यूज़र्स", href: "/users", milestone: "M1", live: true },
      { id: 15, label: "Tags & Segments", labelHi: "टैग्स और सेगमेंट्स", href: "/segments", milestone: "M2", live: true },
      { id: 16, label: "Support Inbox", labelHi: "सपोर्ट इनबॉक्स", href: "/support-inbox", milestone: "M3", live: true },
      { id: 19, label: "Broadcast", labelHi: "ब्रॉडकास्ट", href: "/broadcast", milestone: "M6", live: true },
      { id: 20, label: "Scheduled Messages", labelHi: "शेड्यूल संदेश", href: "/scheduled-messages", milestone: "M6", live: true },
      { id: 25, label: "Filters & Moderation", labelHi: "फ़िल्टर और मॉडरेशन", href: "/moderation", milestone: "M6", live: true },
    ],
  },
  {
    title: "System",
    titleHi: "सिस्टम",
    items: [
      { id: 28, label: "Analytics & Reports", labelHi: "एनालिटिक्स", href: "/analytics", milestone: "M7", live: true },
      { id: 29, label: "Staff & Permissions", labelHi: "स्टाफ़ और अनुमतियाँ", href: "/staff", milestone: "M1", live: true, ownerOnly: true },
      { id: 30, label: "Activity Logs", labelHi: "एक्टिविटी लॉग्स", href: "/activity-logs", milestone: "M1", live: true },
      { id: 31, label: "File Manager", labelHi: "फ़ाइल मैनेजर", href: "/file-manager", milestone: "M4", live: true },
      { id: 32, label: "Backup & Restore", labelHi: "बैकअप और रीस्टोर", href: "/backups", milestone: "M7", live: true, ownerOnly: true },
      { id: 33, label: "Integrations / AI", labelHi: "इंटीग्रेशन / AI", href: "/ai-settings", milestone: "M7", live: true, ownerOnly: true },
      { id: 34, label: "General Settings", labelHi: "सामान्य सेटिंग्स", href: "/settings", milestone: "M1", live: true, ownerOnly: true },
      { id: 35, label: "Help & Diagnostics", labelHi: "सहायता और डायग्नोस्टिक्स", href: "/diagnostics", milestone: "M1", live: true },
    ],
  },
];

export const ALL_NAV_ITEMS: NavItem[] = NAV_GROUPS.flatMap((g) => g.items);

export function findPlannedModuleBySlug(slug: string): NavItem | undefined {
  return ALL_NAV_ITEMS.find((item) => item.slug === slug);
}
