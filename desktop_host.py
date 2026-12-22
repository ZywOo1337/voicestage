"""Desktop-only launcher. Services started outside this window are never adopted."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path


async def serve():
    import app
    from aiohttp import web
    runner = web.AppRunner(app.create(native=True))
    await runner.setup()
    try:
        await web.TCPSite(runner, '127.0.0.1', app.PORT).start()
        # Only this new server inherits the window's private standard-input pipe.
        await asyncio.to_thread(sys.stdin.readline)
    finally:
        if app.SHOW.director:
            await app.SHOW.director.close()
        await runner.cleanup()


if __name__ == '__main__':
    if '--serve' in sys.argv:
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        asyncio.run(serve())
    else:
        import start_best
        os.environ['VOICE_QWEN_SIZE']='1.7B'
        os.environ['VOICE_ENGINE']='qwen'
        cmd,env=start_best.command(headless=True)
        folder=Path('runs/show')
        folder.mkdir(exist_ok=True,parents=True)
        with (folder/'desktop-service.log').open('w', encoding='utf8') as log:
            sys.exit(subprocess.call([cmd[0],'-u','desktop_host.py','--serve'],env=env,
                                     stdin=sys.stdin,stdout=log,stderr=log))
