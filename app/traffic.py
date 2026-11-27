import asyncio
import time
import httpx


async def _single_request(client: httpx.AsyncClient, url: str, expected_service_ms: float):
    t0 = time.perf_counter()
    try:
        resp = await client.get(url, timeout=8.0)
        total_ms = (time.perf_counter() - t0) * 1000.0
        queue_delay_ms = max(0.0, total_ms - expected_service_ms)
        return {
            "status": resp.status_code,
            "total_ms": total_ms,
            "queue_delay_ms": queue_delay_ms,
        }
    except Exception:
        total_ms = (time.perf_counter() - t0) * 1000.0
        return {"status": 503, "total_ms": total_ms, "queue_delay_ms": total_ms}


async def run_wave(target_url: str, total_requests: int, concurrency: int, expected_service_ms: float = 250.0):
    limits = httpx.Limits(max_connections=concurrency * 2, max_keepalive_connections=concurrency)
    sem = asyncio.Semaphore(concurrency)

    async def bounded_req(client):
        async with sem:
            return await _single_request(client, target_url, expected_service_ms)

    start = time.perf_counter()
    async with httpx.AsyncClient(limits=limits) as client:
        tasks = [asyncio.create_task(bounded_req(client)) for _ in range(total_requests)]
        results = await asyncio.gather(*tasks)
    duration_s = max(0.01, time.perf_counter() - start)

    ok_count = sum(1 for r in results if r["status"] == 200)
    avg_queue_ms = sum(r["queue_delay_ms"] for r in results) / len(results)
    avg_total_ms = sum(r["total_ms"] for r in results) / len(results)
    achieved_rps = len(results) / duration_s

    return {
        "total_requests": total_requests,
        "success_count": ok_count,
        "duration_s": round(duration_s, 2),
        "achieved_rps": round(achieved_rps, 2),
        "avg_queue_delay_ms": round(avg_queue_ms, 2),
        "avg_total_ms": round(avg_total_ms, 2),
    }


def simulate_traffic(target_url: str, profile: str):
    if profile == "low":
        return asyncio.run(run_wave(target_url, total_requests=15, concurrency=3))
    return asyncio.run(run_wave(target_url, total_requests=90, concurrency=30))