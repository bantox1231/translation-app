// Тексты интерфейса на русском и кыргызском. Ключ -> строка; {x} подставляется из параметров.
"use strict";

const I18N = {
  ru: {
    "doc.title": "Котормо — переводчик текстов и документов",
    "tab.text": "Текст",
    "tab.docs": "Документы",
    "ui.lang": "Язык интерфейса",

    "lang.ky": "Кыргызский", "lang.ru": "Русский", "lang.en": "Английский", "lang.de": "Немецкий",
    "lang.auto": "Определить язык",
    "lang.detected": "{lang} (авто)",
    "lang.from": "Язык оригинала",
    "lang.to": "Язык перевода",
    "swap": "Поменять языки",
    "swap.need": "Сначала выберите язык оригинала",
    "detect.unsure": "Не удалось точно определить язык. Это:",

    "input.placeholder": "Введите текст",
    "output.placeholder": "Перевод",
    "translate": "Перевести",
    "translating": "Перевод…",
    "translate.hint": "Перевести (Ctrl + Enter)",
    "clear": "Очистить",
    "copy": "Копировать",
    "copied": "Перевод скопирован",
    "download": "Скачать",
    "download.docx": "Документ Word (.docx)",
    "download.txt": "Текстовый файл (.txt)",
    "from.history": "Из журнала",
    "same.text": "Текст уже на этом языке. Выберите другой язык перевода.",
    "unsure.note": "Язык определён неточно, проверьте его.",

    "drop.title": "Перетащите файл сюда",
    "drop.or": "или",
    "drop.choose": "Выбрать файл",
    "drop.mobile": "Сфотографируйте документ или выберите файл",
    "drop.camera": "Камера",
    "drop.gallery": "Галерея",
    "drop.files": "Файлы",
    "drop.formats": "PDF, DOCX, TXT, JPG, PNG. До 10 МБ и 3 страниц.",
    "drop.tip": "Для фото: хорошее освещение, лист целиком, без бликов.",
    "uploading": "Загрузка…",
    "processing": "Распознаём и переводим документ",
    "processing.hint": "Обычно это занимает меньше минуты",
    "doc.download": "Скачать перевод",
    "doc.new": "Новый документ",
    "doc.delete": "Удалить документ",
    "doc.deleted": "Документ удалён",
    "doc.stored": "Документ хранится на сервере 24 часа.",
    "doc.original": "Оригинал",
    "doc.translation": "Перевод",
    "doc.edit": "Редактировать",
    "doc.retranslate": "Перевести заново",
    "doc.cancel": "Отмена",
    "doc.lang": "Язык документа: {lang}",
    "doc.retranslating": "Переводим заново",
    "ocr.ok": "Текст распознан с изображения, точность {c}%. Проверьте имена и числа.",
    "ocr.low": "Низкое качество распознавания ({c}%). Проверьте текст и исправьте ошибки.",
    "ocr.none": "Текст извлечён из файла.",
    "hl.toggle": "Выделять данные",
    "hl.date": "Даты",
    "hl.number": "Номера и суммы",
    "hl.name": "Имена",
    "hl.missing": "Нет в переводе",
    "check.title": "Проверка дат и чисел",
    "check.ok": "Все даты и числа из оригинала есть в переводе.",
    "check.missing": "Не найдено в переводе:",
    "check.extra": "Есть только в переводе:",
    "type.date": "дата", "type.number": "число", "type.name": "имя",

    "hist.title": "Журнал",
    "hist.keep": "Сохранять журнал",
    "hist.clear": "Очистить журнал",
    "hist.confirm": "Удалить все переводы из журнала?",
    "hist.empty": "Здесь появятся ваши переводы",
    "hist.note": "Журнал хранится только на этом устройстве.",
    "hist.delete": "Удалить",
    "hist.close": "Закрыть",

    "footer": "Машинный перевод. Для официальных документов нужна проверка переводчиком.",
    "mock": "Демо-режим: сервер запущен без модели перевода.",

    "err.EMPTY_TEXT": "Введите текст для перевода.",
    "err.TEXT_TOO_LONG": "Слишком длинный текст: максимум 8 000 символов.",
    "err.FILE_TOO_LARGE": "Файл больше 10 МБ.",
    "err.UNSUPPORTED_TYPE": "Этот формат не поддерживается. Подойдут PDF, DOCX, TXT, JPG и PNG.",
    "err.EMPTY_FILE": "Файл пустой.",
    "err.TOO_MANY_PAGES": "В документе больше 3 страниц.",
    "err.CORRUPT_FILE": "Не удалось открыть файл.",
    "err.PDF_ENCRYPTED": "PDF защищён паролем.",
    "err.OCR_UNAVAILABLE": "Распознавание текста недоступно на сервере.",
    "err.OCR_FAILED": "Не удалось распознать текст. Попробуйте сделать фото чётче.",
    "err.READ_ERROR": "Не удалось прочитать файл.",
    "err.SAME_LANGUAGE": "Документ уже на этом языке. Выберите другой язык перевода.",
    "err.TRANSLATION_FAILED": "Не удалось перевести. Попробуйте ещё раз.",
    "err.BUSY": "Документ ещё обрабатывается.",
    "err.NOT_FOUND": "Документ больше не доступен. Загрузите его снова.",
    "err.VALIDATION_ERROR": "Проверьте выбранные языки.",
    "err.INTERNAL_ERROR": "Ошибка сервера. Попробуйте ещё раз.",
    "err.NETWORK": "Нет связи с сервером.",
    "err.UNKNOWN": "Что-то пошло не так. Попробуйте ещё раз.",
  },

  ky: {
    "doc.title": "Котормо — текст жана документ которгуч",
    "tab.text": "Текст",
    "tab.docs": "Документтер",
    "ui.lang": "Интерфейс тили",

    "lang.ky": "Кыргызча", "lang.ru": "Орусча", "lang.en": "Англисче", "lang.de": "Немисче",
    "lang.auto": "Тилди аныктоо",
    "lang.detected": "{lang} (авто)",
    "lang.from": "Түп нусканын тили",
    "lang.to": "Котормо тили",
    "swap": "Тилдерди алмаштыруу",
    "swap.need": "Адегенде түп нусканын тилин тандаңыз",
    "detect.unsure": "Тил так аныкталган жок. Бул:",

    "input.placeholder": "Текстти киргизиңиз",
    "output.placeholder": "Котормо",
    "translate": "Которуу",
    "translating": "Которулууда…",
    "translate.hint": "Которуу (Ctrl + Enter)",
    "clear": "Тазалоо",
    "copy": "Көчүрүү",
    "copied": "Котормо көчүрүлдү",
    "download": "Жүктөп алуу",
    "download.docx": "Word документи (.docx)",
    "download.txt": "Текст файлы (.txt)",
    "from.history": "Тарыхтан",
    "same.text": "Текст ушул тилде жазылган. Башка котормо тилин тандаңыз.",
    "unsure.note": "Тил так эмес аныкталды, текшериңиз.",

    "drop.title": "Файлды бул жерге сүйрөп келиңиз",
    "drop.or": "же",
    "drop.choose": "Файл тандоо",
    "drop.mobile": "Документти сүрөткө тартыңыз же файл тандаңыз",
    "drop.camera": "Камера",
    "drop.gallery": "Галерея",
    "drop.files": "Файлдар",
    "drop.formats": "PDF, DOCX, TXT, JPG, PNG. 10 МБ жана 3 бетке чейин.",
    "drop.tip": "Сүрөт үчүн: жарык жакшы болсун, барак толук, жаркылдабасын.",
    "uploading": "Жүктөлүүдө…",
    "processing": "Документ таанылып, которулууда",
    "processing.hint": "Адатта бир мүнөткө жетпейт",
    "doc.download": "Котормону жүктөп алуу",
    "doc.new": "Жаңы документ",
    "doc.delete": "Документти өчүрүү",
    "doc.deleted": "Документ өчүрүлдү",
    "doc.stored": "Документ серверде 24 саат сакталат.",
    "doc.original": "Түп нуска",
    "doc.translation": "Котормо",
    "doc.edit": "Оңдоо",
    "doc.retranslate": "Кайра которуу",
    "doc.cancel": "Жокко чыгаруу",
    "doc.lang": "Документтин тили: {lang}",
    "doc.retranslating": "Кайра которулууда",
    "ocr.ok": "Текст сүрөттөн таанылды, тактыгы {c}%. Аттарды жана сандарды текшериңиз.",
    "ocr.low": "Таануу сапаты төмөн ({c}%). Текстти текшерип, каталарды оңдоңуз.",
    "ocr.none": "Текст файлдан алынды.",
    "hl.toggle": "Маалыматтарды белгилөө",
    "hl.date": "Даталар",
    "hl.number": "Номерлер жана суммалар",
    "hl.name": "Аттар",
    "hl.missing": "Котормодо жок",
    "check.title": "Даталарды жана сандарды текшерүү",
    "check.ok": "Түп нускадагы бардык даталар жана сандар котормодо бар.",
    "check.missing": "Котормодо табылган жок:",
    "check.extra": "Котормодо гана бар:",
    "type.date": "дата", "type.number": "сан", "type.name": "ат",

    "hist.title": "Тарых",
    "hist.keep": "Тарыхты сактоо",
    "hist.clear": "Тарыхты тазалоо",
    "hist.confirm": "Тарыхтагы бардык котормолорду өчүрөсүзбү?",
    "hist.empty": "Котормолоруңуз бул жерде пайда болот",
    "hist.note": "Тарых ушул түзмөктө гана сакталат.",
    "hist.delete": "Өчүрүү",
    "hist.close": "Жабуу",

    "footer": "Машиналык котормо. Расмий документтер үчүн котормочунун текшерүүсү керек.",
    "mock": "Демо режими: сервер котормо моделисиз иштеп жатат.",

    "err.EMPTY_TEXT": "Которуу үчүн текст киргизиңиз.",
    "err.TEXT_TOO_LONG": "Текст өтө узун: эң көп 8 000 белги.",
    "err.FILE_TOO_LARGE": "Файл 10 МБдан чоң.",
    "err.UNSUPPORTED_TYPE": "Бул формат колдоого алынбайт. PDF, DOCX, TXT, JPG жана PNG ылайыктуу.",
    "err.EMPTY_FILE": "Файл бош.",
    "err.TOO_MANY_PAGES": "Документте 3 беттен ашык.",
    "err.CORRUPT_FILE": "Файлды ачуу мүмкүн болгон жок.",
    "err.PDF_ENCRYPTED": "PDF сырсөз менен корголгон.",
    "err.OCR_UNAVAILABLE": "Серверде текст таануу жеткиликсиз.",
    "err.OCR_FAILED": "Текст таанылган жок. Сүрөттү тагыраак тартып көрүңүз.",
    "err.READ_ERROR": "Файлды окуу мүмкүн болгон жок.",
    "err.SAME_LANGUAGE": "Документ ушул тилде жазылган. Башка котормо тилин тандаңыз.",
    "err.TRANSLATION_FAILED": "Которуу ишке ашкан жок. Кайра аракет кылыңыз.",
    "err.BUSY": "Документ дагы иштетилүүдө.",
    "err.NOT_FOUND": "Документ жеткиликсиз. Аны кайра жүктөңүз.",
    "err.VALIDATION_ERROR": "Тандалган тилдерди текшериңиз.",
    "err.INTERNAL_ERROR": "Сервер катасы. Кайра аракет кылыңыз.",
    "err.NETWORK": "Сервер менен байланыш жок.",
    "err.UNKNOWN": "Бир нерсе туура эмес болду. Кайра аракет кылыңыз.",
  },
};

let UI_LANG = (() => {
  const saved = localStorage.getItem("uiLang");
  if (saved === "ru" || saved === "ky") return saved;
  return (navigator.language || "").toLowerCase().startsWith("ky") ? "ky" : "ru";
})();

function t(key, vars) {
  let s = (I18N[UI_LANG] && I18N[UI_LANG][key]) ?? I18N.ru[key] ?? key;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.replace("{" + k + "}", v);
  return s;
}

const langName = (code) => t("lang." + code);

// Статичные надписи: data-i18n (текст), data-i18n-ph (placeholder), data-i18n-title (title и aria-label).
function applyStaticI18n() {
  document.documentElement.lang = UI_LANG;
  document.title = t("doc.title");
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-ph]")) el.placeholder = t(el.dataset.i18nPh);
  for (const el of document.querySelectorAll("[data-i18n-title]")) {
    el.title = t(el.dataset.i18nTitle);
    el.setAttribute("aria-label", t(el.dataset.i18nTitle));
  }
}
