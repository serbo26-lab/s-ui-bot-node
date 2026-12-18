"""Synthetic existing native GET routes for composed group-selection rehearsals."""

import httpx


class GroupServer:
    def __init__(self, *, count=1):
        self.names = [f"Exact group {index:02}" for index in range(count)]
        self.nodes = []
        self.policy = {"enabled": True, "default_limit": 0, "groups": []}
        self.calls, self.failure, self.detail_failure = [], False, False

    def change(self, index, **fields):
        name = self.names[index]
        if "name" in fields:
            self.names[index] = fields["name"]
        if "nodes" in fields:
            self.nodes = [
                {
                    "id": identifier,
                    "groups": [name],
                    "enable": True,
                    "assignment_mode": "node",
                    "agent_protocol": 2,
                    "template_target_version": 1,
                }
                for identifier in fields["nodes"]
            ]
        if "limit" in fields:
            self.policy["groups"] = [{"group": name, "limit": fields["limit"]}]

    def __call__(self, request):
        self.calls.append(request)
        assert request.method == "GET"
        assert request.headers["Token"] == "synthetic-native-token"
        path = request.url.path.split("/apiv2/", 1)[1]
        if self.failure or (self.detail_failure and path != "antiabuse/groups"):
            return httpx.Response(503, json={"success": False, "msg": "Synthetic failure"})
        if path == "antiabuse/groups":
            value = self.names
        elif path == "clients":
            value = {"clients": []}
        elif path == "nodes":
            value = {"nodes": self.nodes}
        elif path == "antiabuse/settings":
            value = self.policy
        else:
            raise AssertionError("Unexpected native route")
        return httpx.Response(200, json={"success": True, "msg": "", "obj": value})
