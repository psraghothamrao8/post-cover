import asyncio, json, sys, time
import websockets
sys.path.insert(0, __file__.rsplit("\\", 1)[0])
from record import load16, BED, FRAME
import array

async def main():
    line = load16("officer_1.wav")
    print("line samples", len(line), "sec", len(line) / 16000, "peak", max(abs(x) for x in line))
    async with websockets.connect("ws://127.0.0.1:8765/ws/officer", max_size=None) as ws:
        async def recv():
            n = 0
            async for m in ws:
                if isinstance(m, bytes):
                    n += len(m)
                    if n == len(m): print("first agent audio at", round(time.time() - t0, 2))
                else:
                    print("text:", m[:300])
        t0 = time.time()
        rt = asyncio.create_task(recv())
        pos = 0
        for i in range(int(14 / 0.04)):
            out = array.array("h", [0] * FRAME)
            for j in range(FRAME):
                b = int(BED[(pos + j) % len(BED)] * 0.9)
                k = pos + j - 16000
                s = line[k] if 0 <= k < len(line) else 0
                out[j] = max(-32768, min(32767, b + s))
            pos += FRAME
            await ws.send(out.tobytes())
            await asyncio.sleep(0.04)
        await asyncio.sleep(5)
        rt.cancel()

asyncio.run(main())
