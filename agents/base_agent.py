import logging
from datetime import datetime

logging.basicConfig(
    format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
    level=logging.INFO,
)


class BaseAgent:
    """
    All BhaavSpy agents inherit from this.
    Enforces a simple contract: agents implement run() and return
    a list of result dicts. The orchestrator calls run() and handles
    passing results to the next agent in the pipeline.
    """

    # False for agents that store their own data and return nothing to pass on.
    feeds_pipeline = True

    def __init__(self):
        self.name = self.__class__.__name__
        self.logger = logging.getLogger(self.name)
        self.started_at = None
        self.finished_at = None

    def run(self, input_data=None):
        """Override in subclass. Return a list of result dicts."""
        raise NotImplementedError

    def execute(self, input_data=None):
        """Wrapper called by the orchestrator — logs timing, catches errors."""
        self.started_at = datetime.utcnow()
        self.logger.info("Starting...")
        try:
            result = self.run(input_data)
            self.finished_at = datetime.utcnow()
            elapsed = (self.finished_at - self.started_at).total_seconds()
            self.logger.info(f"Done in {elapsed:.1f}s — {len(result) if result else 0} items.")
            return result
        except Exception as e:
            self.logger.error(f"Failed: {e}", exc_info=True)
            return []
