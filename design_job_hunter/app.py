import asyncio
import logging
import time
from telethon import TelegramClient, events, functions, types, utils, errors
from .classify import classify
from .config import ROOT, load_config
from .folders import find_folder, filters_from, source_ids, FolderError
from .store import Store
from .contacts import ContactChecker

log = logging.getLogger('hunter')
REFRESH_SECONDS = 60
MAX_AGE = 120


def truncate(text, units):
    return text.encode('utf-16-le')[:units * 2].decode('utf-16-le', errors='ignore')


class Monitor:
    def __init__(self, config, user, bot, store):
        self.config, self.user, self.bot, self.store = config, user, bot, store
        self.sources = set()
        self.names = {}
        self.updated = 0.0
        self.issue = 'Ожидание папки'
        self.refresh_requested = asyncio.Event()
        self.refresh_lock = asyncio.Lock()
        self.ready = False
        self.bot_id = 0
        self.owner_peer = None
        self.folder_generation = 0
        self.contacts = ContactChecker(user)
        self.stats = dict(seen=0, matched=0, invalid_contacts=0, contact_errors=0, queued=0)

    def active(self, chat_id):
        return self.ready and time.monotonic() - self.updated < MAX_AGE and chat_id in self.sources

    async def refresh(self):
        async with self.refresh_lock:
            generation = self.folder_generation
            try:
                response = await self.user(functions.messages.GetDialogFiltersRequest())
                folder = find_folder(filters_from(response), self.config.folder_id)
                ids = source_ids(folder, (self.config.owner_id, self.bot_id))
                # Local dialog listing resolves current membership; it does not search
                # Telegram globally, join chats or read their message histories.
                dialogs = await self.user.get_dialogs(limit=None)
                names = {d.id: d.name for d in dialogs if d.id in ids
                         and not getattr(d.entity, 'left', False)
                         and not getattr(d.entity, 'deactivated', False)}
                unresolved = ids - names.keys()
                if unresolved:
                    raise FolderError('Не все чаты папки доступны аккаунту. Проверьте подписки и повторите обновление.')
                if generation != self.folder_generation:
                    # A Telegram folder update arrived while fetching this snapshot.
                    self.refresh_requested.set()
                    return
                self.sources, self.names = ids, names
                self.updated = time.monotonic()
                self.ready = True
                self.issue = ''
                log.info('Папка обновлена; источников: %d', len(ids))
            except Exception as exc:
                self.sources, self.names, self.ready = set(), {}, False
                self.issue = str(exc) if isinstance(exc, FolderError) else 'Не удалось обновить папку (' + type(exc).__name__ + ')'
                log.warning('Мониторинг приостановлен: %s', self.issue)

    async def refresh_loop(self):
        while True:
            self.refresh_requested.clear()
            await self.refresh()
            try:
                await asyncio.wait_for(self.refresh_requested.wait(), REFRESH_SECONDS)
            except asyncio.TimeoutError:
                pass

    async def folder_changed(self, update):
        if isinstance(update, (types.UpdateDialogFilter, types.UpdateDialogFilters)):
            # Invalidate first; no window sending from an old folder snapshot.
            self.ready = False
            self.folder_generation += 1
            self.sources.clear()
            self.refresh_requested.set()

    async def message(self, event):
        if not self.active(event.chat_id) or not event.raw_text:
            return
        self.stats['seen'] += 1
        category = classify(event.raw_text)
        if not category:
            return
        self.stats['matched'] += 1
        try:
            if not await self.contacts.has_contact(event.raw_text):
                self.stats['invalid_contacts'] += 1
                log.info('Объявление отклонено: указанные Telegram-контакты не существуют')
                return
        except Exception as exc:
            self.stats['contact_errors'] += 1
            log.warning('Проверка контактов отложена: %s; объявление останется в очереди', type(exc).__name__)
        chat = await event.get_chat()
        if not self.active(event.chat_id):
            return
        username = getattr(chat, 'username', None)
        if username:
            link = 'https://t.me/' + username + '/' + str(event.id)
        elif isinstance(chat, types.Channel):
            link = 'https://t.me/c/' + str(chat.id) + '/' + str(event.id)
        else:
            link = 'Исходное сообщение: ID ' + str(event.id)
        body = category + '\n' + truncate(self.names.get(event.chat_id, 'Чат'), 150) + '\n\n' + truncate(event.raw_text, 3000) + '\n\n' + link
        if self.store.enqueue(event.chat_id, event.id, event.raw_text, body):
            self.stats['queued'] += 1

    async def delivery_loop(self):
        while True:
            row = self.store.pending()
            if row and self.ready and time.monotonic() - self.updated < MAX_AGE:
                item_id, chat_id, body = row
                if chat_id not in self.sources:
                    self.store.discard(item_id)
                    continue
                # Revalidate items queued by an older, less strict classifier.
                original = self.store.original(item_id) or body.split('\n\n', 1)[-1].rsplit('\n\n', 1)[0]
                if not classify(original):
                    self.store.discard(item_id)
                    continue
                try:
                    if not await self.contacts.has_contact(original):
                        self.store.discard(item_id)
                        continue
                    # Folder changes may arrive while contact resolution is pending.
                    if not self.active(chat_id):
                        continue
                    await self.bot.send_message(self.owner_peer, body, parse_mode=None, link_preview=False)
                    self.store.delivered(item_id)
                    log.info('Уведомление отправлено')
                except errors.FloodWaitError as exc:
                    log.warning('Лимит Telegram; повтор после паузы')
                    await asyncio.sleep(min(exc.seconds + 1, 3600))
                except Exception as exc:
                    log.warning('Доставка отложена: %s. Проверьте /start в боте.', type(exc).__name__)
                    await asyncio.sleep(30)
            await asyncio.sleep(2)

    async def command(self, event):
        if event.sender_id != self.config.owner_id or not event.is_private:
            return
        command = (event.raw_text or '').split('@', 1)[0].strip().lower()
        if command == '/refresh':
            await self.refresh()
        if command == '/sources':
            lines = ['Чаты папки ' + self.config.folder_name + ':']
            lines.extend('• ' + name[:150] for _, name in sorted(self.names.items()))
            text = '\n'.join(lines) if self.ready else 'Мониторинг приостановлен: ' + self.issue
            for start in range(0, len(text), 3500):
                await event.respond(text[start:start + 3500], parse_mode=None, link_preview=False)
        elif command in ('/start', '/help', '/status', '/refresh'):
            state = 'Активен' if self.ready and time.monotonic() - self.updated < MAX_AGE else 'Приостановлен'
            await event.respond(
                'Design Job Hunter\n' + state + '\nПапка: ' + self.config.folder_name
                + '\nИсточников: ' + str(len(self.sources))
                + '\nВ очереди: ' + str(self.store.count())
                + '\nС запуска: просмотрено ' + str(self.stats['seen'])
                + ', по теме ' + str(self.stats['matched'])
                + ', новых уведомлений ' + str(self.stats['queued'])
                + '\nНесуществующие контакты: ' + str(self.stats['invalid_contacts'])
                + '; ошибки проверки: ' + str(self.stats['contact_errors'])
                + ('\n' + self.issue if self.issue else '')
                + '\n\n/sources — список чатов\n/refresh — обновить папку\n/status — состояние'
                + '\n\nГлобального поиска нет. Новые чаты добавляйте в папку Telegram.', parse_mode=None)


async def run():
    config = load_config()
    data = ROOT / 'data'
    data.mkdir(mode=0o700, exist_ok=True)
    user = TelegramClient(str(data / 'account'), config.api_id, config.api_hash)
    bot = TelegramClient(str(data / 'bot'), config.api_id, config.api_hash)
    store = Store(data / 'jobs.db')
    tasks = []
    try:
        await user.connect()
        if not await user.is_user_authorized():
            raise RuntimeError('Нужен локальный вход: откройте SETUP.command.')
        me = await user.get_me()
        if me.bot or me.id != config.owner_id:
            raise RuntimeError('Аккаунт сессии не совпадает с владельцем настройки.')
        await bot.connect()
        if not await bot.is_user_authorized():
            raise RuntimeError('Сессия бота отсутствует. Откройте SETUP.command.')
        bot_me = await bot.get_me()
        if not bot_me.bot or bot_me.id != int(config.bot_token.split(':', 1)[0]):
            raise RuntimeError('Сессия бота не соответствует настроенному токену.')
        monitor = Monitor(config, user, bot, store)
        monitor.bot_id = bot_me.id
        # Resolve using the bot's own session: access hashes belong to accounts.
        monitor.owner_peer = await bot.get_input_entity(types.PeerUser(config.owner_id))
        user.add_event_handler(monitor.folder_changed, events.Raw())
        user.add_event_handler(monitor.message, events.NewMessage(incoming=True))
        bot.add_event_handler(monitor.command, events.NewMessage(incoming=True))
        tasks = [asyncio.create_task(monitor.refresh_loop()), asyncio.create_task(monitor.delivery_loop()),
                 asyncio.create_task(user.run_until_disconnected()), asyncio.create_task(bot.run_until_disconnected())]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await user.disconnect()
        await bot.disconnect()
        store.close()
