# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run an allowlisted document conversion in a child without blocking the workspace API."""

import os, sys, time, tempfile, subprocess
from tasks import F, require
from flows import write_new


def process(tool, operations):
    from flows import transform, steps

    require(tool in operations, "Unknown tool.")
    stdout = sys.stdout.buffer
    sys.stdout = sys.stderr
    with F.read(sys.stdin.buffer.read()) as doc:
        raw, text, _ = transform(doc, steps(operations[tool]), {})
    payload = text if text is not None else raw
    require(len(payload) < 40000000, "Output exceeds 40 MB.")
    stdout.write(payload)
    stdout.flush()


class Runner:
    def __init__(self, space):
        self.space = space
        self.active = None

    def finish(self, key, status):
        job = self.space.jobs[key]
        job["status"] = status
        self.space.record(job["owner"], status, job["index"], id=key, tool=job["tool"])

    def start(self, key, job):
        require(job["tool"] in self.space.tools, "Tool unavailable.")
        out = tempfile.TemporaryFile()
        try:
            with tempfile.TemporaryFile() as src:
                src.write(self.space.docs[job["index"]]["raw"])
                src.seek(0)
                proc = subprocess.Popen(
                    [
                        sys.executable,
                        "-B",
                        "-u",
                        str(F.root / "hub.py"),
                        "--worker",
                        job["tool"],
                    ],
                    stdin=src,
                    stdout=out,
                    stderr=subprocess.DEVNULL,
                    cwd=F.root,
                    creationflags=0x08000000 if F.win else 0,
                )
            self.active = (key, proc, out, time.monotonic())
        except Exception:
            out.close()
            raise
        self.finish(key, "Running")

    def cancel(self, key):
        job = self.space.jobs[key]
        require(
            job["status"] in ("Queued", "Running"),
            "Only queued or running jobs can be cancelled.",
        )
        if self.active and self.active[0] == key:
            _, proc, out, _ = self.active
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            self.active = None
            out.close()
        self.finish(key, "Cancelled")

    def close(self):
        for key, job in list(self.space.jobs.items()):
            if job["status"] in ("Queued", "Running"):
                self.cancel(key)

    def step(self):
        if self.active:
            key, proc, out, started = self.active
            job = self.space.jobs[key]
            if (
                job["owner"] not in self.space.keys
                or time.monotonic() - started > 600
                or self.space.expiry <= time.monotonic()
            ):
                self.cancel(key)
                return
            if proc.poll() is None:
                return
            self.active = None
            try:
                require(proc.returncode == 0, "Document job failed.")
                out.seek(0)
                raw = out.read(40000001)
                require(len(raw) < 40000000, "Output exceeds the size limit.")
                text = job["tool"] == "Extract text"
                require(text or raw.startswith(b"%PDF"), "Invalid converted document.")
                job["file"] = write_new(
                    self.space.dest, "Job-" + key + (".txt" if text else ".pdf"), raw
                )
            except Exception:
                self.finish(key, "Failed")
            else:
                self.finish(key, "Done")
            finally:
                out.close()
            return
        for key, job in self.space.jobs.items():
            if job["status"] != "Queued":
                continue
            if (
                job["owner"] not in self.space.keys
                or self.space.expiry <= time.monotonic()
            ):
                self.cancel(key)
                continue
            try:
                self.start(key, job)
            except Exception:
                self.finish(key, "Failed")
            break
