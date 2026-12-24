import {parseInstant} from './datetime'
// Customer-facing i18n for the portal / help surfaces (Wave 3, G3).
// English + Bangla strings for the key portal surfaces, an honest
// language picker (only these two are offered), Asia/Dhaka dates in
// DD MMM YYYY form and locale number formats. The public help centre
// carries the same Bangla chrome server-side (core/knowledge.py).

export type PortalLang = 'en' | 'bn'

const KEY = 'priyo:portal-lang'

export function initialPortalLang(): PortalLang {
  try {
    const saved = localStorage.getItem(KEY)
    if (saved === 'bn' || saved === 'en') return saved
  } catch { /* storage unavailable */ }
  return typeof navigator !== 'undefined' && navigator.language?.toLowerCase().startsWith('bn') ? 'bn' : 'en'
}

export function savePortalLang(lang: PortalLang) {
  try { localStorage.setItem(KEY, lang) } catch { /* storage unavailable */ }
  if (typeof document !== 'undefined') document.documentElement.lang = lang === 'bn' ? 'bn' : 'en'
}

export const portalStrings = {
  en: {
    yourRequests: 'Your support requests',
    yourRequestsShort: 'Your requests',
    gateIntro: 'Read your conversations and follow up with Priyo Support. Help articles are open to everyone — no sign-in needed.',
    helpCenter: 'Help center',
    staffSignIn: 'Staff sign-in',
    newRequest: 'New request',
    searchRequests: 'Search your requests',
    search: 'Search',
    clearSearch: 'Clear search',
    noRequests: 'No requests to show',
    noRequestsHint: 'Requests linked to your customer account will appear here.',
    noMatching: 'No matching requests',
    noMatchingHint: 'Try another search or clear it.',
    chooseRequest: 'Choose a request',
    chooseRequestHint: 'Your conversation and request details will appear here.',
    replyToSupport: 'Reply to support',
    writeReply: 'Write your reply…',
    sendReply: 'Send reply',
    saving: 'Saving…',
    backToRequests: 'Back to your requests',
    language: 'Language',
    attachFiles: 'Attach files',
    removeFile: 'Remove',
    preview: 'Preview',
    hidePreview: 'Hide preview',
    download: 'Download',
    checkingFile: 'Checking file…',
    scanNote: 'Checked by the malware scanner before download.',
    uploadsUnavailable: 'File uploads are currently unavailable because malware scanning is not configured. Files are never accepted unscanned.',
    attachHint: 'Up to 3 files, 5 MiB each and 8 MiB combined. PDF, PNG, JPEG or text. Files are malware-scanned when sent.',
    newSupportRequest: 'New support request',
    subject: 'Subject',
    whatHelp: 'What do you need help with?',
    submitRequest: 'Submit request',
    submitting: 'Submitting…',
    department: 'Support department',
    chooseDepartment: 'Choose a department',
    ratingQuestion: 'How was your support experience?',
    submitFeedback: 'Submit feedback',
    timesDhaka: 'Times shown in Asia/Dhaka.',
    page: 'Page',
    open: 'Open', pending: 'Pending', closed: 'Closed', new: 'New',
    you: 'You', priyoSupport: 'Priyo Support',
  },
  bn: {
    yourRequests: 'আপনার সহায়তার অনুরোধ',
    yourRequestsShort: 'আপনার অনুরোধ',
    gateIntro: 'আপনার কথোপকথন পড়ুন এবং প্রিয় সাপোর্টের সঙ্গে যোগাযোগ রাখুন। সহায়তার লেখা সবার জন্য খোলা — সাইন-ইন লাগবে না।',
    helpCenter: 'সহায়তা কেন্দ্র',
    staffSignIn: 'কর্মী সাইন-ইন',
    newRequest: 'নতুন অনুরোধ',
    searchRequests: 'আপনার অনুরোধ খুঁজুন',
    search: 'খুঁজুন',
    clearSearch: 'খোঁজ মুছুন',
    noRequests: 'দেখানোর মতো অনুরোধ নেই',
    noRequestsHint: 'আপনার গ্রাহক অ্যাকাউন্টের সঙ্গে যুক্ত অনুরোধ এখানে দেখা যাবে।',
    noMatching: 'মিলে যাওয়া অনুরোধ নেই',
    noMatchingHint: 'অন্য কিছু খুঁজুন অথবা খোঁজ মুছে ফেলুন।',
    chooseRequest: 'একটি অনুরোধ বেছে নিন',
    chooseRequestHint: 'আপনার কথোপকথন ও অনুরোধের বিবরণ এখানে দেখা যাবে।',
    replyToSupport: 'সাপোর্টে উত্তর দিন',
    writeReply: 'আপনার উত্তর লিখুন…',
    sendReply: 'উত্তর পাঠান',
    saving: 'সংরক্ষণ হচ্ছে…',
    backToRequests: 'আপনার অনুরোধে ফিরুন',
    language: 'ভাষা',
    attachFiles: 'ফাইল যোগ করুন',
    removeFile: 'সরান',
    preview: 'প্রিভিউ',
    hidePreview: 'প্রিভিউ লুকান',
    download: 'ডাউনলোড',
    checkingFile: 'ফাইল যাচাই হচ্ছে…',
    scanNote: 'ডাউনলোডের আগে ম্যালওয়্যার স্ক্যানারে যাচাই করা হয়।',
    uploadsUnavailable: 'ম্যালওয়্যার স্ক্যানিং চালু না থাকায় এখন ফাইল আপলোড করা যাচ্ছে না। স্ক্যান ছাড়া ফাইল কখনো নেওয়া হয় না।',
    attachHint: 'সর্বোচ্চ ৩টি ফাইল, প্রতিটি ৫ MiB এবং মোট ৮ MiB। PDF, PNG, JPEG অথবা টেক্সট। পাঠানোর সময় ফাইল ম্যালওয়্যার-স্ক্যান করা হয়।',
    newSupportRequest: 'নতুন সহায়তার অনুরোধ',
    subject: 'বিষয়',
    whatHelp: 'কী সাহায্য দরকার?',
    submitRequest: 'অনুরোধ পাঠান',
    submitting: 'পাঠানো হচ্ছে…',
    department: 'সাপোর্ট বিভাগ',
    chooseDepartment: 'বিভাগ বেছে নিন',
    ratingQuestion: 'আপনার সাপোর্ট অভিজ্ঞতা কেমন ছিল?',
    submitFeedback: 'মতামত পাঠান',
    timesDhaka: 'সময় এশিয়া/ঢাকা অনুযায়ী দেখানো হয়েছে।',
    page: 'পৃষ্ঠা',
    open: 'খোলা', pending: 'অপেক্ষমাণ', closed: 'বন্ধ', new: 'নতুন',
    you: 'আপনি', priyoSupport: 'প্রিয় সাপোর্ট',
  },
} as const

export type PortalStrings = typeof portalStrings.en

/** DD MMM YYYY (+ time) in Asia/Dhaka, whatever the browser timezone,
 *  labelled with the zone like the desk stamps (R-5) — a Dhaka value in
 *  a UTC browser must not read as local time. */
export function dhakaDateTime(value: string, lang: PortalLang = 'en'): string {
  const date = parseInstant(value)
  if (!date) return lang === 'bn' ? 'সময় পাওয়া যাচ্ছে না' : 'Time unavailable'
  const locale = lang === 'bn' ? 'bn-BD' : 'en-GB'
  const day = new Intl.DateTimeFormat(locale, { timeZone: 'Asia/Dhaka', day: '2-digit', month: 'short', year: 'numeric' }).format(date)
  const time = new Intl.DateTimeFormat(locale, { timeZone: 'Asia/Dhaka', hour: 'numeric', minute: '2-digit' }).format(date)
  return `${day}, ${time} (Asia/Dhaka)`
}

export function dhakaDate(value: string, lang: PortalLang = 'en'): string {
  const date = parseInstant(value)
  if (!date) return ''
  return new Intl.DateTimeFormat(lang === 'bn' ? 'bn-BD' : 'en-GB',
    { timeZone: 'Asia/Dhaka', day: '2-digit', month: 'short', year: 'numeric' }).format(date)
}

export function formatNumber(value: number, lang: PortalLang = 'en'): string {
  return new Intl.NumberFormat(lang === 'bn' ? 'bn-BD' : 'en-GB').format(value)
}

/** Correct sizes everywhere: 108 B, 1.5 KB, 5.0 MB — never "0 KB". */
export function formatFileSize(bytes: number | null | undefined, lang: PortalLang = 'en'): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes) || bytes < 0) return ''
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit++ }
  const digits = unit === 0 || Number.isInteger(value) ? 0 : value >= 100 ? 0 : 1
  const number = new Intl.NumberFormat(lang === 'bn' ? 'bn-BD' : 'en-GB',
    { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value)
  return `${number} ${units[unit]}`
}
