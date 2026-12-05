import logging
import math

from threading import Event, Thread

from django.db import DatabaseError
from django.db import close_old_connections, connections

from collection.services.collection_heartbeat import (
    DEFAULT_HEARTBEAT_INTERVAL,
    refresh_collection_heartbeat,
)


logger = logging.getLogger(__name__)


class CollectionHeartbeatWorker:

    def __init__(
        self,
        collection_run_id,
        execution_token,
        interval=DEFAULT_HEARTBEAT_INTERVAL,
    ):

        if (
            isinstance(interval, bool)
            or not isinstance(interval, (int, float))
            or not math.isfinite(interval)
            or interval <= 0
        ):

            raise ValueError(
                "Heartbeat interval must be positive and finite."
            )

        self.collection_run_id = collection_run_id
        self.execution_token = execution_token
        self.interval = interval

        self.stop_event = Event()
        self.ownership_lost = Event()
        self.thread = None

    def _run(self):

        try:

            while not self.stop_event.wait(
                self.interval
            ):

                try:

                    close_old_connections()

                    refreshed = (
                        refresh_collection_heartbeat(
                            collection_run_id=(
                                self.collection_run_id
                            ),
                            execution_token=(
                                self.execution_token
                            ),
                        )
                    )

                    if not refreshed:

                        self.ownership_lost.set()

                        break

                except DatabaseError as error:

                    logger.error(
                        "Collection heartbeat database "
                        "failure for run %s (%s)",
                        self.collection_run_id,
                        type(error).__name__,
                    )

                finally:

                    connections.close_all()

        finally:

            connections.close_all()

    def start(self):

        if self.thread is not None:

            raise RuntimeError(
                "Collection heartbeat worker "
                "already started."
            )

        if self.stop_event.is_set():

            raise RuntimeError(
                "Collection heartbeat worker "
                "has already been stopped."
            )

        self.thread = Thread(
            target=self._run,
            name=(
                "collection-heartbeat-"
                f"{self.collection_run_id}"
            ),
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
                    "Collection heartbeat shutdown "
                    "timed out for run %s",
                    self.collection_run_id,
                )

                return False

        return True

    def __enter__(self):

        return self.start()

    def __exit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):

        self.stop()

        return False
