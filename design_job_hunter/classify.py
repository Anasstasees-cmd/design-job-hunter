"""Require a concrete hiring/project request in the user's design disciplines."""
import hashlib
import re


def fingerprint(text):
    value = re.sub(r'\s+', ' ', text.casefold()).strip()
    return hashlib.sha256(value.encode()).hexdigest()


PROMO = re.compile(
    r'(?:только|специально|исключительно)\s+(?:для\s+)?(?:наших\s+)?подписчик|'
    r'закрыт\w*\s+(?:сообществ|канал|клуб)|ещ[её]\s+больше\s+вакансий|'
    r'успейте\s+подписаться|подписывайтесь|пока\s+доступ.{0,30}бесплатн|'
    r'места\s+ограничены|промокод|скидк\w*\s+\d+\s*%|'
    r'(?:подборка|дайджест|список|каталог)\s+вакансий|вакансии\s+прямо\s+сейчас|'
    r'публикуем\s+.{0,30}сообщество|база\s+(?:заказов|вакансий)')
SELF_AD = re.compile(
    r'ищу\s+(?:себе\s+)?(?:работу|заказы|клиентов)|#ищуработу|'
    r'в\s+поиск[еа]х?\s+(?:работы|заказов|клиентов)|'
    r'предлагаю\s+(?:свои\s+)?(?:услуги|разработку)|мои\s+услуги|'
    r'(?:я|мы)\s+(?:созда[её]м|делаем|разрабатываем)\s+сайт|'
    r'запис[ьи]\s+на\s+(?:курс|вебинар)|набор\s+на\s+курс|'
    r'купить\s+курс|looking for (?:a )?(?:job|work)|available for hire')
REQUEST = re.compile(
    r'\b(?:ищем|ищу|нужен|нужна|нужны|нужно|требуется|требуются|разыскиваем|'
    r'закажу|вакансия|заказ\s+на|looking for|we are hiring|'
    r'we.re hiring|hiring|szukamy)\b')
OTHER_ROLE = re.compile(
    r'\b(?:копирайтер\w*|smm(?:[ -]специалист\w*)?|менеджер\w*|'
    r'администратор\w*|таргетолог\w*|маркетолог\w*|seo[ -]специалист\w*|'
    r'психолог\w*|аналитик\w*|бухгалтер\w*|оператор\w*|'
    r'backend\w*|бэкенд\w*|python[ -]разработчик\w*)\b')
OFFICE = re.compile(r'только\s+офис|работа\s+в\s+офисе|офисный\s+формат|on.?site only|office only')
WEB = r'веб[ -]*дизайн\w*|web[ -]*design\w*|(?:ui\s*/\s*ux|ux\s*/\s*ui)|(?:ux|ui)[ -]+designer|сайт\w*|лендинг\w*|landing\w*|website\w*|tilda|тильд\w*|taplink|таплинк'
GRAPHIC = r'графическ\w*\s+дизайн\w*|graphic\s+design\w*|логотип\w*|айдентик\w*|фирменн\w*\s+стил\w*|брендбук\w*|полиграф\w*|баннер\w*|креатив\w*|упаковк\w*'
PRESENTATION = r'презентаци\w*|presentation\w*|pitch\s*deck'
GUIDES = r'гайд\w*|чек[ -]*лист\w*|pdf[ -]*(?:материал\w*|дизайн\w*)'
SOCIAL = r'(?:оформлени\w*|дизайн\w*|визуал\w*)\s+(?:(?:ленты|профиля|постов|сторис|аккаунта|для)\s+)?(?:instagram|инстаграм\w*|соцсет\w*|ленты|постов|сторис)|(?:лент\w*|пост\w*|сторис)\s+(?:для\s+)?(?:instagram|инстаграм\w*)'
DESIGNER = r'\bдизайнер\w*\b'
TARGET = re.compile('|'.join('(?:' + p + ')' for p in (WEB, GRAPHIC, PRESENTATION, GUIDES, SOCIAL, DESIGNER)))


def classify(text):
    value = text.casefold().replace('—', '-').replace('–', '-')
    if len(value.strip()) < 15 or PROMO.search(value) or SELF_AD.search(value) or OFFICE.search(value):
        return None
    # Multi-vacancy blasts are not an individual project, even without an ad footer.
    starts = re.findall(r'(?m)^\s*\d+[.)]\s*(?:требуется|нужен|дизайнер|веб|менеджер|сотрудник|команд|smm|ux/ui)', value)
    if len(starts) >= 2:
        return None
    if re.search(r'(?:дизайнер|дизайн)\s+(?:интерьер|одежд|ландшафт|мебел)', value) and not re.search(WEB + '|' + PRESENTATION + '|' + SOCIAL, value):
        return None
    targets = list(TARGET.finditer(value))
    matched = []
    for request in REQUEST.finditer(value):
        for target in targets:
            if target.start() < request.end() or target.start() - request.end() > 120:
                continue
            between = value[request.end():target.start()]
            if re.search(r'[.!?]|\b(?:хранить|продвигать|рекламировать)\b', between) or OTHER_ROLE.search(between):
                continue
            matched.append(target.group())
    # Direct vacancy titles with an explicit application instruction are valid too.
    if not matched and targets and re.search(r'присылайте\s+(?:сво[её]\s+)?портфолио|откликаться|для\s+отклика', value):
        if targets[0].start() < 80 and not OTHER_ROLE.search(value[:targets[0].start()]):
            matched.append(targets[0].group())
    if not matched:
        return None
    subject = ' '.join(matched)
    vacancy = re.search(r'ваканси|в\s+команду|в\s+штат|на\s+постоян|hiring|full[ -]time|szukamy', value)
    if vacancy and re.search(r'дизайнер|design(?:er)?|ui|ux', subject):
        return '🎨 Вакансия дизайнера'
    if re.search(PRESENTATION, subject):
        return '📊 Дизайн презентации'
    if re.search(SOCIAL, subject):
        return '📱 Оформление соцсетей'
    if re.search(GUIDES, subject):
        # Guides must ask for visual work, not just writing their content.
        if re.search(r'оформ|сверст|верстк|вёрстк|дизайн|визуал', value):
            return '📄 Дизайн гайда / чек-листа'
        return None
    if re.search(WEB, subject):
        return '🌐 Сайт / веб-дизайн'
    if re.search(GRAPHIC + '|' + DESIGNER, subject):
        return '🎨 Графический дизайн'
    return None
