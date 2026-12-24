// Support-widget panel strings (Wave 3/4): English + Bangla, reusing the
// portal i18n approach (portalI18n.ts) — same language type, same saved
// preference key, honest picker (only en/bn). The widget config's
// knowledge_locale is the default language; the visitor's picker choice
// is saved and wins on later visits. Admin preview passes the config, so
// preview reflects the configured language.
import {initialPortalLang,savePortalLang,type PortalLang} from './portalI18n'

export type WidgetLang=PortalLang

export function widgetLangFromConfig(knowledgeLocale:string|null|undefined):WidgetLang{
 return (knowledgeLocale||'').toLowerCase().startsWith('bn')?'bn':'en'
}
/** Config language first on a fresh visit; a saved picker choice wins. */
export function initialWidgetLang(knowledgeLocale:string|null|undefined):WidgetLang{
 try{
  const saved=localStorage.getItem('priyo:portal-lang')
  if(saved==='bn'||saved==='en')return saved
 }catch{/* storage unavailable */}
 if(knowledgeLocale)return widgetLangFromConfig(knowledgeLocale)
 return initialPortalLang()
}
export function saveWidgetLang(lang:WidgetLang){savePortalLang(lang)}

export const widgetStrings={
 en:{
  language:'Language',dismissGreeting:'Dismiss greeting',unread:'unread messages',
  minimise:'Minimise support',close:'Close support',allOptions:'All options',supportOptions:'Support options',
  previewExact:'Preview — this is exactly what visitors see. Actions that would create data are labelled.',
  previewUnpublished:'Preview only — the widget is not published, so visitors see nothing yet.',
  searchHelp:'Search help articles',howHelp:'How can we help?',
  chatHint:'Chat with our support team in real time.',
  ticketHint:'No account needed — our replies appear here.',
  knowledgeHint:'Search answers from the help centre.',
  beforeWrite:'Before you write',
  beforeWriteBody:'Include what happened, when it happened, and any reference number you have. Never share your password or one-time codes with anyone.',
  ticketsHere:'tickets here — open',toSeeReplies:'to see replies.',youHave:'You have',ticketWord:'ticket',ticketsWord:'tickets',
  previewChat:'Preview: live chat connects here for visitors when an agent is available; outside chat hours this shows the offline message and offers a ticket instead. No chat is started from the preview.',
  tryAgain:'Try again',poweredBy:'Powered by Priyo',preview:'Preview',
  yourTickets:'Your tickets',viewReplies:'View replies',loadingReplies:'Loading replies…',status:'Status',
  support:'Support',you:'You',checkReplies:'Check for replies',addMessage:'Add a message',sending:'Sending…',sendMessage:'Send message',
  createGuestInstead:'Create as guest instead',noAccount:'No account needed — tell us how to reach you and our replies appear here.',
  signedIn:'You are signed in.',createOnAccount:'Create the ticket on your account instead',
  previewTicket:'Preview: visitors submit this form without signing in. Submissions are off in the preview.',
  yourName:'Your name',email:'Email',subject:'Subject',message:'Message',
  attachments:'Attachments (optional, up to 3 files, 5 MB each)',
  createTicket:'Create ticket',createTicketPreview:'Create ticket (preview — submissions off)',
  enterDetails:'Enter your name, a valid email, a subject and a message so we can reply to you.',
  attachmentTooBig:'Each attachment must be at most 5 MB.',
  ticketCreated:'created. Our replies will appear here and in your email.',
  messageNotSent:'Your message was not sent.',
  search:'Search',searching:'Searching…',backResults:'Back to results',openingArticle:'Opening article…',
  openHelpCenter:'Open in Help Center',browseHelpCenter:'Browse the Help Center',
  noArticles:'No help articles match',tryDifferent:'Try different words',orCreateTicket:', or create a ticket and we will help directly',
  previewSearch:'Preview: visitors search the published help articles here. Search is off in the preview.',
  // VisitorChat
  checkingChat:'Checking live chat availability…',nameOptional:'Your name (optional)',
  emailOptional:'Email (optional, for a copy of our reply)',startChat:'Start chat',
  submitInstead:'Submit a request instead',browseArticles:'Browse help articles',joiningQueue:'Joining the queue…',
  youAre:'You are #',waitingAgent:'Waiting for an agent.',submitWhileWait:'Submit a request while you wait',
  leaveQueue:'Leave the queue',awayNow:'We’re away right now.',notAvailable:'We’re not available right now.',
  leaveMessage:'Leave a message and we’ll get back to you.',submitRequest:'Submit a request',
  chatEnded:'This chat has ended.',howWasChat:'How was this chat?',anythingAdd:'Anything to add? (optional)',
  sendRating:'Send rating',ratingRecorded:'Thank you — your rating has been recorded.',
  ratingFailed:'We could not save your rating. You can try again.',
  transcriptFailed:'The transcript could not be requested.',transcriptAlready:'The transcript was already requested.',
  transcriptEmailed:'The transcript will be emailed to you shortly.',requesting:'Requesting…',
  emailTranscript:'Email me a transcript',chatDisconnected:'Chat disconnected. Reconnect to check conversation history.',
  checkChatAgain:'Check chat again',supportTyping:'Support is typing…',yourMessage:'Your message',
  checkingFile:'Checking the file…',sendFile:'Send a file',enterHint:'Enter to send · Shift+Enter for a new line',
  checkHistory:'Check history',endChatConfirm:'End this chat? You can start a new one later.',
  keepChatting:'Keep chatting',endChat:'End chat',chatLong:'Chat with our support team — replies appear here in real time.',
  chattingAs:'Chatting as',inLine:'in line. An agent will be with you shortly.',
  startUnknown:'We could not confirm that the chat started. You can create a ticket while we are unavailable.',
  unconfirmed:'Your message is awaiting confirmation. Check history before sending it again.',
  sendPicture:'Send a picture, PDF or text file',transcriptEmail:'Email for the transcript',optional:' (optional)',
  good:'Good',okay:'Okay',bad:'Bad',chatMessages:'Chat messages',
 },
 bn:{
  language:'ভাষা',dismissGreeting:'শুভেচ্ছা বার্তা বন্ধ করুন',unread:'অপঠিত বার্তা',
  minimise:'সাপোর্ট ছোট করুন',close:'সাপোর্ট বন্ধ করুন',allOptions:'সব অপশন',supportOptions:'সাপোর্টের অপশন',
  previewExact:'প্রিভিউ — ভিজিটররা ঠিক এটাই দেখবেন। ডেটা তৈরি করবে এমন কাজগুলোতে লেবেল দেওয়া আছে।',
  previewUnpublished:'শুধু প্রিভিউ — উইজেটটি প্রকাশিত হয়নি, তাই ভিজিটররা এখনো কিছু দেখছেন না।',
  searchHelp:'সহায়তার লেখা খুঁজুন',howHelp:'কীভাবে সাহায্য করতে পারি?',
  chatHint:'আমাদের সাপোর্ট টিমের সঙ্গে সরাসরি চ্যাট করুন।',
  ticketHint:'অ্যাকাউন্ট লাগবে না — আমাদের উত্তর এখানেই দেখা যাবে।',
  knowledgeHint:'সহায়তা কেন্দ্র থেকে উত্তর খুঁজুন।',
  beforeWrite:'লেখার আগে',
  beforeWriteBody:'কী হয়েছে, কখন হয়েছে এবং আপনার কাছে থাকা রেফারেন্স নম্বর জানান। কাউকে আপনার পাসওয়ার্ড বা একবারের কোড দেবেন না।',
  ticketsHere:'টি টিকিট এখানে আছে — উত্তর দেখতে খুলুন',toSeeReplies:'',youHave:'আপনার',ticketWord:'টিকিট',ticketsWord:'টিকিট',
  previewChat:'প্রিভিউ: এজেন্ট থাকলে ভিজিটরদের লাইভ চ্যাট এখানে যুক্ত হয়; চ্যাটের সময়ের বাইরে অফলাইন বার্তা দেখায় এবং টিকিটের অপশন দেয়। প্রিভিউ থেকে কোনো চ্যাট শুরু হয় না।',
  tryAgain:'আবার চেষ্টা করুন',poweredBy:'প্রিয় দ্বারা পরিচালিত',preview:'প্রিভিউ',
  yourTickets:'আপনার টিকিট',viewReplies:'উত্তর দেখুন',loadingReplies:'উত্তর লোড হচ্ছে…',status:'অবস্থা',
  support:'সাপোর্ট',you:'আপনি',checkReplies:'উত্তর এসেছে কিনা দেখুন',addMessage:'বার্তা যোগ করুন',sending:'পাঠানো হচ্ছে…',sendMessage:'বার্তা পাঠান',
  createGuestInstead:'বরং অতিথি হিসেবে তৈরি করুন',noAccount:'অ্যাকাউন্ট লাগবে না — কীভাবে যোগাযোগ করব জানান, আমাদের উত্তর এখানেই দেখা যাবে।',
  signedIn:'আপনি সাইন-ইন করা আছেন।',createOnAccount:'বরং আপনার অ্যাকাউন্টে টিকিট তৈরি করুন',
  previewTicket:'প্রিভিউ: ভিজিটররা সাইন-ইন ছাড়াই এই ফর্ম পাঠান। প্রিভিউতে পাঠানো বন্ধ আছে।',
  yourName:'আপনার নাম',email:'ইমেইল',subject:'বিষয়',message:'বার্তা',
  attachments:'সংযুক্তি (ঐচ্ছিক, সর্বোচ্চ ৩টি ফাইল, প্রতিটি ৫ MB)',
  createTicket:'টিকিট তৈরি করুন',createTicketPreview:'টিকিট তৈরি করুন (প্রিভিউ — পাঠানো বন্ধ)',
  enterDetails:'আপনার নাম, সঠিক ইমেইল, বিষয় ও বার্তা দিন যাতে আমরা উত্তর দিতে পারি।',
  attachmentTooBig:'প্রতিটি সংযুক্তি সর্বোচ্চ ৫ MB হতে পারে।',
  ticketCreated:'তৈরি হয়েছে। আমাদের উত্তর এখানে এবং আপনার ইমেইলে দেখা যাবে।',
  messageNotSent:'আপনার বার্তা পাঠানো হয়নি।',
  search:'খুঁজুন',searching:'খোঁজা হচ্ছে…',backResults:'ফলাফলে ফিরুন',openingArticle:'লেখা খোলা হচ্ছে…',
  openHelpCenter:'সহায়তা কেন্দ্রে খুলুন',browseHelpCenter:'সহায়তা কেন্দ্র দেখুন',
  noArticles:'কোনো সহায়তার লেখা মিলছে না',tryDifferent:'অন্য শব্দ দিয়ে চেষ্টা করুন',orCreateTicket:', অথবা টিকিট তৈরি করুন, আমরা সরাসরি সাহায্য করব',
  previewSearch:'প্রিভিউ: ভিজিটররা এখানে প্রকাশিত সহায়তার লেখা খোঁজেন। প্রিভিউতে খোঁজা বন্ধ আছে।',
  checkingChat:'লাইভ চ্যাট পাওয়া যাচ্ছে কিনা দেখা হচ্ছে…',nameOptional:'আপনার নাম (ঐচ্ছিক)',
  emailOptional:'ইমেইল (ঐচ্ছিক, আমাদের উত্তরের কপির জন্য)',startChat:'চ্যাট শুরু করুন',
  submitInstead:'বরং অনুরোধ পাঠান',browseArticles:'সহায়তার লেখা দেখুন',joiningQueue:'সারিতে যোগ দেওয়া হচ্ছে…',
  youAre:'আপনি #',waitingAgent:'এজেন্টের জন্য অপেক্ষা করা হচ্ছে।',submitWhileWait:'অপেক্ষার সময় অনুরোধ পাঠান',
  leaveQueue:'সারি ছাড়ুন',awayNow:'আমরা এখন নেই।',notAvailable:'আমরা এখন পাওয়া যাচ্ছি না।',
  leaveMessage:'বার্তা রেখে যান, আমরা যোগাযোগ করব।',submitRequest:'অনুরোধ পাঠান',
  chatEnded:'এই চ্যাট শেষ হয়েছে।',howWasChat:'চ্যাটটি কেমন ছিল?',anythingAdd:'আর কিছু যোগ করবেন? (ঐচ্ছিক)',
  sendRating:'রেটিং পাঠান',ratingRecorded:'ধন্যবাদ — আপনার রেটিং সংরক্ষিত হয়েছে।',
  ratingFailed:'আপনার রেটিং সংরক্ষণ করা যায়নি। আবার চেষ্টা করুন।',
  transcriptFailed:'ট্রান্সক্রিপ্ট চাওয়া যায়নি।',transcriptAlready:'ট্রান্সক্রিপ্ট আগেই চাওয়া হয়েছে।',
  transcriptEmailed:'ট্রান্সক্রিপ্ট শীঘ্রই আপনার ইমেইলে পাঠানো হবে।',requesting:'চাওয়া হচ্ছে…',
  emailTranscript:'ট্রান্সক্রিপ্ট ইমেইল করুন',chatDisconnected:'চ্যাট বিচ্ছিন্ন হয়েছে। কথোপকথনের ইতিহাস দেখতে আবার যুক্ত হোন।',
  checkChatAgain:'চ্যাট আবার দেখুন',supportTyping:'সাপোর্ট লিখছেন…',yourMessage:'আপনার বার্তা',
  checkingFile:'ফাইল যাচাই হচ্ছে…',sendFile:'ফাইল পাঠান',enterHint:'পাঠাতে Enter · নতুন লাইনের জন্য Shift+Enter',
  checkHistory:'ইতিহাস দেখুন',endChatConfirm:'এই চ্যাট শেষ করবেন? পরে নতুন চ্যাট শুরু করতে পারবেন।',
  keepChatting:'চ্যাট চালিয়ে যান',endChat:'চ্যাট শেষ করুন',chatLong:'আমাদের সাপোর্ট টিমের সঙ্গে চ্যাট করুন — উত্তর এখানেই সরাসরি দেখা যাবে।',
  chattingAs:'চ্যাট করছেন',inLine:'নম্বরে আছেন। এজেন্ট শীঘ্রই আসবেন।',
  startUnknown:'চ্যাট শুরু হয়েছে কিনা নিশ্চিত করা যায়নি। আমরা না থাকলে টিকিট তৈরি করতে পারেন।',
  unconfirmed:'আপনার বার্তা নিশ্চিতকরণের অপেক্ষায় আছে। আবার পাঠানোর আগে ইতিহাস দেখুন।',
  sendPicture:'ছবি, PDF বা টেক্সট ফাইল পাঠান',transcriptEmail:'ট্রান্সক্রিপ্টের জন্য ইমেইল',optional:' (ঐচ্ছিক)',
  good:'ভালো',okay:'মোটামুটি',bad:'খারাপ',chatMessages:'চ্যাটের বার্তা',
 },
} as const
export type WidgetStrings=typeof widgetStrings.en
