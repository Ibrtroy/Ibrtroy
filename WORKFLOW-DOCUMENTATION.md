# 🌍 Happy Time OS - دليل الاستخدام الشامل

## نظام أتمتة التأشيرات والسفر الذكي للإمارات

---

## 📋 جدول المحتويات

1. [نظرة عامة](#نظرة-عامة)
2. [المتطلبات الأساسية](#المتطلبات-الأساسية)
3. [هيكل النظام](#هيكل-النظام)
4. [دليل الإعداد السريع](#دليل-الإعداد-السريع)
5. [شرح تفصيلي للنودز](#شرح-تفصيلي-للنودز)
6. [قوالب الرسائل](#قوالب-الرسائل)
7. [الأخطاء الشائعة وحلولها](#الأخطاء-الشائعة-وحلولها)
8. [فيديوهات تعليمية](#فيديوهات-تعليمية)

---

## 🎯 نظرة عامة

**Happy Time OS** هو نظام ذكي متكامل لأتمتة عمليات وكالات السفر والتأشيرات في الإمارات العربية المتحدة. يدعم النظام:

- ✅ **4 منصات تواصل**: Instagram, Facebook Messenger, Telegram, VAPI (Voice)
- ✅ **الذكاء الاصطناعي متعدد اللغات**: العربية، الإنجليزية، الهندية، الفلبينية
- ✅ **إدارة CRM كاملة**: تتبع العملاء، الحجوزات، المحادثات
- ✅ **نظام حجز مواعيد**: تكامل مع Google Calendar
- ✅ **رد صوتي ذكي**: نظام IVR كامل مع VAPI
- ✅ **قاعدة بيانات شاملة**: 29+ دولة، معلومات تأشيرات محدثة

---

## 📦 المتطلبات الأساسية

### 1. حسابات وAPI Keys مطلوبة

| الخدمة | الغرض | كيفية الحصول عليها |
|--------|--------|-------------------|
| **OpenAI API** | التصنيف الذكي والردود | [platform.openai.com](https://platform.openai.com) |
| **Google Sheets** | قاعدة البيانات والCRM | [console.cloud.google.com](https://console.cloud.google.com) |
| **Google Calendar** | نظام الحجوزات | نفس حساب Google Sheets |
| **Meta Developer** | Instagram & Facebook | [developers.facebook.com](https://developers.facebook.com) |
| **Telegram Bot** | رسائل Telegram | [@BotFather](https://t.me/botfather) |
| **VAPI** | المكالمات الصوتية | [vapi.ai](https://vapi.ai) |
| **ElevenLabs** | تحويل النص لصوت | [elevenlabs.io](https://elevenlabs.io) |

### 2. Google Sheets المطلوبة

أنشئ ملف Google Sheets واحد باسم **"Happy Time CRM 2025"** يحتوي على الأوراق التالية:

#### ورقة: Customers
```
| user_id | username | source | first_contact | nationality | language | status | phone | last_message | notes |
```

#### ورقة: VisaData
```
| nationality | destination | visa_type | price | processing_time | documents | validity | notes | requires_interview |
```

#### ورقة: Conversations
```
| timestamp | user_id | source | message_in | message_out | intent | confidence | nationality | destination |
```

#### ورقة: Bookings
```
| user_id | booking_time | calendar_event_id | meet_link | created_at | status | nationality | destination |
```

#### ورقة: Errors
```
| timestamp | workflow_name | node_name | error_message | error_stack | input_data |
```

### 3. متغيرات البيئة (Environment Variables)

أضف هذه المتغيرات في إعدادات n8n:

```bash
# Google Sheets
GOOGLE_SHEET_CRM_ID=your_sheet_id_here
GOOGLE_SHEET_VISA_DATA_ID=your_visa_sheet_id_here

# Social Media
INSTAGRAM_PAGE_ACCESS_TOKEN=your_instagram_token
FACEBOOK_PAGE_ACCESS_TOKEN=your_facebook_token

# AI Services
OPENAI_API_KEY=sk-your-openai-key
VAPI_API_KEY=your_vapi_key
VAPI_API_URL=https://api.vapi.ai

# Admin Notifications
ADMIN_TELEGRAM_CHAT_ID=your_admin_chat_id

# Error Handling
ERROR_HANDLER_WORKFLOW_ID=your_error_workflow_id
```

---

## 🏗️ هيكل النظام

### الطبقات الرئيسية

```
┌─────────────────────────────────────────────┐
│  1. طبقة استقبال المنصات (Ingestion Layer) │
│     • Instagram Webhook                     │
│     • Facebook Webhook                      │
│     • Telegram Trigger                      │
│     • VAPI Voice Webhook                    │
└─────────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────────┐
│  2. طبقة التطبيع (Normalization Layer)     │
│     • توحيد صيغة البيانات                  │
│     • استخراج user_id, message, source     │
└─────────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────────┐
│  3. طبقة الأمان (Guardrails Layer)         │
│     • فحص المحتوى الضار                    │
│     • كشف السبام                            │
│     • حماية البيانات الحساسة               │
└─────────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────────┐
│  4. طبقة الذكاء الاصطناعي (AI Layer)       │
│     • GPT-4o: التصنيف الأساسي              │
│     • Gemini: النسخة الاحتياطية            │
│     • Regex: الاستخراج البسيط              │
└─────────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────────┐
│  5. طبقة التوجيه (Routing Layer)           │
│     • visa_inquiry → محرك التأشيرات       │
│     • booking_request → محرك الحجز         │
│     • low_confidence → تحويل بشري          │
└─────────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────────┐
│  6. طبقة البيانات (Data Layer)             │
│     • Google Sheets CRM                     │
│     • Visa Database Lookup                  │
│     • Google Calendar Integration           │
└─────────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────────┐
│  7. طبقة الردود (Response Layer)           │
│     • بناء الرسالة حسب اللغة               │
│     • تنسيق حسب المنصة                     │
│     • إرسال الرد                            │
└─────────────────────────────────────────────┘
                    ↓
┌─────────────────────────────────────────────┐
│  8. طبقة التسجيل (Logging Layer)           │
│     • حفظ المحادثات                         │
│     • تتبع الأخطاء                          │
│     • إشعارات الإدارة                       │
└─────────────────────────────────────────────┘
```

---

## ⚡ دليل الإعداد السريع

### الخطوة 1: استيراد الـ Workflow

1. افتح n8n
2. اذهب إلى **Workflows** → **Import from File**
3. اختر ملف `happy-time-os-workflow.json`
4. اضغط **Import**

### الخطوة 2: إعداد Credentials

قم بإنشاء Credentials التالية:

#### 1. OpenAI Credentials
```
Name: OpenAI API
Type: OpenAI API
API Key: sk-your-key-here
```

#### 2. Google Sheets Credentials
```
Name: Google Sheets OAuth2
Type: Google Sheets OAuth2 API
[اتبع خطوات OAuth2]
```

#### 3. Telegram Credentials
```
Name: Telegram Bot API
Type: Telegram API
Access Token: your_bot_token_from_botfather
```

#### 4. ElevenLabs Credentials
```
Name: ElevenLabs API
Type: HTTP Header Auth
Header Name: xi-api-key
Header Value: your_elevenlabs_key
```

### الخطوة 3: تفعيل Webhooks

#### Instagram Webhook
1. اذهب إلى Meta Developer Console
2. **Your App** → **Webhooks**
3. أضف Callback URL: `https://your-n8n.com/webhook/instagram-dm`
4. فعّل اشتراك `messages`

#### Facebook Messenger Webhook
1. نفس الخطوات لكن Callback URL: `https://your-n8n.com/webhook/facebook-messenger`

#### Telegram
- لا يحتاج إعداد webhook (يستخدم Long Polling)

#### VAPI
1. اذهب إلى VAPI Dashboard
2. **Phone Numbers** → **Your Number** → **Server URL**
3. أضف: `https://your-n8n.com/webhook/vapi-voice`

### الخطوة 4: تشغيل الـ Workflow

1. اضغط **Save**
2. اضغط **Activate**
3. الحالة يجب أن تصبح **Active** (أخضر)

---

## 📚 شرح تفصيلي للنودز

### 1. Instagram DM Webhook

**النوع**: `n8n-nodes-base.webhook`

**الوظيفة**: استقبال رسائل Instagram الخاصة

**الإعدادات المهمة**:
```json
{
  "path": "instagram-dm",
  "responseMode": "onReceived",
  "options": {
    "rawBody": true
  }
}
```

**البيانات الواردة**:
```json
{
  "object": "instagram",
  "entry": [{
    "messaging": [{
      "sender": {"id": "user_instagram_id"},
      "message": {"text": "مرحباً"}
    }]
  }]
}
```

---

### 2. Normalize Input (Code Node)

**النوع**: `n8n-nodes-base.code`

**الوظيفة**: توحيد صيغة البيانات من جميع المنصات

**الكود الرئيسي**:
```javascript
const items = $input.all();
const normalized = [];

for (const item of items) {
  const data = item.json;
  let unified = {
    source: '',
    user_id: '',
    username: '',
    message_type: 'text',
    message: '',
    media_url: '',
    timestamp: new Date().toISOString(),
    raw_data: data
  };

  // منطق الكشف عن المنصة والتطبيع
  if (data.object === 'instagram') {
    unified.source = 'instagram';
    unified.user_id = data.entry?.[0]?.messaging?.[0]?.sender?.id || '';
    unified.message = data.entry?.[0]?.messaging?.[0]?.message?.text || '';
  }
  // ... المزيد من المنصات

  normalized.push({ json: unified });
}

return normalized;
```

---

### 3. NLP Classification (GPT-4o)

**النوع**: `@n8n/n8n-nodes-langchain.lmChatOpenAi`

**الوظيفة**: تصنيف نية المستخدم واستخراج البيانات

**الـ Prompt المستخدم**:
```
أنت محلل نوايا للرسائل. حلل الرسالة التالية واستخرج:
- intent (visa_inquiry, travel_inquiry, booking_request, general_question, spam, competitor_comment)
- language (ar, en, hi, fil)
- nationality (إن وجدت)
- destination (إن وجدت)
- confidence (0-1)

الرسالة: {{ $json.message }}

أرجع JSON فقط بهذا الشكل:
{
  "intent": "visa_inquiry",
  "language": "ar",
  "nationality": "مصر",
  "destination": "الإمارات",
  "visa_type": "سياحية",
  "confidence": 0.95
}
```

**الإخراج المتوقع**:
```json
{
  "intent": "visa_inquiry",
  "language": "ar",
  "nationality": "مصر",
  "destination": "الإمارات",
  "visa_type": "سياحية",
  "confidence": 0.95
}
```

---

### 4. Visa Data Lookup (Google Sheets)

**النوع**: `n8n-nodes-base.googleSheets`

**الوظيفة**: البحث عن معلومات التأشيرة

**الإعدادات**:
```json
{
  "operation": "read",
  "documentId": "{{ $env.GOOGLE_SHEET_VISA_DATA_ID }}",
  "sheetName": "VisaData",
  "filtersUI": {
    "values": [
      {
        "lookupColumn": "nationality",
        "lookupValue": "={{ $json.nationality }}"
      },
      {
        "lookupColumn": "destination",
        "lookupValue": "={{ $json.destination }}"
      }
    ]
  }
}
```

---

### 5. Build Visa Response (Code Node)

**الوظيفة**: بناء رسالة معلومات التأشيرة

**القالب العربي**:
```javascript
const message = `مرحباً! 👋

بخصوص تأشيرة ${destination} لحملة الجنسية ${nationality}:

💰 السعر: ${visa.price} درهم
⏱ مدة الاستخراج: ${visa.processing_time}
📄 المستندات المطلوبة:
${visa.documents}

✅ الصلاحية: ${visa.validity}

ℹ️ ${visa.notes || ''}

💳 خدمة الدفع بالتقسيط متاحة عبر تابي وتمارا

للحجز أو الاستفسار، أرسل "حجز" أو تواصل معنا مباشرة.`;
```

---

### 6. Platform Router (Switch Node)

**الوظيفة**: توجيه الرد إلى المنصة الصحيحة

**الشروط**:
```json
{
  "rules": {
    "values": [
      {
        "conditions": [{
          "leftValue": "={{ $('Normalize Input').item.json.source }}",
          "rightValue": "instagram",
          "operator": "equals"
        }],
        "outputKey": "instagram"
      },
      {
        "conditions": [{
          "leftValue": "={{ $('Normalize Input').item.json.source }}",
          "rightValue": "facebook",
          "operator": "equals"
        }],
        "outputKey": "facebook"
      }
      // ... باقي المنصات
    ]
  }
}
```

---

### 7. Calendar Integration

#### Check Calendar Availability
```javascript
// العثور على المواعيد المتاحة
const events = $input.all().map(item => item.json);
const workingHours = { start: 9, end: 18 };

// توليد 7 أيام من المواعيد المتاحة
const availableSlots = [];
for (let day = 0; day < 7; day++) {
  const date = new Date();
  date.setDate(date.getDate() + day);

  // تخطي يوم الجمعة (عطلة الإمارات)
  if (date.getDay() === 5) continue;

  for (let hour = workingHours.start; hour < workingHours.end; hour++) {
    // فحص إذا كان الوقت متاح
    // ...
  }
}
```

---

## 📝 قوالب الرسائل

### قالب استقبال عام (عربي)
```
مرحباً بك في Happy Time Travel! 🌍
نحن متخصصون في خدمات التأشيرات والسفر

كيف يمكننا مساعدتك اليوم؟
• معلومات عن التأشيرات 🛂
• حجز موعد استشارة 📅
• أسعار التأشيرات 💰
• متطلبات السفر ✈️
```

### قالب معلومات تأشيرة (عربي)
```
📋 معلومات تأشيرة ${destination}

الجنسية: ${nationality}
النوع: ${visa_type}

💰 التكلفة: ${price} درهم
⏱ المدة: ${processing_time}
📄 المستندات: ${documents}
✅ الصلاحية: ${validity}

💳 الدفع بالتقسيط متاح عبر تابي وتمارا

للحجز، أرسل "حجز" 📲
```

### قالب تأكيد حجز (عربي)
```
✅ تم تأكيد حجزك!

📅 الموعد: ${booking_date}
🕐 الوقت: ${booking_time}
📍 ${meeting_type}

🔗 رابط الاجتماع:
${meet_link}

سيصلك تذكير قبل الموعد بـ24 ساعة

شكراً لثقتك في Happy Time Travel
```

---

## ❗ الأخطاء الشائعة وحلولها

### 1. خطأ: "Webhook validation failed"

**السبب**: Meta لا تستطيع التحقق من الـ webhook

**الحل**:
1. تأكد من أن n8n يعمل على HTTPS
2. تحقق من صحة verify_token
3. تأكد من أن الـ webhook يرد بـ HTTP 200

### 2. خطأ: "Google Sheets authentication failed"

**السبب**: انتهاء صلاحية OAuth Token

**الحل**:
1. اذهب إلى Credentials في n8n
2. أعد تفعيل Google Sheets OAuth2
3. امنح الأذونات المطلوبة

### 3. خطأ: "OpenAI rate limit exceeded"

**السبب**: تجاوز حد الطلبات

**الحل**:
1. أضف retry logic
2. استخدم Gemini كـ fallback
3. قلل عدد الطلبات المتزامنة

### 4. رسائل لا تصل إلى العملاء

**السبب المحتمل**: خطأ في Platform Router

**الحل**:
1. تحقق من أن `source` يتم ضبطه بشكل صحيح في Normalize
2. راجع شروط Switch Node
3. تحقق من صحة access tokens

---

## 🎥 فيديوهات تعليمية

### قنوات يوتيوب موصى بها

1. **n8n Official Channel**
   - [n8n Beginner Course](https://www.youtube.com/c/n8n-io)
   - كورس كامل للمبتدئين

2. **Instagram Automation Tutorials**
   - [Step-by-Step Instagram Access Token](https://community.n8n.io/t/step-by-step-guide-how-to-post-to-instagram-via-n8n-automations/61665)
   - شرح تفصيلي لإعداد Instagram

3. **AI Chatbot Building**
   - [How to Make an AI Chatbot with n8n](https://blog.n8n.io/how-to-make-ai-chatbot/)
   - دليل شامل لبناء شات بوت ذكي

### موارد تعليمية إضافية

| الموضوع | الرابط | الوصف |
|---------|--------|--------|
| n8n Basics | [docs.n8n.io/learning-path](https://docs.n8n.io/learning-path/) | مسار تعليمي متكامل |
| Google Sheets Integration | [n8n.io/integrations/google-sheets](https://n8n.io/integrations/google-sheets/) | دليل تكامل Google Sheets |
| VAPI Integration | [vapi.ai/library](https://vapi.ai/library/how-to-connect-vapi-to-n8n-ai-agents-in-9-minutes) | ربط VAPI مع n8n |
| AI Agents Guide | [docs.n8n.io/advanced-ai](https://docs.n8n.io/advanced-ai/) | بناء AI Agents |

---

## 📊 قوالب n8n الجاهزة

### قوالب رسمية من n8n.io

1. **[Instagram DM Automation](https://n8n.io/workflows/2718)** (Workflow #2718)
   - ManyChat + OpenAI integration
   - جاهز للاستيراد

2. **[Complete Booking System](https://n8n.io/workflows/8635)** (Workflow #8635)
   - Google Calendar integration
   - Business hours validation

3. **[Voice AI Receptionist](https://n8n.io/workflows/3427)** (Workflow #3427)
   - VAPI + Google Calendar
   - IVR system

4. **[Telegram AI Chatbot](https://n8n.io/workflows/1934)** (Workflow #1934)
   - GPT integration
   - Memory management

### GitHub Repositories

1. **[awesome-n8n-templates](https://github.com/enescingoz/awesome-n8n-templates)**
   - 200+ قالب جاهز
   - تصنيف حسب الوظيفة

2. **[n8n-workflow-templates](https://github.com/Danitilahun/n8n-workflow-templates)**
   - 2,053 workflow
   - نظام بحث سريع

3. **[n8n-free-templates](https://github.com/wassupjay/n8n-free-templates)**
   - AI stack integration
   - Vector DBs & LLMs

---

## 🔧 صيانة وتحديث النظام

### مهام يومية
- ✅ مراقبة سجل الأخطاء (Errors sheet)
- ✅ مراجعة المحادثات غير المكتملة
- ✅ تحديث قاعدة بيانات التأشيرات

### مهام أسبوعية
- ✅ تحليل أداء الـ AI (confidence scores)
- ✅ مراجعة feedback من العملاء
- ✅ تحديث قوالب الردود

### مهام شهرية
- ✅ تدقيق معلومات التأشيرات
- ✅ مراجعة access tokens
- ✅ تحسين prompts للـ AI

---

## 📞 الدعم والمساعدة

### مصادر الدعم الرسمية

- **n8n Community Forum**: [community.n8n.io](https://community.n8n.io)
- **n8n Documentation**: [docs.n8n.io](https://docs.n8n.io)
- **Discord Server**: [n8n Discord](https://discord.gg/n8n)

### للإبلاغ عن مشاكل

1. افتح issue في GitHub repository
2. قدم وصف تفصيلي للمشكلة
3. أرفق screenshots إن أمكن

---

## 📄 الترخيص والملكية

هذا النظام مفتوح المصدر للاستخدام التجاري والشخصي.

**الشروط**:
- ✅ يمكن التعديل والتطوير
- ✅ يمكن الاستخدام التجاري
- ✅ يُرجى ذكر المصدر الأصلي

---

## 🎯 الخطوات القادمة

بعد إتمام الإعداد:

1. **اختبر النظام بالكامل**
   - أرسل رسائل تجريبية من كل منصة
   - تحقق من الردود
   - راجع السجلات

2. **قم بتدريب الفريق**
   - علّم الموظفين كيفية متابعة الـ CRM
   - اشرح نظام الحجوزات
   - وضّح كيفية التعامل مع الأخطاء

3. **راقب وحسّن**
   - راقب معدلات الرد
   - حلل feedback العملاء
   - حسّن الـ prompts بناءً على النتائج

---

**تم إعداد هذا الدليل بواسطة**: Happy Time OS Development Team
**آخر تحديث**: ديسمبر 2025
**الإصدار**: v2025.1

---
