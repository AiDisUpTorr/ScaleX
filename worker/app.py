import os
import threading
import time
from flask import Flask, jsonify

app = Flask(__name__)

MAX_CONCURRENT = int(os.getenv("MAX_CONCURRENT", "5"))
WORK_SECONDS = float(os.getenv("WORK_SECONDS", "0.25"))
WORKER_ID = os.getenv("HOSTNAME", "worker-node")

semaphore = threading.Semaphore(MAX_CONCURRENT)
active_requests = 0
lock = threading.Lock()


@app.route("/health")
def health():
    with lock:
        current = active_requests
    return jsonify({
        "worker": WORKER_ID,
        "active_requests": current,
        "max_concurrent": MAX_CONCURRENT,
    })


@app.route("/work")
def work():
    global active_requests
    acquired = semaphore.acquire(blocking=True, timeout=5.0)
    if not acquired:
        return jsonify({"error": "Worker capacity timeout", "worker": WORKER_ID}), 503

    try:
        with lock:
            active_requests += 1
        start_ts = time.time()
        time.sleep(WORK_SECONDS)
        elapsed_ms = round((time.time() - start_ts) * 1000, 2)
        return jsonify({
            "status": "ok",
            "worker": WORKER_ID,
            "service_time_ms": elapsed_ms,
        })
    finally:
        with lock:
            active_requests -= 1
        semaphore.release()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, threaded=True)