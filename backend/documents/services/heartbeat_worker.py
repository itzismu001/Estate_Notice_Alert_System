import logging
from threading import Event, Thread

from django.db import DatabaseError
from django.db import close_old_connections, connections

from documents.services.processing_heartbeat import (
    DEFAULT_HEARTBEAT_INTERVAL,
    refresh_processing_heartbeat,
)


logger = logging.getLogger(__name__)


class ProcessingHeartbeatWorker:

    def __init__(
        self,
        document_id,
        job_id,
        execution_token,
        interval=DEFAULT_HEARTBEAT_INTERVAL,
    ):
        if interval <= 0:
            raise ValueError(
                "Heartbeat interval must be positive."
            )

        self.document_id = document_id
        self.job_id = job_id
        self.execution_token = execution_token
        self.interval = interval

        self.stop_event = Event()
        self.ownership_lost = Event()
        self.thread = None

    def _run(self):
        try:
            while not self.stop_event.wait(self.interval):

                try:
                    close_old_connections()

                    refreshed = refresh_processing_heartbeat(
                        document_id=self.document_id,
                        job_id=self.job_id,
                        execution_token=self.execution_token,
                    )

                    if not refreshed:
                        self.ownership_lost.set()
                        break

                except DatabaseError as error:
                    logger.error(
                        "Heartbeat database failure for job %s (%s)",
                        self.job_id,
                        type(error).__name__,
                    )

                finally:
                    connections.close_all()

        finally:
            connections.close_all()

    def start(self):
        if self.thread is not None:
            raise RuntimeError(
                "Heartbeat worker already started."
            )

        self.thread = Thread(
            target=self._run,
            name=f"processing-heartbeat-{self.job_id}",
            daemon=True,
        )

        self.thread.start()
        return self

    def stop(self, timeout=5):
        self.stop_event.set()

        if self.thread is not None:
            self.thread.join(timeout=timeout)

            if self.thread.is_alive():
                logger.warning(
                    "Heartbeat shutdown timed out for job %s",
                    self.job_id,
                )
                return False

        return True

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc_value, traceback):
        self.stop()
        return False
