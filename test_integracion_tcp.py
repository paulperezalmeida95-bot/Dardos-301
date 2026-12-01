"""Pruebas de integración TCP locales; no sustituyen la prueba entre dos VM/LAN."""
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
PYTHON = sys.executable


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class TcpIntegrationTests(unittest.TestCase):
    def launch_server(self, port, server_input):
        process = subprocess.Popen(
            [PYTHON, "server.py", str(port)], cwd=PROJECT,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True,
        )
        process.stdin.write(server_input)
        process.stdin.flush()
        time.sleep(0.3)
        return process

    def test_client_servidor_intercambian_estado_y_ganador(self):
        port = free_port()
        server = self.launch_server(port, "60\n60\n60\n60\n1\n60\n")
        client = None
        try:
            client = subprocess.Popen(
                [PYTHON, "client.py", "127.0.0.1", str(port)], cwd=PROJECT,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True,
            )
            client_out, _ = client.communicate("0\n0\n0\n", timeout=12)
            server_out, _ = server.communicate(timeout=12)
            self.assertEqual(client.returncode, 0, client_out)
            self.assertEqual(server.returncode, 0, server_out)
            self.assertIn("Jugador 1 gana la partida", client_out)
            self.assertIn("Jugador 1 gana la partida", server_out)
            self.assertIn("Jugador 1: 0", client_out)
        finally:
            for process in (client, server):
                if process is not None and process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)

    def test_servidor_detecta_desconexion_del_cliente(self):
        port = free_port()
        server = self.launch_server(port, "60\n60\n60\n")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
                client.recv(4096)  # Estado inicial; luego el cliente cierra sin jugar.
            server_out, _ = server.communicate(timeout=8)
            self.assertEqual(server.returncode, 0, server_out)
            self.assertIn("Partida interrumpida", server_out)
            self.assertTrue(
                "desconectó" in server_out or "Broken pipe" in server_out,
                server_out,
            )
        finally:
            if server.poll() is None:
                server.kill()
                server.wait(timeout=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
