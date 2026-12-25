# Meta Business Verification + App Review — قائمة خطوات

> **مسودة — مرجع تشغيلي (ليست وثيقة تعاقدية)**
> الهدف: تفعيل Meta Marketing API بصلاحيتي `ads_read` و`ads_management` بشكل رسمي ومعتمد.
> حتى اعتمادها: نعمل بصلاحيات حساب المطور التجريبي أو رفع تقارير CSV (المسار الأصلي المدعوم في `connectors/`).

## 0. المتطلبات المسبقة
- [ ] كيان قانوني أو مظلة حاضنة جاهزة (المرجع: `legal-entity-options.md`) — الـ verification يتطلب كيانًا له مستندات رسمية.
- [ ] Business Manager مُنشأ باسم الكيان، مع بريد/دومين رسمي (موقع المنتج المنشور من أول يوم يوفر الدومين).
- [ ] صفحة سياسة خصوصية منشورة على الموقع (المرجع: `privacy-policy.md`) — رابط حي مطلوب في كل خطوات الطلب.
- [ ] صفحة شروط استخدام منشورة (المرجع: `terms.md`).

## 1. Business Verification (توثيق النشاط التجاري)
1. Business Settings → Business Info → Start Verification.
2. المستندات: سجل تجاري (أو خطاب الحاضنة + سجلها في وضع المظلة)، وإثبات عنوان/هاتف مطابق.
3. تأكيد ملكية الدومين: meta-tag أو DNS TXT record على موقع المنتج.
4. توقيت متوقع: يوم إلى أسبوعين بعد اكتمال المستندات.

## 2. إنشاء التطبيق وطلب الصلاحيات
- App type: Business. المنتج المطلوب: **Marketing API**.
- الصلاحيات المطلوبة (بأقل قدر ممكن):
  - `ads_read`: قراءة أداء الحسابات الإعلانية التي منحنا العميل صلاحية الوصول لها.
  - `ads_management`: تنفيذ تغييرات الميزانية **فقط بعد موافقة العميل** (انظر العقد قسم 4).
- لا نطلب أي صلاحية بيانات مستخدمي فيسبوك — منتجنا لا يحتاجها أصلاً (يقلل رفض الـ review بشكل كبير).

## 3. Screencast (فيديو الشرح المطلوب في App Review)
خطة تصوير 60–120 ثانية، شاشة كاملة بدون تعليق صوتي غامض:
1. تسجيل دخول حساب مطوّر تجريبي مربوط بحساب إعلاني اختباري حقيقي نملكه.
2. رفع بيانات المتجر (CSV) عبر واجهتنا.
3. عرض خطة الأسبوع المولّدة (توزيع لكل ad set مع السبب).
4. **إظهار نقطة الموافقة بوضوح:** زر موافقة داخل الـ Console → ثم التغيير يظهر في Ads Manager للحساب الاختباري (تعديل ميزانية ad set واحد بنسبة ≤20%).
5. عرض صفحة سياسة الخصوصية والشروط على الموقع.
- كل سطر مكتوب بالفيديو بالإنجليزية البسيطة: "This is where the client approves every budget change before it is applied."

## 4. بيانات الـ Review
- Justification لكل صلاحية (نص جاهز):
  > "Our platform produces weekly budget allocation recommendations for COD e-commerce stores. `ads_read` is used to read campaign performance for the client's own ad accounts they explicitly grant access to. `ads_management` is used to apply a budget change ONLY after the client approves that specific change in our console (shown in the screencast). We never access user profile data."
- رابط سياسة الخصوصية + رابط الشروط + بريد تواصل رسمي.

## 5. بعد الاعتماد
- [ ] توثيق App ID والأسرار في إدارة الأسرار (env فقط — لا مفاتيح في الكود).
- [ ] تفعيل مسار API في `connectors/meta` مع fallback تلقائي لرفع CSV عند أي خطأ.
- [ ] تحديث `docs/risk-register.md` (حالة بند Meta verification → مغلق).
- [ ] تسجيل صفحة حماية واتساب الرسمية للقناة المعتمدة في العقود.

## 6. سيناريو الرفض (خطة بديلة)
- إعادة تقديم مع screencast أوضح (أغلب الرفض بسبب: فيديو لا يظهر الموافقة، أو policy URL غير متاح، أو بيانات كيان غير مكتملة).
- البيع والـ pilots يستمران طوال فترة الـ review عبر مسار CSV/Sheets الموجود أصلًا في المنتج — لا اعتماد تجاري على API.
