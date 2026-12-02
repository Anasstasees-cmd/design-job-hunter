#!/usr/bin/env python3
"""Interactive local setup. Credentials never leave this Mac except to Telegram."""
import asyncio
import getpass
import logging
import os
import re
import tempfile
from pathlib import Path
from dotenv import dotenv_values, set_key
from telethon import TelegramClient, events, functions, errors
import qrcode
from design_job_hunter.config import ROOT
from design_job_hunter.folders import find_folder, filters_from, source_ids, title
from design_job_hunter.runtime import single_instance


def save_values(values):
    fd, temp = tempfile.mkstemp(dir=ROOT, prefix='.env.setup-')
    os.close(fd)
    try:
        for key, value in {**dotenv_values(ROOT / '.env'), **values}.items():
            set_key(temp, key, value)
        os.replace(temp, ROOT / '.env')
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


async def login_user(user):
    await user.connect()
    if await user.is_user_authorized():
        return
    method = input('Вход: Enter — QR с телефона; 2 — номер и код: ').strip()
    if method == '2':
        await user.start()
        return
    print('На телефоне: Telegram → Настройки → Устройства → Подключить устройство.')
    print('Сканируйте QR ниже. Если включён облачный пароль, введите его здесь после сканирования.')
    qr_login = await user.qr_login()
    for attempt in range(3):
        waiter = asyncio.create_task(qr_login.wait())
        # Register the update handler before displaying a scannable token.
        await asyncio.sleep(0)
        try:
            qr = qrcode.QRCode(border=4)
            qr.add_data(qr_login.url)
            qr.make(fit=True)
            qr.print_ascii(invert=True)
            await waiter
            return
        except errors.SessionPasswordNeededError:
            await user.sign_in(password=getpass.getpass('Облачный пароль Telegram (скрыт): '))
            return
        except asyncio.TimeoutError:
            if attempt == 2:
                raise RuntimeError('Время QR истекло. Повторите настройку, когда телефон будет готов.') from None
            print('QR истёк. Новый код ниже:')
            await qr_login.recreate()
        finally:
            if not waiter.done():
                waiter.cancel()
                await asyncio.gather(waiter, return_exceptions=True)


async def setup():
    previous = dotenv_values(ROOT / '.env')
    api_id_text = input('Telegram API ID (my.telegram.org)' + (' [Enter: сохранённый]' if previous.get('TELEGRAM_API_ID') else '') + ': ').strip()
    api_id = int(api_id_text or previous.get('TELEGRAM_API_ID') or '0')
    api_hash = getpass.getpass('API hash (скрыт; Enter: сохранённый): ').strip() or previous.get('TELEGRAM_API_HASH', '')
    token = getpass.getpass('Токен вашего бота (скрыт; Enter: сохранённый): ').strip() or previous.get('TELEGRAM_BOT_TOKEN', '')
    if api_id <= 0 or not re.fullmatch(r'[a-fA-F0-9]{32}', api_hash or '') or not re.fullmatch(r'\d+:[A-Za-z0-9_-]+', token or ''):
        raise ValueError('Проверьте API ID, API hash и токен. Значения не сохранены.')
    # Keep locally entered settings on interrupted login. Config validation still
    # prevents running the monitor until folder and owner have been established.
    save_values({'TELEGRAM_API_ID': str(api_id), 'TELEGRAM_API_HASH': api_hash,
                 'TELEGRAM_BOT_TOKEN': token})
    data = ROOT / 'data'
    data.mkdir(mode=0o700, exist_ok=True)
    user = TelegramClient(str(data / 'account'), api_id, api_hash)
    bot = TelegramClient(str(data / 'bot'), api_id, api_hash)
    try:
        print('\nВойдите в свой Telegram. Телефон, код и пароль вводятся только здесь.')
        await login_user(user)
        me = await user.get_me()
        if me.bot:
            raise ValueError('Нужен личный аккаунт Telegram для чтения папки.')
        response = await user(functions.messages.GetDialogFiltersRequest())
        filters = filters_from(response)
        folder_name = input('Точное название папки [Orders]: ').strip() or 'Orders'
        try:
            folder = find_folder(filters, name=folder_name)
        except ValueError:
            print('Доступные папки: ' + ', '.join(title(f) for f in filters if title(f)))
            raise
        ids = source_ids(folder, (me.id,))
        print('В выбранной папке явно добавлено чатов: ' + str(len(ids)))
        await bot.start(bot_token=token)
        bot_me = await bot.get_me()
        if not bot_me.bot or bot_me.id != int(token.split(':', 1)[0]):
            raise ValueError('Токен и сессия принадлежат разным ботам.')
        ready = asyncio.get_running_loop().create_future()

        async def started(event):
            if event.is_private and event.sender_id == me.id and not ready.done():
                ready.set_result(await event.get_input_sender())

        bot.add_event_handler(started, events.NewMessage(incoming=True))
        print('\nОткройте @' + bot_me.username + ' и отправьте /start СЕЙЧАС. Ожидаю до 3 минут…', flush=True)
        try:
            owner_peer = await asyncio.wait_for(ready, timeout=180)
        finally:
            bot.remove_event_handler(started)
        await bot.send_message(owner_peer, '✅ Подключение проверено. Источники: только папка «' + title(folder) + '». Для запуска мониторинга откройте RUN.command.', parse_mode=None)
        values = {'TELEGRAM_API_ID': str(api_id), 'TELEGRAM_API_HASH': api_hash,
                  'TELEGRAM_BOT_TOKEN': token, 'TELEGRAM_OWNER_ID': str(me.id),
                  'TELEGRAM_FOLDER_ID': str(folder.id), 'TELEGRAM_FOLDER_NAME': title(folder)}
        save_values(values)
        print('\nНастройка сохранена локально. Откройте RUN.command для проверки, затем INSTALL_SERVICE.command для фонового запуска.')
    finally:
        await user.disconnect()
        await bot.disconnect()


if __name__ == '__main__':
    os.umask(0o077)
    logging.basicConfig(level=logging.CRITICAL)
    try:
        with single_instance():
            asyncio.run(setup())
    except (KeyboardInterrupt, EOFError):
        print('\nНастройка прервана.')
        raise SystemExit(1)
    except Exception as exc:
        message = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__
        print('Настройка не завершена: ' + message)
        print('Сессии сохранены; не удаляйте их. Можно повторить SETUP.command.')
        raise SystemExit(1)
