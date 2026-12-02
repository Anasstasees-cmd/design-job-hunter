"""Check explicit Telegram contacts for existence, never infer online activity."""
import re
import time
from telethon import errors, functions


def usernames(text):
    found = re.findall(r'(?<![\w.+-])@([a-zA-Z][a-zA-Z0-9_]{3,31})\b', text)
    for match in re.finditer(r'https?://(?:www\.)?t\.me/([a-zA-Z][a-zA-Z0-9_]{3,31})(?=[/?#\s]|$)', text):
        # A post URL is a source reference rather than a contact.
        if text[match.end():].startswith('/'):
            continue
        if match.group(1).lower() not in {'joinchat', 'addlist', 'share', 'proxy', 'socks'}:
            found.append(match.group(1))
    return list(dict.fromkeys(name.lower() for name in found))


class ContactChecker:
    def __init__(self, client):
        self.client = client
        self.cache = {}

    async def has_contact(self, text):
        names = usernames(text)
        if not names:
            # Replies via the original chat or external applications may be valid.
            return True
        now = time.monotonic()
        for name in names[:4]:
            cached = self.cache.get(name)
            if cached and cached[0] > now:
                if cached[1]:
                    return True
                continue
            try:
                result = await self.client(functions.contacts.ResolveUsernameRequest(name))
                peer_id = getattr(result.peer, 'user_id', None)
                if peer_id is not None:
                    valid = any(u.id == peer_id and not getattr(u, 'deleted', False) for u in result.users)
                else:
                    channel_id = getattr(result.peer, 'channel_id', None)
                    valid = any(c.id == channel_id for c in result.chats)
            except (errors.UsernameNotOccupiedError, errors.UsernameInvalidError):
                valid = False
            # Network/FloodWait errors propagate: they do not prove an invalid account.
            if len(self.cache) >= 1000:
                self.cache.clear()
            self.cache[name] = (now + (3600 if valid else 300), valid)
            if valid:
                return True
        return False
