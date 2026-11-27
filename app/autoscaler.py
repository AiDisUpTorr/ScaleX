import os
import docker
from db import log_event

WORKER_IMAGE = os.getenv("WORKER_IMAGE", "writer-worker")
SIM_NETWORK = os.getenv("SIM_NETWORK", "writer_sim-net")
MAX_WORKERS = int(os.getenv("MAX_WORKERS", "5"))
MIN_WORKERS = int(os.getenv("MIN_WORKERS", "1"))


def get_docker_client():
    return docker.from_env()


def list_scaled_workers():
    client = get_docker_client()
    return client.containers.list(filters={"label": "sim_role=scaled_worker"})


def active_worker_count() -> int:
    return 1 + len(list_scaled_workers())


def apply_scaling_rule(autoscaling_enabled: bool, avg_queue_delay_ms: float, actor: str = "autoscaler"):
    if not autoscaling_enabled:
        return active_worker_count(), "Autoscaling disabled"

    client = get_docker_client()
    scaled = list_scaled_workers()
    total_workers = 1 + len(scaled)

    if avg_queue_delay_ms > 450.0 and total_workers < MAX_WORKERS:
        container = client.containers.run(
            WORKER_IMAGE,
            detach=True,
            network=SIM_NETWORK,
            labels={"sim_role": "scaled_worker"},
            environment={"MAX_CONCURRENT": "5", "WORK_SECONDS": "0.25"},
        )
        new_total = total_workers + 1
        log_event(
            "SCALE_OUT",
            actor,
            f"Spawned worker {container.short_id} (queue delay {avg_queue_delay_ms:.1f} ms). Active workers: {new_total}",
        )
        return new_total, f"Scaled OUT to {new_total} workers"

    if avg_queue_delay_ms < 120.0 and total_workers > MIN_WORKERS and scaled:
        victim = scaled[-1]
        victim.stop(timeout=3)
        victim.remove()
        new_total = total_workers - 1
        log_event(
            "SCALE_IN",
            actor,
            f"Stopped worker {victim.short_id} (queue delay {avg_queue_delay_ms:.1f} ms). Active workers: {new_total}",
        )
        return new_total, f"Scaled IN to {new_total} workers"

    return total_workers, f"Steady at {total_workers} workers"