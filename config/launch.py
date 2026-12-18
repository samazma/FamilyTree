"""Launch the local Django server and open its editor once it responds."""
import os
from http.client import HTTPConnection, HTTPException
from threading import Thread
from time import sleep
import webbrowser

from django.core.management import execute_from_command_line


ADDRESS = "127.0.0.1:8000"


def ready():
    conn = HTTPConnection(ADDRESS, timeout=1)
    try:
        conn.request("HEAD", "/")
        return conn.getresponse().status in (200, 302, 405)
    except (OSError, HTTPException):
        return False
    finally:
        conn.close()


def open_editor():
    for _ in range(45):
        if ready():
            webbrowser.open(f"http://{ADDRESS}/")
            return
        sleep(0.25)


if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    if ready():
        open_editor()
    else:
        Thread(target=open_editor, daemon=True).start()
        execute_from_command_line(["manage.py", "runserver", ADDRESS, "--noreload"])
