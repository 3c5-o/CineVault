# CineVault — Private Catalog & Cloudflare Pages API

## مكونات المشروع
- `scraper/sync.py`: سكربت موحد يسحب الأفلام والمسلسلات والمواسم والحلقات وروابط التشغيل، ويزيل أي أسماء أو إشارات للمصادر الأصلية، ويحفظ البيانات النظيفة داخل `public/data/`.
- `.github/workflows/sync-catalog.yml`: مهمة GitHub Actions لتحديث الكتالوج تلقائياً كل 6 ساعات أو يدوياً.
- `functions/api/[[route]].js`: نقاط API خاصة تعمل على Cloudflare Pages (`/api/stats`, `/api/items`, `/api/details`).
- `public/`: واجهة الويب اب الكاملة (بحث فوري، عداد الأفلام والمسلسلات، الأقسام، ومشغل فيديو مدمج).

## خطوات التشغيل
1. أنشئ مستودعاً خاصاً (**Private Repository**) على GitHub وارفع جميع هذه الملفات بداخله.
2. ادخل في المستودع إلى **Settings -> Actions -> General** وتأكد من تفعيل **Read and write permissions** ثم اضغط **Save**.
3. ادخل إلى تبويب **Actions -> Sync Media Catalog** واضغط **Run workflow** ليتم سحب وتخزين الكتالوج بالكامل داخل `public/data/`.
4. افتح **Cloudflare Dashboard -> Workers & Pages -> Create -> Pages -> Connect to Git**، اختر مستودعك الخاص:
   - **Build command:** اتركه فارغاً
   - **Build output directory:** `public`
5. بعد النشر ستحصل على رابط مشفر (`https://your-project.pages.dev`) يشغّل الواجهة والـ API الخاص بك معاً.
