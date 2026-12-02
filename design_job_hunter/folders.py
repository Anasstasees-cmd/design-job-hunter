"""Only explicit members of one Telegram folder can become sources."""
from telethon import utils


class FolderError(ValueError):
    pass


def title(folder):
    value = getattr(folder, "title", "")
    return getattr(value, "text", value)


def filters_from(response):
    return response.filters if hasattr(response, "filters") else response


def find_folder(filters, folder_id=None, name="Orders"):
    candidates = [f for f in filters if getattr(f, "id", None) is not None
                  and (f.id == folder_id if folder_id is not None
                       else title(f).strip().casefold() == name.strip().casefold())]
    if len(candidates) != 1:
        raise FolderError("Папка не найдена или имя неоднозначно. Повторите SETUP.command.")
    return candidates[0]


def source_ids(folder, ignored=()):
    # Broad automatic type rules are deliberately unsupported: no accidental
    # expansion to every group/contact in the account.
    if any(getattr(folder, flag, False) for flag in
           ("contacts", "non_contacts", "groups", "broadcasts", "bots")):
        raise FolderError("В папке включены категории вроде «Все группы». "
                          "Оставьте в Orders только явно добавленные чаты.")
    included = {utils.get_peer_id(peer) for key in ("pinned_peers", "include_peers")
                for peer in (getattr(folder, key, None) or [])}
    excluded = {utils.get_peer_id(peer) for peer in
                (getattr(folder, "exclude_peers", None) or [])}
    return included - excluded - set(ignored)
