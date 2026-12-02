from dataclasses import dataclass
from pathlib import Path
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Config:
    api_id: int
    api_hash: str
    bot_token: str
    owner_id: int
    folder_id: int
    folder_name: str


def load_config():
    values = dotenv_values(ROOT / '.env')
    try:
        config = Config(int(values['TELEGRAM_API_ID']), values['TELEGRAM_API_HASH'],
                        values['TELEGRAM_BOT_TOKEN'], int(values['TELEGRAM_OWNER_ID']),
                        int(values['TELEGRAM_FOLDER_ID']), values.get('TELEGRAM_FOLDER_NAME') or 'Orders')
        if config.api_id <= 0 or config.owner_id <= 0 or config.folder_id <= 0:
            raise ValueError()
        if not config.api_hash or not config.bot_token:
            raise ValueError()
        return config
    except (KeyError, TypeError, ValueError):
        raise ValueError('Нет корректной локальной настройки. Откройте SETUP.command.') from None
