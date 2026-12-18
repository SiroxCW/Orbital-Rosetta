"""The one error type that ends a pipeline run."""


class PipelineError(Exception):
    """The run cannot go on. The text is one plain sentence for the user."""
