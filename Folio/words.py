# SPDX-License-Identifier: AGPL-3.0-or-later
import re
from vocabulary import interface
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

languages = {"en": "English", "uz": "O‘zbekcha", "ru": "Русский"}
lookup = {}


def choose(lang):
    lookup.clear()
    if lang not in languages:
        lang = "en"
    QApplication.setLayoutDirection(Qt.LeftToRight)
    if lang == "en":
        return
    for row in lexicon.strip().splitlines():
        if row:
            parts = row.split("|")
            lookup[parts[0]] = parts[list(languages).index(lang)]


def tr(text):
    if not lookup or not isinstance(text, str):
        return text
    if text in lookup:
        return lookup[text]
    if text.endswith("…"):
        return lookup.get(text[:-1], text[:-1]) + "…"
    m = re.fullmatch(r"Enter page numbers from 1 to (\d+)\.", text)
    if m:
        return tr("Enter page numbers from 1 to {n}.").format(n=m[1])
    m = re.fullmatch(r"Write the range as (\d+)-(\d+)\.", text)
    if m:
        return tr("Write the range as {a}-{b}.").format(a=m[1], b=m[2])
    return text


lexicon = """
File|Fayl|Файл
Edit|Tahrir|Правка
View|Ko‘rinish|Вид
Tools|Vositalar|Инструменты
Print|Chop etish|Печать
Workspace|Ish maydoni|Рабочая область
Settings|Sozlamalar|Настройки
Help|Yordam|Справка
Open files|Fayllarni ochish|Открыть файлы
Reopen closed tab|Yopilgan varaqni qayta ochish|Вернуть закрытую вкладку
New PDF|Yangi PDF|Создать PDF
Scan from device|Qurilmadan skanerlash|Сканировать с устройства
Scan and OCR|Skanerlash va OCR|Сканирование и OCR
Open recent|Oxirgi fayllar|Недавние файлы
Open containing folder|Fayl jildini ochish|Открыть папку файла
Close tab|Varaqni yopish|Закрыть вкладку
Save|Saqlash|Сохранить
Save as|Boshqa nomda saqlash|Сохранить как
Export as|Eksport qilish|Экспортировать как
Exit|Chiqish|Выйти
Close window|Oynani yopish|Закрыть окно
Edit PDF|PDF tahriri|Изменить PDF
Paste image or text|Rasm yoki matn joylash|Вставить текст или изображение
Select text|Matnni tanlash|Выделить текст
Undo|Bekor qilish|Отменить
Redo|Qaytarish|Повторить
Copy selected text|Tanlangan matnni nusxalash|Копировать выделенный текст
Copy selection|Tanlovni nusxalash|Копировать выделение
Copy page text|Sahifa matnini nusxalash|Копировать текст страницы
Find|Topish|Найти
Edit text|Matn tahriri|Изменить текст
Add text|Matn qo‘shish|Добавить текст
Add comment|Izoh qo‘shish|Добавить комментарий
Next match|Keyingi natija|Следующее совпадение
Previous match|Oldingi natija|Предыдущее совпадение
Home|Bosh sahifa|Главная
Zoom in|Kattalashtirish|Увеличить
Zoom out|Kichraytirish|Уменьшить
Fit page|To‘liq sahifa|По размеру страницы
Fit width|Eni bo‘yicha|По ширине
Actual size|Asl o‘lcham|Исходный размер
Split view|Ikki oynacha|Две области
Document details|Hujjat tafsilotlari|Сведения о документе
Reset panel widths|Panel enlarini tiklash|Сбросить ширину панелей
Focus mode|Diqqat rejimi|Режим чтения
Invert pages|Ranglarni teskarilash|Инвертировать цвета
Read page aloud|Ovoz chiqarib o‘qish|Прочитать страницу вслух
Stop reading|O‘qishni to‘xtatish|Остановить чтение
Pin or hide toolbar|Panelni mahkamlash yoki yashirish|Закрепить или скрыть панель
Next tab|Keyingi varaq|Следующая вкладка
Quick toolbar|Tezkor panel|Панель быстрого доступа
Left|Chapda|Слева
Right|O‘ngda|Справа
Floating|Erkin|Плавающая
Top|Yuqorida|Сверху
Bottom|Pastda|Снизу
Minimize or expand|Yig‘ish yoki yoyish|Свернуть или развернуть
Customize tools|Vositalarni sozlash|Настроить инструменты
Pages|Sahifalar|Страницы
Bookmarks|Xatcho‘plar|Закладки
Comments|Izohlar|Комментарии
Search|Qidirish|Поиск
Find a tool|Vosita izlash|Найти инструмент
Customize quick tools|Tezkor vositalarni sozlash|Быстрые инструменты
Read|O‘qish|Чтение
Select and fill|Tanlash va to‘ldirish|Выбрать и заполнить
Pan page|Sahifani surish|Переместить вид
Move text or image|Matn yoki rasmni surish|Переместить текст или рисунок
Add image|Rasm qo‘shish|Добавить изображение
Resize image|Rasm o‘lchami|Размер изображения
Add stamp|Shtamp qo‘yish|Поставить штамп
Watermark|Suv belgisi|Водяной знак
Page numbers|Sahifa raqamlari|Номера страниц
Header or footer|Kolontitul|Колонтитулы
Bates numbering|Beyts raqamlari|Нумерация Бейтса
Comment|Izoh|Комментарий
Highlight|Ajratib belgilash|Выделить цветом
Draw|Chizish|Рисовать
Freehand highlighter|Erkin marker|Маркер от руки
Erase markup|Belgini o‘chirish|Стереть пометки
Triangle|Uchburchak|Треугольник
Underline|Tagiga chizish|Подчеркнуть
Strikeout|Ustidan chizish|Зачеркнуть
Line|Chiziq|Линия
Arrow|Strelka|Стрелка
Ellipse|Ellips|Эллипс
Rectangle|To‘rtburchak|Прямоугольник
Organize|Tartiblash|Упорядочить
Organize pages|Sahifalarni tartiblash|Упорядочить страницы
Combine files|Birlashtirish|Объединить файлы
Resize pages|Sahifa o‘lchamlari|Размер страниц
Crop page|Sahifani kesish|Обрезать страницу
Rotate pages|Sahifani burish|Повернуть страницы
Insert blank page|Bo‘sh sahifa qo‘shish|Вставить пустую страницу
Move page|Sahifani ko‘chirish|Переместить страницу
Duplicate page|Sahifani nusxalash|Дублировать страницу
Delete pages|Sahifalarni o‘chirish|Удалить страницы
Extract pages|Sahifalarni ajratish|Извлечь страницы
Split into files|Fayllarga ajratish|Разделить на файлы
Fill and sign|To‘ldirish va imzolash|Заполнить и подписать
Draw signature|Imzo chizish|Нарисовать подпись
Sign with certificate|Sertifikat bilan imzolash|Подписать сертификатом
Detect form fields|Shakl maydonlarini topish|Найти поля формы
New text field|Yangi matn maydoni|Новое текстовое поле
New checkbox|Yangi belgi katagi|Новый флажок
Flatten form and notes|Shakl va izohlarni birlashtirish|Объединить форму и заметки со страницей
Process|Ishlov berish|Обработка
Compare files|Fayllarni solishtirish|Сравнить файлы
Protect PDF|PDF himoyasi|Защитить PDF
Redact area|Hududni yashirish|Удалить область
Find and redact|Topish va yashirish|Найти и удалить
Image-only PDF|Rasmli PDF|PDF из изображений
Compress PDF|PDF siqish|Сжать PDF
Properties|Xususiyatlar|Свойства
Print document|Hujjatni chop etish|Печать документа
Page size|Sahifa o‘lchami|Размер страницы
Appearance and preferences|Ko‘rinish va sozlamalar|Оформление и параметры
Clear recent files|Oxirgi fayllar ro‘yxatini tozalash|Очистить список недавних
Open practice PDF|Namuna PDF ochish|Открыть пример PDF
User guide|Qo‘llanma|Руководство
About Filer|Filer haqida|О Filer
Install Filer on this PC|Filer’ni ushbu kompyuterga o‘rnatish|Установить Filer на этот ПК
Documents|Hujjatlar|Документы
Merge into one PDF|Bitta PDF yaratish|Создать единый PDF
Read two PDFs|Ikki PDF o‘qish|Читать два PDF
Convert|O‘girish|Преобразовать
Export to Office or images|Office yoki rasmga o‘girish|В Office или изображение
Make text searchable|Matnni qidirish imkoniyati|Распознать текст
Recent files|Oxirgi fayllar|Недавние файлы
Clear list|Ro‘yxatni tozalash|Очистить список
Drop a PDF here or open a file to see it in this list.|PDF faylni bu yerga tashlang yoki uni oching.|Перетащите сюда PDF или откройте файл.
Open the practice PDF|Namuna PDF ochish|Открыть пример PDF
Appearance|Ko‘rinish|Оформление
Favorites|Saralangan|Избранное
Favorite tools|Sevimli vositalar|Избранные инструменты
Pin folder|Jildni biriktirish|Закрепить папку
Pin tools or a folder to see its newest PDFs here.|Tezkor vosita yoki eng yangi PDF fayllari ko‘rinadigan jildni biriktiring.|Закрепите инструменты или папку с новыми PDF.
Refresh|Yangilash|Обновить
Unpin folder|Jildni ajratish|Открепить папку
Folder unavailable|Jild mavjud emas|Папка недоступна
No PDF files|PDF fayllar yo‘q|Нет PDF-файлов
Loading…|Yuklanmoqda…|Загрузка…
Language|Til|Язык
Tab bar|Varaqlar paneli|Панель вкладок
Side by side|Yonma-yon|Рядом
Stacked|Ustma-ust|Друг над другом
Tools and pages|Vositalar va sahifalar|Инструменты и страницы
Page and zoom|Sahifa va masshtab|Страница и масштаб
Group related tools|O‘xshash vositalarni guruhlash|Группировать похожие инструменты
Minimize to system tray|Tizim trayiga yig‘ish|Сворачивать в область уведомлений
Keyboard shortcuts|Tezkor tugmalar|Сочетания клавиш
Right-click menu|O‘ng tugma menyusi|Контекстное меню
Command|Buyruq|Команда
Shortcut|Tugmalar|Сочетание
Menu|Menyu|Меню
Apply|Qo‘llash|Применить
Cancel|Bekor qilish|Отмена
Reset|Tiklash|Сбросить
Group|Guruh|Группа
Check to pin a tool. Drag rows to change the order.|Vositalarni belgilang. Tartibni o‘zgartirish uchun satrni suring.|Отметьте инструменты и перетащите строки для сортировки.
Two views of this PDF|Shu PDFni ikki oynachada ochish|Два вида этого PDF
Close split view|Ikkinchi oynachani yopish|Закрыть вторую область
Pin tab|Varaqni biriktirish|Закрепить вкладку
Unpin tab|Varaqni ajratish|Открепить вкладку
Tab group|Varaqlar guruhi|Группа вкладок
Group name|Guruh nomi|Название группы
New group|Yangi guruh|Новая группа
Remove from group|Guruhdan chiqarish|Исключить из группы
Open beside current PDF|Joriy PDF yonida ochish|Открыть рядом с текущим PDF
Move to new window|Yangi oynaga ko‘chirish|Переместить в новое окно
Move to|Ko‘chirish|Переместить в
Close other tabs|Boshqa varaqlarni yopish|Закрыть другие вкладки
Close tabs to the right|O‘ngdagi varaqlarni yopish|Закрыть вкладки справа
Close group|Guruhni yopish|Закрыть группу
Show Filer|Filer’ni ko‘rsatish|Показать Filer
Finish the current task before moving this tab.|Varaqni ko‘chirishdan oldin vazifani yakunlang.|Сначала завершите текущую задачу.
Use a modifier key or a function key.|Ctrl, Alt yoki funksional tugmadan foydalaning.|Используйте модификатор или функциональную клавишу.
Find in document|Hujjatdan izlash|Найти в документе
Appearance and settings|Ko‘rinish va sozlamalar|Оформление и настройки
Preview changes in your workspace as you choose.|O‘zgarishlarni darhol ko‘ring.|Изменения сразу видны в рабочей области.
Layout|Joylashuv|Расположение
Accent|Asosiy rang|Акцент
Interface text|Matn o‘lchami|Размер текста
Toolbar width|Panel eni|Ширина панели
Left panel|Chap panel|Левая панель
Right panel|O‘ng panel|Правая панель
Keep the toolbar visible|Vositalar panelini ko‘rsatish|Показывать панель инструментов
Remember recent file paths|Oxirgi fayllar yo‘lini saqlash|Запоминать недавние файлы
Reopen saved tabs where I left off|Varaqlarni avvalgi joyidan ochish|Восстанавливать вкладки и место чтения
Default zoom|Standart masshtab|Масштаб по умолчанию
Save settings|Sozlamalarni saqlash|Сохранить настройки
Document|Hujjat|Документ
Current page|Joriy sahifa|Текущая страница
Quick actions|Tezkor amallar|Быстрые действия
Quick tools|Tezkor vositalar|Быстрые инструменты
Show in folder|Jildda ko‘rsatish|Показать в папке
Previous page|Oldingi sahifa|Предыдущая страница
Next page|Keyingi sahifa|Следующая страница
Sync|Sinxron|Связать
Open a PDF here|PDFni shu yerda ochish|Открыть PDF здесь
Swap sides|Joyini almashtirish|Поменять местами
All tools|Barcha vositalar|Все инструменты
Page thumbnails|Sahifa eskizlari|Миниатюры
Show toolbar|Panelni ko‘rsatish|Показать панель
Hide toolbar|Panelni yashirish|Скрыть панель
Toolbar position|Panel joylashuvi|Положение панели
More quick tools|Boshqa vositalar|Другие инструменты
Invert page colors|Sahifa ranglarini teskarilash|Инвертировать цвета страниц
Close panel|Panelni yopish|Закрыть панель
Certificate|Sertifikat|Сертификат
Text field|Matn maydoni|Текстовое поле
Checkbox|Belgi katagi|Флажок
Flatten fields|Maydonlarni birlashtirish|Объединить поля
Sign|Imzo|Подпись
New bookmark|Yangi xatcho‘p|Новая закладка
Unsaved changes|Saqlanmagan o‘zgarishlar|Несохранённые изменения
Save changes to|O‘zgarishlar saqlansinmi|Сохранить изменения в
Don't save|Saqlamaslik|Не сохранять
Save as a new file, discard the changes or cancel to continue editing.|Yangi faylga saqlang, o‘zgarishlarni o‘chiring yoki tahrirni davom ettirish uchun bekor qiling.|Сохраните новый файл, отбросьте изменения или нажмите «Отмена», чтобы продолжить работу.
Drag to select text or click a form field|Matnni tanlang yoki shakl maydonini bosing|Выделите текст или щёлкните поле формы
Drag to move the page|Sahifani sudrab suring|Перетащите страницу
Click on the page to write|Yozish uchun sahifani bosing|Нажмите на страницу для ввода
Draw on the page|Sahifaga chizing|Рисуйте на странице
Drag a box on the page|Maydonni belgilang|Выделите область на странице
Browse tools|Vositalarni ko‘rish|Обзор инструментов
Close|Yopish|Закрыть
No recent files|Oxirgi fayllar yo‘q|Нет недавних файлов
Click a page to edit its document|Tahrirlash uchun sahifani bosing|Нажмите на страницу для правки
Searchable PDF with transcript|Qidiriladigan PDF va matn nusxasi|PDF с поиском и текстовой копией
Batch processing|Fayllarga guruhlab ishlov berish|Пакетная обработка
Open a restricted image copy|Cheklangan rasmli nusxani ochish|Открыть копию в виде изображений
Replace pages|Sahifalarni almashtirish|Заменить страницы
Create QR separator sheets|QR kodli ajratkichlar yaratish|Создать разделители с QR-кодами
Split at bookmarks, size or QR sheets|Xatcho‘p, hajm yoki QR bo‘yicha bo‘lish|Разделить по закладкам, размеру или QR
Divide book spreads and grids|Yoyilma va kataklarni ajratish|Разделить развороты и сетки
Review blank pages|Bo‘sh sahifalarni tekshirish|Проверить пустые страницы
Duplex order and orientation filter|Ikki tomonli tartib va yo‘nalish|Двусторонний порядок и ориентация
Merge with chapter bookmarks|Bob xatcho‘plari bilan birlashtirish|Объединить с закладками глав
Page boxes and print boundaries|Sahifa va bosma chegaralari|Границы страниц и печати
Overlay PDF or add an artwork layer|PDF yoki tasvir qatlamini qo‘shish|Наложить PDF или графический слой
Join pages into a long sheet|Sahifalarni uzun varaqqa birlashtirish|Соединить страницы в длинный лист
Create a PDF portfolio|PDF portfeli yaratish|Создать портфолио PDF
Attachment browser|Biriktirilgan fayllar|Вложения
Suggest outline from tags and text styles|Teg va uslublardan mundarija tuzish|План по тегам и стилям текста
Numbering sections|Bo‘limlarni raqamlash|Нумерация разделов
Advanced search|Kengaytirilgan qidiruv|Расширенный поиск
Search a PDF folder|Jilddagi PDF fayllardan izlash|Поиск в папке PDF
Document statistics and fonts|Hujjat statistikasi va shriftlar|Статистика документа и шрифты
Inspect hidden data and scripts|Yashirin ma’lumot va skriptlar|Скрытые данные и сценарии
Review and apply redactions|Maxfiy ma’lumotni tekshirish va o‘chirish|Проверить и применить изъятия
Recheck a redacted copy|Tozalangan nusxani qayta tekshirish|Перепроверить копию после изъятия
Prepare a clean sharing copy|Ulashish uchun nusxani tozalash|Очистить копию для отправки
Passwords and permissions|Parollar va ruxsatlar|Пароли и разрешения
Repair a damaged PDF|Buzilgan PDF faylni tiklash|Восстановить повреждённый PDF
Selective optimization|Tanlab ixchamlash|Выборочная оптимизация
Compare content and structure|Mazmun va tuzilmani taqqoslash|Сравнить содержимое и структуру
PDF revision history|PDF o‘zgarishlari tarixi|История правок PDF
Add media or a 3D model|Media yoki 3D model qo‘shish|Добавить медиа или 3D-модель
Browse embedded media|Ichki mediafayllar|Встроенные медиафайлы
3D views and model comments|3D ko‘rinishlar va izohlar|Ракурсы 3D и комментарии
Find and replace with preview|Topish va ko‘rib almashtirish|Поиск и замена с предпросмотром
Reflow a text block|Matn blokini qayta joylash|Перекомпоновать текстовый блок
Edit embedded images|Ichki rasmlarni tahrirlash|Изменить встроенные изображения
Select and arrange page objects|Sahifa obyektlarini tanlash va joylash|Выделить и расположить объекты
Create or edit a table|Jadval yaratish yoki tahrirlash|Создать или изменить таблицу
Links and destinations|Havolalar va manzillar|Ссылки и переходы
Backgrounds and repeating elements|Fon va takroriy elementlar|Фон и повторяющиеся элементы
Manage artwork layers|Tasvir qatlamlarini boshqarish|Управление графическими слоями
Group text or split into editable lines|Matnni guruhlash yoki satrlarga bo‘lish|Сгруппировать текст или разделить на строки
Personal review dictionary|Shaxsiy imlo lug‘ati|Личный словарь проверки орфографии
Review discussions|Izohlar va muhokamalar|Обсуждение правок
Illustrated comment summary|Rasmli izohlar hisoboti|Сводка комментариев с иллюстрациями
Exchange FDF and XFDF annotations|FDF va XFDF izohlarini almashish|Обмен пометками FDF и XFDF
Proofreading and shapes|Musahhih belgilari va shakllar|Корректура и фигуры
Dynamic stamps and form marks|Dinamik muhrlar va belgilar|Динамические штампы и отметки
Calibrated measurements|Masshtab bo‘yicha o‘lchash|Измерения с калибровкой
Prepare a form for distribution|Shaklni tarqatishga tayyorlash|Подготовить форму к рассылке
Field browser and layout|Maydonlar va joylashuv|Поля и их расположение
Add fields, choices and grids|Maydon, tanlov va kataklar qo‘shish|Добавить поля, варианты и сетки
Assign a PDF action|PDF amalini belgilash|Назначить действие PDF
Field calculations and validation|Maydon hisoblari va tekshiruvlar|Расчёт и проверка полей
Manage local form rules|Shaklning mahalliy qoidalari|Локальные правила формы
Import and export form data|Shakl ma’lumotlarini olish va chiqarish|Импорт и экспорт данных формы
QR code from form values|Javoblardan QR kod yaratish|QR-код из данных формы
Remember form entries|Shakl javoblarini eslab qolish|Запомнить ответы формы
Inspect or convert XFA fields|XFA maydonlarini tekshirish yoki o‘girish|Проверить или преобразовать XFA
Saved signatures and initials|Saqlangan imzo va bosh harflar|Сохранённые подписи и инициалы
Signing identities and trust|Imzolash sertifikatlari va ishonch|Сертификаты подписи и доверие
Sign or certify a PDF|PDF faylni imzolash yoki tasdiqlash|Подписать или заверить PDF
Check PDF signatures|PDF imzolarini tekshirish|Проверить подписи PDF
Encrypt for certificate recipients|Sertifikat egalari uchun shifrlash|Зашифровать для владельцев сертификатов
Review OCR and recognize a region|OCR natijasini tekshirish va sohani tanish|Проверка OCR и распознавание области
Languages and personal dictionary|Tillar va shaxsiy lug‘at|Языки и личный словарь
Straighten, clean or split scans|Skanlarni tekislash, tozalash yoki bo‘lish|Выровнять, очистить или разделить сканы
Detect fields on scanned forms|Skanlarda shakl maydonlarini topish|Найти поля в сканах форм
Replace a printed scan line|Skandagi bosma satrni almashtirish|Заменить строку на скане
Email to PDF|Elektron xatni PDF qilish|Письмо в PDF
Create PDFs from files|Fayllardan PDF yaratish|Создать PDF из файлов
Name copy from a heading|Nusxani sarlavhadan nomlash|Назвать копию по заголовку
Web page or Markdown to PDF|Veb-sahifa yoki Markdown’ni PDF qilish|Веб-страница или Markdown в PDF
Inspect table and export|Jadvalni tekshirish va chiqarish|Проверить и экспортировать таблицу
Extract embedded pictures|Ichki rasmlarni ajratib olish|Извлечь встроенные изображения
Publish an e-book or comic|Elektron kitob yoki komiks nashri|Выпустить электронную книгу или комикс
Books, OpenDocument and structured text|Kitoblar, OpenDocument va tuzilmali matn|Книги, OpenDocument и структурированный текст
TIFF, BMP and GIF|TIFF, BMP va GIF|TIFF, BMP и GIF
Silent video slideshow|Ovozsiz video slaydshou|Видеопоказ без звука
Print production and archiving|Bosma nashr va arxivlash|Подготовка к печати и архивация
Sheet preview and advanced print|Varaq ko‘rinishi va kengaytirilgan chop etish|Предпросмотр листов и параметры печати
Soft proof, separations and contrast|Rang sinovi, ajratish va kontrast|Цветопроба, цветоделение и контраст
Preflight and accessibility report|Bosma va qulaylik tekshiruvi|Проверка печати и доступности
Tag tree, language and reading order|Teglar tuzilmasi, til va o‘qish tartibi|Дерево тегов, язык и порядок чтения
Geographic maps and distances|Geografik xaritalar va masofalar|Географические карты и расстояния
Spot inks and overprint preview|Maxsus bo‘yoqlar va ustma-ust bosma|Плашечные краски и наложение
Edit existing accessibility tags|Maxsus imkoniyatlar teglarini tahrirlash|Изменить теги доступности
Ask documents and summarize|Hujjatlardan javob va xulosa olish|Вопросы по документам и сводка
Describe a change|O‘zgarishni so‘z bilan bayon qilish|Описать изменение
Design a presentation or handout|Taqdimot yoki tarqatma yaratish|Создать презентацию или раздаточный материал
Browse cloud PDFs|Bulutdagi PDF fayllar|PDF в облаке
Upload a new cloud copy|Yangi nusxani bulutga yuklash|Загрузить копию в облако
Workspace progress and responses|Ish maydonidagi holat va javoblar|Ход работы и ответы участников
Page layout and rulers|Sahifa tartibi va chizg‘ichlar|Макет страниц и линейки
Rotate reading view clockwise|Ko‘rinishni o‘ngga burish|Повернуть вид вправо
Rotate reading view left|Ko‘rinishni chapga burish|Повернуть вид влево
Restore reading angle|Ko‘rish burchagini tiklash|Сбросить угол просмотра
Previous view|Oldingi ko‘rinish|Предыдущий вид
Next view|Keyingi ko‘rinish|Следующий вид
Zoom to area|Sohani kattalashtirish|Увеличить область
Fit visible text|Ko‘rinadigan matnga moslash|По видимому тексту
Snapshot or copy a column|Sohani rasmga olish yoki ustunni nusxalash|Снимок области или копирование столбца
Copy formatted pages|Formatlangan sahifalarni nusxalash|Копировать страницы с форматированием
Edit bookmark tree|Xatcho‘plar tuzilmasini tahrirlash|Изменить дерево закладок
Layer visibility|Qatlamlar ko‘rinishi|Видимость слоёв
Go to page label|Sahifa belgisiga o‘tish|Перейти к метке страницы
Read an e-book or DjVu|Elektron kitob yoki DjVu o‘qish|Читать электронную книгу или DjVu
Copy pages|Sahifalarni nusxalash|Копировать страницы
Paste pages|Sahifalarni joylash|Вставить страницы
Cut pages|Sahifalarni kesib olish|Вырезать страницы
Create PDF from clipboard|Buferdan PDF yaratish|Создать PDF из буфера обмена
Recover interrupted work|Uzilgan ishni tiklash|Восстановить прерванную работу
Recovery and version history|Tiklash va versiyalar tarixi|Восстановление и история версий
Revert to saved PDF|Saqlangan PDF holatiga qaytish|Вернуться к сохранённому PDF
Restart after display trouble|Tasvir muammosidan so‘ng qayta ishga tushirish|Перезапуск при сбое отображения
Save incremental revision|O‘zgarishlarni qo‘shimcha versiya sifatida saqlash|Сохранить добавочную редакцию
Toggle background rendering|Fonda tasvirlashni yoqish yoki o‘chirish|Переключить фоновую отрисовку
Redaction reasons and colors|Ma’lumotni o‘chirish sabablari va ranglari|Причины и цвета изъятия
Choose and edit a workflow|Ish jarayonini tanlash va tahrirlash|Выбрать и изменить процесс
Watch folders and print inbox|Jildlar va bosma navbatini kuzatish|Следить за папками и очередью печати
Share for review, signatures or forms|Tekshirish, imzo yoki shakl uchun ulashish|Поделиться для проверки, подписи или заполнения
Receive phone scans|Telefondan skan qabul qilish|Принять сканы с телефона
Private processing service|Yopiq ishlov berish xizmati|Частный сервис обработки
Managed workspace settings|Boshqariladigan ish maydoni sozlamalari|Параметры управляемой среды
Review session activity|Seans faoliyatini ko‘rish|Просмотреть действия сеанса
Format selected characters|Tanlangan belgilarni formatlash|Форматировать выделенные символы
Edit image in another app|Rasmni boshqa ilovada tahrirlash|Изменить изображение в другом приложении
Unlock all page objects|Barcha sahifa obyektlarini qulfdan chiqarish|Разблокировать все объекты страницы
Capture multiple pages|Bir nechta sahifani skanerlash|Сканировать несколько страниц
Reading and search|O‘qish va qidiruv|Чтение и поиск
Text, images and tables|Matn, rasm va jadvallar|Текст, изображения и таблицы
Comments and markup|Izoh va belgilar|Комментарии и пометки
Organize and assemble|Tartiblash va birlashtirish|Упорядочение и сборка
Forms and signatures|Shakllar va imzolar|Формы и подписи
Privacy and checks|Maxfiylik va tekshiruvlar|Конфиденциальность и проверки
Convert and extract|O‘girish va ajratib olish|Преобразование и извлечение
Print and accessibility|Chop etish va qulaylik|Печать и доступность
Workflows and recovery|Ish jarayonlari va tiklash|Процессы и восстановление
Connected tools|Ulangan vositalar|Подключённые инструменты
All categories|Barcha toifalar|Все категории
No matching tools|Mos vosita topilmadi|Инструменты не найдены
Open tool|Vositani ochish|Открыть инструмент
Find a task, such as OCR, booklet, or bookmark|Vosita izlang, masalan OCR, buklet yoki xatcho‘p|Поиск по названию, например OCR, буклет или закладка
All pages, odd, even, or 1-3,5,8-9|Barcha sahifalar, odd (toq), even (juft) yoki 1-3,5,8-9|Все, odd (нечётные), even (чётные) или 1-3,5,8-9
Select on page|Sahifada belgilash|Выбрать на странице
Page area|Sahifa sohasi|Область страницы
Source files|Manba fayllar|Исходные файлы
Input file|Kirish fayli|Входной файл
Output folder|Natija jildi|Папка для сохранения
Resolution (dpi)|Aniqlik (dpi)|Разрешение (dpi)
Mode|Rejim|Режим
Action|Amal|Действие
Author|Muallif|Автор
Title|Sarlavha|Заголовок
Format|Format|Формат
Message|Xabar|Сообщение
Replacement|Yangi matn|Замена
Size|O‘lcham|Размер
Color|Rang|Цвет
Width|Kenglik|Ширина
Height|Balandlik|Высота
Match case|Harf kattaligini hisobga olish|Учитывать регистр
Whole word|Butun so‘z|Слово целиком
Keep|Saqlab qolish|Оставить
Yes|Ha|Да
No|Yo‘q|Нет
Center|Markaz|По центру
Continue|Davom etish|Продолжить
All|Hammasi|Все
None|Hech biri|Нет
Original|Asl nusxa|Оригинал
Next change|Keyingi o‘zgarish|Следующая правка
Go to source|Manbaga o‘tish|Перейти к источнику
Save copy|Nusxani saqlash|Сохранить копию
Open copy|Nusxani ochish|Открыть копию
Inspect|Tekshirish|Проверить
Browse|Ko‘rish|Обзор
Progress|Jarayon|Ход работы
Preview changes|O‘zgarishlarni ko‘rish|Просмотр изменений
Inspect settings|Sozlamalarni ko‘rish|Проверить параметры
Change settings|Sozlamalarni o‘zgartirish|Изменить параметры
Check required fields|Majburiy maydonlarni tekshirish|Проверить обязательные поля
Read only|Faqat o‘qish|Только чтение
Required|Majburiy|Обязательное
Do not export|Eksport qilinmasin|Не экспортировать
"""
lexicon += """
Document timestamps and evidence|Hujjat vaqt tamg‘alari va dalillar|Метки времени и данные проверки
Timestamp document|Hujjatga vaqt tamg‘asini qo‘yish|Поставить метку времени
Embed validation evidence|Tekshiruv dalillarini qo‘shish|Встроить данные проверки
Inspect evidence|Dalillarni ko‘rish|Просмотреть данные проверки
Windows RSA or ECDSA|Windows RSA yoki ECDSA|Windows RSA или ECDSA
"""

lexicon += interface
lexicon += """
odd|toq|нечётные
even|juft|чётные
"""

lexicon += """
Check the scanner dialog or cancel to retry.|Skaner oynasini tekshiring yoki qayta urinish uchun bekor qiling.|Проверьте окно сканера или отмените задачу для повтора.
Still working on page {page}. You can cancel.|{page}-sahifa hali qayta ishlanmoqda. Bekor qilishingiz mumkin.|Идёт обработка страницы {page}. Можно отменить.
Still working. You can cancel and retry.|Ish davom etmoqda. Bekor qilib, qayta urinishingiz mumkin.|Обработка продолжается. Можно отменить и повторить.
"""

lexicon += """
Check for updates|Yangilanishlarni tekshirish|Проверить обновления
Filer updates|Filer yangilanishlari|Обновления Filer
Update progress|Yangilanish jarayoni|Ход обновления
What changed|O‘zgarishlar|Что изменилось
Check GitHub automatically once a day|GitHub’da kuniga bir marta avtomatik tekshirish|Проверять GitHub автоматически раз в день
Skip this version|Bu versiyani o‘tkazib yuborish|Пропустить эту версию
Checking for updates…|Yangilanishlar tekshirilmoqda…|Проверяем обновления…
Filer is up to date|Filer yangilangan|Установлена последняя версия Filer
Update unavailable|Yangilanish mavjud emas|Обновление недоступно
A new version is available|Yangi versiya mavjud|Доступна новая версия
Downloading update…|Yangilanish yuklanmoqda…|Загружаем обновление…
Ready to install|O‘rnatishga tayyor|Готово к установке
Verifying installer…|O‘rnatuvchi tekshirilmoqda…|Проверяем установщик…
Later|Keyinroq|Позже
Download update|Yuklab olish|Скачать обновление
Install and close|O‘rnatish va yopish|Установить и закрыть
Check again|Yana tekshirish|Проверить снова
Cancelling…|Bekor qilinmoqda…|Отмена…
Finish running tasks before installing the update.|O‘rnatishdan oldin joriy vazifalarni yakunlang.|Перед обновлением завершите текущие задачи.
Save your changes in all windows, then select Install again.|Barcha oynalardagi o‘zgarishlarni saqlang va qayta o‘rnating.|Сохраните изменения во всех окнах и повторите установку.
Looking for the latest release on GitHub.|GitHub’da oxirgi versiya qidirilmoqda.|Ищем последнюю версию на GitHub.
Checking the installer against the signed release.|O‘rnatuvchi imzolangan versiya bilan solishtirilmoqda.|Сверяем установщик с подписанным выпуском.
Keep Filer open while the final check runs.|Tekshiruv tugaguncha Filer’ni yopmang.|Не закрывайте Filer до конца проверки.
Cancelled. Nothing was installed.|Bekor qilindi. Hech narsa o‘rnatilmadi.|Отменено. Ничего не установлено.
You have the latest published version.|Sizda oxirgi e’lon qilingan versiya bor.|У вас последняя опубликованная версия.
Review the changes below. Your PDFs stay on this PC.|Yuklashdan oldin o‘zgarishlarni ko‘ring. PDF fayllaringiz shu kompyuterda qoladi.|Просмотрите изменения перед загрузкой. Ваши PDF остаются на компьютере.
Create a new portable copy in Setup. Your current folder is unchanged.|O‘rnatuvchida yangi ko‘chma nusxa yarating. Joriy jild o‘zgarmaydi.|Создайте новую переносную копию. Текущая папка не изменится.
Filer will close and open Windows Setup. Your saved tabs and settings are kept.|Filer yopiladi va o‘rnatuvchi ochiladi. Saqlangan varaqlar va sozlamalar qoladi.|Filer закроется и запустит установщик. Сохранённые вкладки и настройки останутся.
Windows Setup is open.|O‘rnatuvchi ochildi.|Установщик открыт.
Could not authenticate this release. Nothing was installed.|Versiya haqiqiyligi tasdiqlanmadi. Hech narsa o‘rnatilmadi.|Не удалось подтвердить подлинность выпуска. Ничего не установлено.
The installer failed verification. Nothing was installed.|O‘rnatuvchi tekshiruvdan o‘tmadi. Hech narsa o‘rnatilmadi.|Установщик не прошёл проверку. Ничего не установлено.
Could not finish the update. Check your connection and disk space.|Yangilanish tugamadi. Internet va diskdagi bo‘sh joyni tekshiring.|Не удалось завершить обновление. Проверьте подключение и место на диске.
This copy has no release channel. Install the first update-enabled version of Filer.|Bu nusxada yangilanish manbasi yo‘q. Yangilanishlarni qo‘llovchi ilk Filer versiyasini o‘rnating.|Канал обновлений не настроен. Установите первый выпуск Filer с поддержкой обновлений.
"""

lexicon += """
Review update|Yangilanishni ko‘rish|Обновление подробнее
Download paused|Yuklash to‘xtatildi|Загрузка приостановлена
Last checked|So‘nggi tekshiruv|Последняя проверка
Discard download|Yuklangan qismini o‘chirish|Удалить загрузку
Pause|To‘xtatib turish|Пауза
Pausing…|To‘xtatilmoqda…|Приостанавливаем…
Resume|Davom ettirish|Продолжить
Run in background|Fon rejimida yuklash|Загружать в фоне
Install and restart|O‘rnatish va qayta ochish|Установить и перезапустить
Keep working in Filer. You’ll be asked before installation.|Filer’da ishlashni davom ettiring. O‘rnatishdan oldin ruxsat so‘raladi.|Продолжайте работу в Filer. Перед установкой потребуется ваше согласие.
Installer verified. Filer will close, update and reopen with your settings.|O‘rnatuvchi tekshirildi. Filer yopilib, yangilanadi va sozlamalaringiz bilan qayta ochiladi.|Установщик проверен. Filer закроется, обновится и откроется с вашими настройками.
Saved on this device|Qurilmada saqlangan|Сохранено на этом устройстве
Could not reach GitHub. Check your connection and try again.|GitHub bilan bog‘lanib bo‘lmadi. Internetni tekshirib, qayta urining.|Не удалось подключиться к GitHub. Проверьте соединение и повторите попытку.
The download was interrupted.|Yuklash uzilib qoldi.|Загрузка прервана.
No published update was found at this repository.|Bu repozitoriyda yangilanish topilmadi.|В этом репозитории пока нет опубликованных обновлений.
Free up disk space before downloading the update.|Yangilanishdan oldin diskda joy bo‘shating.|Освободите место на диске перед загрузкой обновления.
"""

lexicon += """
Reduce motion|Harakatni kamaytirish|Уменьшить движение
Keep press feedback without bounce or momentum. Windows settings also apply.|Bosish belgisi qoladi, tebranish va inersiya o‘chadi. Windows sozlamalari ham amal qiladi.|Отклик на нажатия сохранится без пружинных эффектов и инерции. Также учитываются настройки Windows.
"""
