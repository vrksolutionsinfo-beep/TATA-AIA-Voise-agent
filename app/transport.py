"""Provider-neutral PCM conversion for future stream adapters and audio fixtures."""

import audioop
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class TransportMetadata:
    session_id: str
    trusted_number: str | None = None


class PCMConverter:
    def __init__(self, source_rate, target_rate):
        self.source_rate, self.target_rate = source_rate, target_rate
        self.state = None

    def convert(self, block, codec: Literal["pcm16", "mulaw", "alaw"] = "pcm16"):
        if codec == "mulaw":
            block = audioop.ulaw2lin(block, 2)
        elif codec == "alaw":
            block = audioop.alaw2lin(block, 2)
        elif codec != "pcm16":
            raise ValueError("Unknown codec")
        output, self.state = audioop.ratecv(
            block, 2, 1, self.source_rate, self.target_rate, self.state
        )
        return output
