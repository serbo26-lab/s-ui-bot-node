"""Synthetic read-only panel transport for composed group-selection rehearsals."""

from copy import deepcopy

import httpx


class GroupServer:
    def __init__(self, fixture, *, count=1):
        self.capabilities = deepcopy(fixture["capabilities"])
        self.profiles = [
            {
                **deepcopy(fixture["profile"]),
                "id": f"profile-{index}",
                "name": f"Exact group {index}",
            }
            for index in range(count)
        ]
        self.calls, self.failure, self.detail_failure = [], False, False

    def __call__(self, request):
        self.calls.append(request)
        assert request.method == "GET"
        assert request.headers["Token"] == "synthetic-integration-token"
        path = request.url.path.split("/bot/v1/", 1)[1]
        if self.failure or (self.detail_failure and path.startswith("access-profiles/")):
            return httpx.Response(503, json={"error": {"code": "unavailable", "retryable": True}})
        if path == "capabilities":
            value = self.capabilities
        elif path == "access-profiles":
            after = request.url.params.get("cursor", "after-0")
            offset, limit = int(after.removeprefix("after-")), int(request.url.params["limit"])
            end = offset + limit
            value = {
                "items": self.profiles[offset:end],
                "next_cursor": "after-" + str(end) if end < len(self.profiles) else None,
            }
        else:
            identifier = path.removeprefix("access-profiles/")
            value = next((item for item in self.profiles if item["id"] == identifier), None)
            if value is None:
                return httpx.Response(
                    404, json={"error": {"code": "not_found", "retryable": False}}
                )
        return httpx.Response(200, json=value)
