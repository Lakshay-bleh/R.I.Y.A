from riya.tools.api import ToolAPI
from riya.tools.builtin.network import (
    NetworkTool,
    create_network_tools,
)
from riya.tools.registry import ToolRegistry
from riya.tools.safety import (
    RiskLevel,
    is_dangerous,
    risk_of,
)
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

class LocalNetworkHandler(BaseHTTPRequestHandler):

    def do_GET(self):
        body = b"RIYA network test"

        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/plain",
        )
        self.send_header(
            "Content-Length",
            str(len(body)),
        )
        self.end_headers()

        self.wfile.write(body)

    def do_HEAD(self):
        self.send_response(200)
        self.send_header(
            "Content-Type",
            "text/plain",
        )
        self.end_headers()

    def log_message(self, *args):
        pass


def start_test_server():
    server = HTTPServer(
        ("127.0.0.1", 0),
        LocalNetworkHandler,
    )

    thread = threading.Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    return server

def test_network_tool_exists():
    network = NetworkTool()

    assert network is not None


def test_url_validation_rejects_empty():
    network = NetworkTool()

    try:
        network.get("")
        assert False
    except ValueError:
        assert True


def test_url_validation_rejects_non_http():
    network = NetworkTool()

    try:
        network.get(
            "ftp://example.com"
        )
        assert False
    except ValueError:
        assert True


def test_url_validation_rejects_non_string():
    network = NetworkTool()

    try:
        network.get(123)
        assert False
    except TypeError:
        assert True


def test_timeout_rejects_zero():
    network = NetworkTool()

    try:
        network.get(
            "https://example.com",
            timeout=0,
        )
        assert False
    except ValueError:
        assert True


def test_timeout_rejects_negative():
    network = NetworkTool()

    try:
        network.get(
            "https://example.com",
            timeout=-1,
        )
        assert False
    except ValueError:
        assert True


def test_timeout_rejects_string():
    network = NetworkTool()

    try:
        network.get(
            "https://example.com",
            timeout="10",
        )
        assert False
    except ValueError:
        assert True


def test_create_network_tools():
    tools = create_network_tools()

    assert len(tools) == 2

    names = [
        tool.name
        for tool in tools
    ]

    assert names == [
        "network.get",
        "network.head",
    ]


def test_network_tools_have_network_category():
    tools = create_network_tools()

    assert all(
        tool.metadata.category == "network"
        for tool in tools
    )


def test_network_tools_have_network_capability():
    tools = create_network_tools()

    assert all(
        tool.metadata.has_capability(
            "network"
        )
        for tool in tools
    )


def test_network_tools_are_moderate_risk():
    tools = create_network_tools()

    for tool in tools:
        assert (
            tool.metadata.risk
            == "moderate"
        )

        assert (
            risk_of(tool)
            == RiskLevel.MODERATE
        )


def test_network_tools_are_not_dangerous():
    tools = create_network_tools()

    for tool in tools:
        assert not is_dangerous(tool)


def test_network_tools_register():
    registry = ToolRegistry()

    registry.register_all(
        create_network_tools()
    )

    assert registry.count() == 2


def test_network_discovery():
    api = ToolAPI()

    api.register_all(
        create_network_tools()
    )

    results = api.find(
        category="network"
    )

    assert len(results) == 2


def test_network_capability_discovery():
    api = ToolAPI()

    api.register_all(
        create_network_tools()
    )

    results = api.find(
        capability="network"
    )

    assert len(results) == 2


def test_network_get_local_request():
    server = start_test_server()

    try:
        port = server.server_port

        network = NetworkTool()

        result = network.get(
            f"http://127.0.0.1:{port}"
        )

        assert result["status"] == 200
        assert result["body"] == "RIYA network test"

    finally:
        server.shutdown()
        server.server_close()


def test_network_head_local_request():
    server = start_test_server()

    try:
        port = server.server_port

        network = NetworkTool()

        result = network.head(
            f"http://127.0.0.1:{port}"
        )

        assert result["status"] == 200

    finally:
        server.shutdown()
        server.server_close()


def test_network_get_through_api():
    server = start_test_server()

    try:
        port = server.server_port

        api = ToolAPI()

        api.register_all(
            create_network_tools()
        )

        result = api.execute(
            "network.get",
            f"http://127.0.0.1:{port}",
        )

        assert result.success
        assert result.value["status"] == 200
        assert result.value["body"] == "RIYA network test"

    finally:
        server.shutdown()
        server.server_close()

def test_network_get_through_api():
    api = ToolAPI()

    api.register_all(
        create_network_tools()
    )

    result = api.execute(
        "network.get",
        "https://example.com",
    )

    assert result.success
    assert result.value["status"] == 200
