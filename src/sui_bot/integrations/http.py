"""Bound decrypted response bodies before handing them to integration decoders."""

import httpx


class ResponseTooLarge(RuntimeError):
    def __init__(self, status: int) -> None:
        super().__init__("Response body exceeded its integration budget")
        self.status = status


async def response_bytes(response: httpx.Response, *, limit: int) -> bytearray:
    content = bytearray()
    async for chunk in response.aiter_bytes(chunk_size=16_384):
        if len(content) + len(chunk) > limit:
            raise ResponseTooLarge(response.status_code)
        content.extend(chunk)
    return content
