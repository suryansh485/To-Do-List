import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


APP_DIRECTORY = Path(__file__).resolve().parent
DATABASE_PATH = APP_DIRECTORY / "tasks.db"


def current_timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@contextmanager
def connect(database_path=DATABASE_PATH):
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()
    finally:
        connection.close()


def initialize_database(database_path=DATABASE_PATH):
    with connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 120),
                completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0, 1)),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


def task_as_dict(row):
    task = dict(row)
    task["completed"] = bool(task["completed"])
    return task


def list_tasks(database_path=DATABASE_PATH):
    with connect(database_path) as connection:
        rows = connection.execute(
            "SELECT id, title, completed, created_at, updated_at "
            "FROM tasks ORDER BY id DESC"
        ).fetchall()
    return [task_as_dict(row) for row in rows]


def create_task(title, database_path=DATABASE_PATH):
    title = title.strip() if isinstance(title, str) else ""
    if not title or len(title) > 120:
        raise ValueError("Task title must be between 1 and 120 characters.")

    now = current_timestamp()
    with connect(database_path) as connection:
        cursor = connection.execute(
            "INSERT INTO tasks (title, created_at, updated_at) VALUES (?, ?, ?)",
            (title, now, now),
        )
        row = connection.execute(
            "SELECT id, title, completed, created_at, updated_at "
            "FROM tasks WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
    return task_as_dict(row)


def update_task(task_id, changes, database_path=DATABASE_PATH):
    if not changes or set(changes) - {"title", "completed"}:
        raise ValueError("Provide a task title or completion status to update.")

    assignments = []
    values = []
    if "title" in changes:
        title = changes["title"]
        title = title.strip() if isinstance(title, str) else ""
        if not title or len(title) > 120:
            raise ValueError("Task title must be between 1 and 120 characters.")
        assignments.append("title = ?")
        values.append(title)
    if "completed" in changes:
        completed = changes["completed"]
        if not isinstance(completed, bool):
            raise ValueError("Completion status must be true or false.")
        assignments.append("completed = ?")
        values.append(int(completed))

    assignments.append("updated_at = ?")
    values.append(current_timestamp())
    values.append(task_id)

    with connect(database_path) as connection:
        cursor = connection.execute(
            f"UPDATE tasks SET {', '.join(assignments)} WHERE id = ?",
            values,
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute(
            "SELECT id, title, completed, created_at, updated_at "
            "FROM tasks WHERE id = ?",
            (task_id,),
        ).fetchone()
    return task_as_dict(row)


def delete_task(task_id, database_path=DATABASE_PATH):
    with connect(database_path) as connection:
        cursor = connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    return cursor.rowcount > 0


def clear_completed(database_path=DATABASE_PATH):
    with connect(database_path) as connection:
        cursor = connection.execute("DELETE FROM tasks WHERE completed = 1")
    return cursor.rowcount


class TodoRequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(APP_DIRECTORY), **kwargs)

    def send_json(self, status, data):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ValueError("Invalid request body length.") from None
        if length > 16_384:
            raise ValueError("Request body is too large.")
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ValueError("Request body must be valid JSON.") from None
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/tasks":
            self.send_json(200, list_tasks())
        elif path == "/api/stats":
            tasks = list_tasks()
            completed = sum(task["completed"] for task in tasks)
            self.send_json(
                200,
                {"total": len(tasks), "completed": completed, "active": len(tasks) - completed},
            )
        elif path.startswith("/api/"):
            self.send_json(404, {"error": "API endpoint not found."})
        else:
            super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/tasks":
            try:
                task = create_task(self.read_json().get("title"))
            except ValueError as error:
                self.send_json(400, {"error": str(error)})
                return
            self.send_json(201, task)
        elif path == "/api/tasks/clear-completed":
            deleted = clear_completed()
            self.send_json(200, {"deleted": deleted})
        else:
            self.send_json(404, {"error": "API endpoint not found."})

    def do_PUT(self):
        path = urlparse(self.path).path
        prefix = "/api/tasks/"
        if not path.startswith(prefix):
            self.send_json(404, {"error": "API endpoint not found."})
            return
        try:
            task_id = int(path[len(prefix):])
            if task_id < 1:
                raise ValueError
            task = update_task(task_id, self.read_json())
        except ValueError as error:
            message = str(error) or "Task ID must be a positive integer."
            self.send_json(400, {"error": message})
            return
        if task is None:
            self.send_json(404, {"error": "Task not found."})
            return
        self.send_json(200, task)

    def do_DELETE(self):
        path = urlparse(self.path).path
        prefix = "/api/tasks/"
        if not path.startswith(prefix):
            self.send_json(404, {"error": "API endpoint not found."})
            return
        try:
            task_id = int(path[len(prefix):])
            if task_id < 1:
                raise ValueError
        except ValueError:
            self.send_json(400, {"error": "Task ID must be a positive integer."})
            return
        if not delete_task(task_id):
            self.send_json(404, {"error": "Task not found."})
            return
        self.send_json(200, {"deleted": True})


def main():
    initialize_database()
    server = ThreadingHTTPServer(("127.0.0.1", 8000), TodoRequestHandler)
    print("To-do tracker running at http://127.0.0.1:8000")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping to-do tracker.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
