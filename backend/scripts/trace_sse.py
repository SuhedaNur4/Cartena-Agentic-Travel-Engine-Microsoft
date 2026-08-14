import asyncio
import httpx
import json

async def trace_sse():
    payload = {
        'destination': 'Tokyo',
        'destinations': ['Tokyo'],
        'duration_days': 1,
        'budget': 'medium',
        'interests': ['culture']
    }
    events = []
    print('Sending POST /api/v1/generate...')
    async with httpx.AsyncClient(timeout=300) as client:
        async with client.stream('POST', 'http://localhost:8000/api/v1/generate', json=payload) as resp:
            print(f'HTTP Status: {resp.status_code}')
            ct = resp.headers.get('content-type', 'unknown')
            print(f'Content-Type: {ct}')
            
            async for line in resp.aiter_lines():
                line = line.strip()
                if not line.startswith('data:'):
                    continue
                data = line[5:].strip()
                if not data:
                    continue
                try:
                    event = json.loads(data)
                    events.append(event)
                    etype = event.get('type')
                    print(f'  EVENT [{len(events):02d}]: type={etype!r:20} | keys={list(event.keys())}')
                    if etype == 'stage':
                        print(f'              STAGE: {event.get("name")}')
                    elif etype == 'context':
                        print(f'              CONTEXT: chunks={event.get("kb_chunks")} miss={event.get("kb_miss")}')
                    elif etype == 'chunk':
                        pass  # Too verbose
                    elif etype == 'done':
                        print(f'              DONE: id={event.get("id")}')
                        break
                    elif etype == 'error':
                        print(f'              ERROR: {event.get("message")}')
                        break
                except Exception as e:
                    print(f'  PARSE ERROR: {e} | raw: {data[:100]}')

    print(f'\nTotal events received: {len(events)}')
    stage_events = [e for e in events if e.get('type') == 'stage']
    print('Stages:', [e.get('name') for e in stage_events])

asyncio.run(trace_sse())
print('SSE trace complete.')
