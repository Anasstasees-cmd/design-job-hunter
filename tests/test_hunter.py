import asyncio
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from telethon import types, errors
from design_job_hunter.classify import classify, fingerprint
from design_job_hunter.contacts import ContactChecker, usernames
from design_job_hunter.folders import source_ids, find_folder, FolderError
from design_job_hunter.store import Store
from design_job_hunter.app import Monitor, truncate

JOB = 'Ищем UX/UI дизайнера для разработки сайта. Пишите @contact_test'

class ClassifierTests(unittest.TestCase):
    def test_target_requests(self):
        for text in [JOB, 'Нужен веб-дизайнер для сайта компании', 'Ищу специалиста: сделать лендинг на Tilda', 'Нужно оформить презентацию для компании', 'Нужен графический дизайнер для логотипа', 'Нужно сверстать гайд для клиентов', 'Ищем дизайн для Instagram']:
            with self.subTest(text=text): self.assertIsNotNone(classify(text))

    def test_irrelevant(self):
        for text in ['Ищу работу веб-дизайнером. Моё портфолио', 'Предлагаю свои услуги: разработка сайтов', 'Ищем менеджера, который ведет сайт компании', 'Нужен дизайнер интерьера квартиры', 'Нужен веб-дизайнер. Работа в офисе', 'Подборка вакансий: нужен веб-дизайнер', 'Ищем Python-разработчика для сайта', 'Нужно написать гайд по налогам']:
            with self.subTest(text=text): self.assertIsNone(classify(text))

    def test_normalized_duplicates(self):
        self.assertEqual(fingerprint('  Нужен\nДИЗАЙНЕР '), fingerprint('нужен дизайнер'))

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.path = Path(self.tmp.name)/'test.db'; self.store = Store(self.path)
    def tearDown(self): self.store.close(); self.tmp.cleanup()
    def test_duplicates_and_restart(self):
        self.assertTrue(self.store.enqueue(-1, 1, JOB, 'notification'))
        self.assertFalse(self.store.enqueue(-2, 2, JOB.upper(), 'notification'))
        self.assertFalse(self.store.enqueue(-1, 1, 'other text', 'notification'))
        self.store.close(); self.store = Store(self.path)
        self.assertEqual(self.store.count(), 1)
        self.assertEqual(self.store.original(self.store.pending()[0]), JOB)
    def test_delivery_clears_text_retains_digest(self):
        self.store.enqueue(-1,1,JOB,'notification'); item = self.store.pending()[0]; self.store.delivered(item)
        self.assertEqual(self.store.count(),0)
        self.assertEqual(self.store.db.execute('SELECT body, original FROM outbox').fetchone(), ('',''))
        self.assertFalse(self.store.enqueue(-2,3,JOB,'notification'))
    def test_discard(self):
        self.store.enqueue(-1,1,JOB,'body'); self.store.discard(self.store.pending()[0]); self.assertEqual(self.store.count(),0)
    def test_old_schema_migration(self):
        self.store.close(); self.path.unlink()
        db = sqlite3.connect(self.path)
        db.execute('CREATE TABLE outbox (id INTEGER PRIMARY KEY, chat_id INTEGER, message_id INTEGER, digest TEXT UNIQUE, body TEXT, sent INTEGER DEFAULT 0, created REAL, UNIQUE(chat_id,message_id))'); db.commit(); db.close()
        self.store = Store(self.path); self.assertTrue(self.store.enqueue(-1,1,JOB,'body'))
        self.assertEqual(self.store.original(1), JOB)

class FolderTests(unittest.TestCase):
    def test_explicit_and_excluded(self):
        f=NS(include_peers=[types.PeerUser(1),types.PeerUser(2)],pinned_peers=[types.PeerUser(3)],exclude_peers=[types.PeerUser(2)])
        self.assertEqual(source_ids(f, (1,)), {3})
    def test_broad_folders_rejected(self):
        with self.assertRaises(FolderError): source_ids(NS(broadcasts=True))
    def test_folder_id_and_title(self):
        f=NS(id=4,title=NS(text='Orders')); self.assertIs(find_folder([f],4),f)
        self.assertIs(find_folder([f],name='orders'),f)
        with self.assertRaises(FolderError): find_folder([f],5)

class ContactTests(unittest.IsolatedAsyncioTestCase):
    def test_contact_parsing(self):
        self.assertEqual(usernames('test@example.com @Contact_Test https://t.me/channel_test/42 https://t.me/contact_test'), ['contact_test'])
    async def test_resolve_cache(self):
        client=AsyncMock(return_value=NS(peer=NS(user_id=1),users=[NS(id=1,deleted=False)]))
        c=ContactChecker(client)
        self.assertTrue(await c.has_contact(JOB)); self.assertTrue(await c.has_contact(JOB)); self.assertEqual(client.await_count,1)
    async def test_missing_contact(self):
        c=ContactChecker(AsyncMock(side_effect=errors.UsernameNotOccupiedError(None)))
        self.assertFalse(await c.has_contact(JOB)); self.assertTrue(await c.has_contact('Отклик через форму'))
    async def test_network_error_is_not_invalid(self):
        c=ContactChecker(AsyncMock(side_effect=ConnectionError()))
        with self.assertRaises(ConnectionError): await c.has_contact(JOB)

class MonitorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.store=Store(Path(self.tmp.name)/'test.db')
        self.bot=NS(send_message=AsyncMock()); self.user=AsyncMock()
        self.m=Monitor(NS(owner_id=1,folder_id=4,folder_name='Orders'),self.user,self.bot,self.store)
        self.m.ready=True; self.m.updated=time.monotonic(); self.m.sources={-10042}; self.m.names={-10042:'Source'}; self.m.owner_peer=1
        self.m.contacts.has_contact=AsyncMock(return_value=True)
    async def asyncTearDown(self): self.store.close(); self.tmp.cleanup()
    def event(self,text=JOB,chat_id=-10042):
        return NS(chat_id=chat_id,raw_text=text,id=5,get_chat=AsyncMock(return_value=NS(username='source_test')))
    async def cycle(self):
        async def stop(_): raise asyncio.CancelledError()
        with patch('design_job_hunter.app.asyncio.sleep', side_effect=stop):
            with self.assertRaises(asyncio.CancelledError): await self.m.delivery_loop()
    async def test_incoming_to_notification(self):
        await self.m.message(self.event()); self.assertEqual(self.store.count(),1)
        await self.cycle(); self.bot.send_message.assert_awaited_once(); self.assertEqual(self.store.count(),0)
    async def test_unknown_source_ignored(self):
        await self.m.message(self.event(chat_id=-99)); self.assertEqual(self.store.count(),0)
    async def test_contact_failure_retained_and_retried(self):
        self.m.contacts.has_contact.side_effect=[ConnectionError(),True]
        await self.m.message(self.event()); self.assertEqual(self.store.count(),1)
        await self.cycle(); self.assertEqual(self.store.count(),0)
    async def test_failed_delivery_stays_pending(self):
        await self.m.message(self.event()); self.bot.send_message.side_effect=ConnectionError()
        await self.cycle(); self.assertEqual(self.store.count(),1)
    async def test_removed_source_discarded(self):
        await self.m.message(self.event()); self.m.sources.clear(); await self.cycle()
        self.bot.send_message.assert_not_awaited(); self.assertEqual(self.store.count(),0)
    async def test_folder_change_during_contact_check(self):
        await self.m.message(self.event())
        async def invalidate(_): self.m.ready=False; return True
        self.m.contacts.has_contact.side_effect=invalidate
        await self.cycle(); self.bot.send_message.assert_not_awaited(); self.assertEqual(self.store.count(),1)
    async def test_owner_only_commands(self):
        e=NS(sender_id=2,is_private=True,raw_text='/status',respond=AsyncMock())
        await self.m.command(e); e.respond.assert_not_awaited()
    async def test_stale_snapshot(self):
        self.m.updated=time.monotonic()-121; await self.m.message(self.event()); self.assertEqual(self.store.count(),0)
    async def test_refresh_failure_closes_sources(self):
        self.user.side_effect=ConnectionError(); await self.m.refresh(); self.assertFalse(self.m.ready); self.assertEqual(self.m.sources,set())

class EncodingTests(unittest.TestCase):
    def test_utf16_limits(self):
        self.assertEqual(truncate('😀😀',3),'😀'); self.assertLessEqual(len(truncate('😀'*3000,3000).encode('utf-16-le')),6000)

if __name__ == '__main__': unittest.main()
