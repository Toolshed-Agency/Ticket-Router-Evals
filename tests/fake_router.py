"""A router for the CLI tests: one model call per ticket, parsed strictly (plan Task 9)."""

from pydantic import ValidationError

from harness.contracts import InvalidOutput
from harness.messages import Message, ModelRequest
from harness.model import ModelClient
from harness.parsing import strict_json_object
from router.schema import RouterOutput, Ticket


class FakeRouter:
    name = "fake"
    prompt_sha256 = "a" * 64

    def __init__(self, client: ModelClient) -> None:
        self.client = client

    def predict(self, ticket: Ticket) -> RouterOutput:
        request = ModelRequest(
            messages=(Message("user", f"{ticket.id}\n{ticket.subject}\n{ticket.body}"),),
            max_output_tokens=800,
        )
        text = self.client.generate(request).text
        try:
            return RouterOutput.model_validate(strict_json_object(text))
        except (ValueError, ValidationError) as e:
            raise InvalidOutput(text) from e


class SwitchedRouter(FakeRouter):
    """A router with switches, for `--switch name=off`."""

    def __init__(self, client: ModelClient, switches_off: frozenset[str] = frozenset()) -> None:
        super().__init__(client)
        self.name = "switched"
        self.switches_off = switches_off


class BadHashRouter(FakeRouter):
    prompt_sha256 = "not a hash"


class NamelessRouter:
    """A router with no `name`, which provenance and the run id need."""

    predict = FakeRouter.predict

    def __init__(self, client: ModelClient) -> None:
        self.client = client


class BlankNameRouter(FakeRouter):
    name = "  "
