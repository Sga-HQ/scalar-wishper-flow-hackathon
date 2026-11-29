"""Run INSIDE the Compose app: no keys, external requests or AI quota needed."""
import asyncio
import json
from pathlib import Path
from urllib.request import urlopen

import websockets

BASE = 'http://localhost:3000'


def get(path):
    with urlopen(BASE + path, timeout=10) as response:
        assert response.status == 200, (path, response.status)
        return response.read().decode()


async def main():
    assert not Path('/app/.env').exists(), 'Real .env must not be copied into image'
    assert 'language-welcome' in get('/'), 'Expected app main screen'
    for path in ['/app.js', '/live.js', '/locales.js', '/history.js', '/styles.css',
                 '/static/microphone.js', '/static/playback.js']:
        assert get(path).strip(), path
    status = json.loads(get('/status'))
    assert status['configured'] is False, 'Voice must be unconfigured in this check'
    assert status['text_configured'] is False, 'Text must be unconfigured in this check'
    for route in ['voice', 'chat']:
        async with websockets.connect(
            f'ws://localhost:3000/{route}', origin=BASE, open_timeout=10
        ) as socket:
            message = json.loads(await asyncio.wait_for(socket.recv(), timeout=10))
            assert message.get('code') == 'key_not_set', (route, message.get('code'))
    print('PASS: Docker main screen, all UI/audio assets and both missing-key responses.')


if __name__ == '__main__':
    asyncio.run(main())
