"""Owner-scoped shared preview queue. A lost parser lease can be reclaimed."""

import base64
import json
import logging
from uuid import uuid4

from fastapi import HTTPException

from .import_queue import ImportQueue

logger = logging.getLogger(__name__)


class SharedQueue(ImportQueue):
    _enforce_local_cap = False
    _keep_completed = False

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.table = "uth_library.previews" if getattr(store, "postgres", False) else "uth_sync.previews"
        self.worker = uuid4().hex

    def _save(self, job, files, defaults=None):
        record = {
            k: job[k]
            for k in (
                "id",
                "owner",
                "target",
                "state",
                "files",
                "completed",
                "deadline",
                "preview",
                "error",
            )
            if k in job
        }
        record["defaults"] = defaults
        record["data"] = {i: base64.b64encode(raw).decode() for i, raw in files.items()}
        blob = json.dumps(record, ensure_ascii=False).encode()
        with self.store.transaction() as pg:
            if job["state"] == "queued":
                pg.execute("SELECT pg_advisory_xact_lock(417206)")
                total, own = pg.execute(
                    f"SELECT count(*),count(*) FILTER(WHERE owner=%s) FROM {self.table} WHERE deadline>extract(epoch FROM now())",
                    (job["owner"],),
                ).fetchone()
                if total >= 24 or own >= 5:
                    raise HTTPException(429, "Hàng đợi xem trước đã đầy.")
                pg.execute(
                    f"INSERT INTO {self.table} VALUES(%s,%s,%s,%s,%s,%s,now()+interval '90 seconds')",
                    (
                        job["id"],
                        job["owner"],
                        job["target"],
                        job["deadline"],
                        blob,
                        self.worker,
                    ),
                )
            else:
                pg.execute(
                    f"UPDATE {self.table} SET record=%s,deadline=%s,lease=NULL WHERE id=%s AND worker=%s",
                    (blob, job["deadline"], job["id"], self.worker),
                )

    def recover(self):
        with self.lock:
            pending = [
                k
                for k, j in self.jobs.items()
                if j.get("future") and not j["future"].done()
            ]
        with self.store.transaction() as pg:
            pg.execute(
                f"UPDATE {self.table} SET lease=now()+interval '90 seconds' WHERE worker=%s AND lease IS NOT NULL AND id=ANY(%s)",
                (self.worker, pending),
            )
            jobs = pg.execute(
                f"""UPDATE {self.table} SET worker=%s,lease=now()+interval '90 seconds'
                WHERE lease<now() AND deadline>extract(epoch FROM now()) RETURNING record""",
                (self.worker,),
            ).fetchall()
        decoded = []
        for (blob,) in jobs:
            try:
                job = json.loads(blob)
                if not isinstance(job, dict):
                    raise TypeError("Invalid preview payload")
                raw = job.pop("data")
                defaults = job.pop("defaults")
                if not isinstance(raw, dict) or not isinstance(job.get("files"), list):
                    raise TypeError("Invalid preview data")
                files = [
                    (name, base64.b64decode(raw[str(i)], validate=True))
                    for i, name in enumerate(job["files"])
                ]
                job["pdfs"] = {
                    i: data
                    for i, (name, data) in enumerate(files)
                    if name.lower().endswith(".pdf")
                }
                job_id = job["id"]
                target = job["target"]
            except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
                logger.warning(
                    "shared_preview_decode_failed",
                    extra={"error_type": type(exc).__name__},
                )
                continue
            decoded.append((job_id, job, files, target, defaults))
        if decoded:
            with self.lock:
                for job_id, job, files, target, defaults in decoded:
                    if job_id in self.jobs:
                        continue
                    self.jobs[job_id] = job
                    job["future"] = self.pool.submit(
                        self._run,
                        job,
                        files,
                        {"target": target, "defaults": defaults},
                    )
                self._schedule()

    def list_jobs(self, owner, target):
        with self.store.transaction() as pg:
            rows = pg.execute(
                f"SELECT record FROM {self.table} WHERE owner=%s AND target=%s AND deadline>extract(epoch FROM now()) ORDER BY deadline DESC",
                (owner, target),
            )
            return [
                {
                    k: v
                    for k, v in json.loads(blob).items()
                    if k in ("id", "files", "state", "completed", "error", "deadline")
                }
                for (blob,) in rows
            ]

    def access(self, owner, key, *, remove=False, pdf=None):
        with self.store.transaction() as pg:
            condition = (
                " WHERE owner=%s AND id=%s AND deadline>extract(epoch FROM now())"
            )
            sql = (
                f"DELETE FROM {self.table}" + condition + " RETURNING id"
                if remove
                else f"SELECT record FROM {self.table}" + condition
            )
            row = pg.execute(sql, (owner, key)).fetchone()
        if not row:
            raise HTTPException(404, "Tác vụ không tồn tại hoặc đã hết hạn.")
        if remove:
            with self.lock:
                if key in self.jobs:
                    self._remove(key)
            return {"ok": True}
        job = json.loads(row[0])
        if job["state"] != "ready":
            raise HTTPException(409, "Chưa có kết quả xem trước.")
        if pdf is not None:
            if str(pdf) not in job["data"]:
                raise HTTPException(404, "Không có tệp PDF này.")
            return base64.b64decode(job["data"][str(pdf)])
        return job["preview"]
