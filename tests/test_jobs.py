from app.services.jobs import JobStore


def test_job_store_lifecycle(tmp_path) -> None:
    store = JobStore(str(tmp_path / "jobs.sqlite3"))
    job = store.create({"url": "https://youtube.com/playlist?list=PL123"})
    assert job["status"] == "queued"
    assert job["results"] == []

    store.update(job["job_id"], status="running", videos_found=3)
    running = store.get(job["job_id"])
    assert running["videos_found"] == 3

    recovered = store.list_recoverable()
    assert recovered[0]["status"] == "running"
    assert store.get(job["job_id"])["status"] == "queued"

    store.update(job["job_id"], status="partial", results_json=[{"video_id": "abc"}])
    retried = store.retry(job["job_id"])
    assert retried["attempt"] == 2
    assert retried["status"] == "queued"
    assert retried["results"] == []
