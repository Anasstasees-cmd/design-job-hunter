#!/usr/bin/env python3
"""Install or stop the user's macOS service after local setup."""
import argparse
import os
import plistlib
import subprocess
import sys
from design_job_hunter.config import ROOT, load_config
from design_job_hunter.runtime import single_instance

LABEL = 'com.designjob.monitor'
DOMAIN = 'gui/' + str(os.getuid())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['install', 'stop', 'status'])
    args = parser.parse_args()
    target = DOMAIN + '/' + LABEL
    if args.action == 'status':
        return subprocess.run(['launchctl', 'print', target]).returncode
    if args.action == 'stop':
        return subprocess.run(['launchctl', 'bootout', target]).returncode
    load_config()
    # Never install over an active instance. User can stop the service explicitly.
    if subprocess.run(['launchctl', 'print', target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        raise RuntimeError('Служба уже загружена. Сначала STOP_SERVICE.command.')
    with single_instance():
        python = ROOT / '.venv/bin/python'
        if not python.is_file():
            raise RuntimeError('Сначала SETUP.command.')
        if not (ROOT / 'data/account.session').is_file() or not (ROOT / 'data/bot.session').is_file():
            raise RuntimeError('Нет локальных сессий; сначала SETUP.command.')
        logs = ROOT / 'logs'
        logs.mkdir(mode=0o700, exist_ok=True)
        agent_dir = os.path.expanduser('~/Library/LaunchAgents')
        os.makedirs(agent_dir, exist_ok=True)
        agent = os.path.join(agent_dir, LABEL + '.plist')
        # Preserve the old job configuration locally, outside the repository.
        if os.path.exists(agent):
            backup = agent + '.before-folder-only'
            if not os.path.exists(backup):
                with open(agent, 'rb') as old, open(backup, 'xb') as copy:
                    copy.write(old.read())
        config = {'Label': LABEL, 'ProgramArguments': [str(python), str(ROOT / 'vacancy_monitor.py')],
                  'WorkingDirectory': str(ROOT), 'RunAtLoad': True,
                  'KeepAlive': {'SuccessfulExit': False}, 'ThrottleInterval': 60,
                  'StandardOutPath': str(logs / 'output.log'),
                  'StandardErrorPath': str(logs / 'error.log'), 'Umask': 63}
        with open(agent, 'wb') as stream:
            plistlib.dump(config, stream)
    subprocess.run(['launchctl', 'bootstrap', DOMAIN, agent], check=True)
    print('Служба установлена. Проверьте /status в боте и logs/error.log.')
    print('Mac должен быть включён, не спать и иметь доступ к Telegram.')
    return 0


if __name__ == '__main__':
    os.umask(0o077)
    try:
        sys.exit(main())
    except (RuntimeError, ValueError) as exc:
        print(str(exc))
        sys.exit(1)
