import multiprocessing

from episodes.analysis import analyze_document


def run_analysis(arguments: tuple, timeout: float):
    worker = PersistentAnalyzer()
    try:
        return worker.run(arguments, timeout)
    finally:
        worker.close()


def _persistent_worker(connection):
    """Keep the local model in this isolated process between jobs."""
    try:
        while True:
            arguments = connection.recv()
            if arguments is None:
                break
            try:
                response = (200, analyze_document(*arguments))
            except ValueError as error:
                response = (422, {"error": str(error)})
            except Exception:  # noqa: BLE001 - never send raw model errors or patient data across IPC
                response = (
                    500,
                    {"error": "Не удалось выполнить анализ документа. Проверьте конфигурацию модели."},
                )
            connection.send(response)
    except (BrokenPipeError, EOFError):
        pass
    finally:
        connection.close()


class PersistentAnalyzer:
    """One exclusive slot; a timeout destroys that process, not the API server."""

    def __init__(self):
        self.process = None
        self.connection = None

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None
        if self.process is not None:
            self.process.join(timeout=0.2)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(timeout=2)
            if self.process.is_alive():
                self.process.kill()
                self.process.join(timeout=2)
            self.process.close()
            self.process = None

    def run(self, arguments, timeout):
        if self.process is None or not self.process.is_alive():
            self.close()
            context = multiprocessing.get_context("spawn")
            parent, child = context.Pipe()
            process = context.Process(target=_persistent_worker, args=(child,), daemon=True)
            try:
                process.start()
            except BaseException:
                parent.close()
                child.close()
                raise
            child.close()
            self.process, self.connection = process, parent
        try:
            self.connection.send(arguments)
            if self.connection.poll(timeout):
                return self.connection.recv()
            self.close()
            return 504, {"error": "Превышено время анализа документа."}
        except (BrokenPipeError, EOFError, OSError):
            self.close()
            return 503, {"error": "Исполнитель анализа завершился аварийно."}
