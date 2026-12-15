"""Backend 1 (preferred for USB): the prebuilt llama.cpp `llama-server` binary.
No compiler or Python wheel needed. Runs on 127.0.0.1 only, never the network."""
import atexit, http.client, json, os, socket, subprocess, threading, time
from pathlib import Path
from .base import AIError, StopRequested, GenResult, LLMEngine

class _BadRequest(Exception):
    pass

def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

class LlamaServerEngine(LLMEngine):
    def __init__(self, binary, model_path, log_path, n_ctx=4096, threads=None, load_timeout=180, request_timeout=300):
        self.binary, self.model_path, self.log_path = Path(binary), Path(model_path), Path(log_path)
        self.n_ctx, self.threads = n_ctx, threads or max(1, (os.cpu_count() or 2) - 1)
        self.load_timeout, self.request_timeout = load_timeout, request_timeout
        self.proc, self.port, self._log = None, None, None

    # ---- lifecycle -------------------------------------------------------
    def load(self):
        if not self.binary.exists():
            raise AIError(f"llama-server not found: {self.binary}")
        if not self.model_path.exists():
            raise AIError(f"Model file not found: {self.model_path}")
        if os.name != "nt" and not os.access(self.binary, os.X_OK):
            try:
                os.chmod(self.binary, 0o755)
            except OSError:
                pass
            if not os.access(self.binary, os.X_OK):
                raise AIError("llama-server is not executable (exFAT/FAT USB drives often mount without exec permission). "
                              "Remount the USB with the 'exec' option, or copy the tools/llama.cpp folder to your home directory.")
        self.port = _free_port()
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_path, "wb")
        env = dict(os.environ)
        env["LD_LIBRARY_PATH"] = str(self.binary.parent) + os.pathsep + env.get("LD_LIBRARY_PATH", "")
        cmd = [str(self.binary), "-m", str(self.model_path), "--host", "127.0.0.1", "--port", str(self.port),
               "-c", str(self.n_ctx), "-t", str(self.threads)]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.proc = subprocess.Popen(cmd, stdout=self._log, stderr=subprocess.STDOUT, env=env,
                                         cwd=str(self.binary.parent), creationflags=flags)
        except OSError as e:
            self._log.close(); self._log = None
            raise AIError(f"Could not start llama-server: {e}")
        if not getattr(self, "_atexit_set", False):
            atexit.register(self.unload)
            self._atexit_set = True
        deadline = time.time() + self.load_timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise AIError(f"llama-server exited (code {self.proc.returncode}). Log tail:\n{self._tail()}")
            if self._healthy():
                self.loaded = True
                return
            time.sleep(0.3)
        self.unload()
        raise AIError(f"Model did not finish loading within {self.load_timeout}s (low RAM or slow USB?).")

    def unload(self):
        self.loaded = False
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self._log:
            try: self._log.close()
            except OSError: pass
            self._log = None

    def _tail(self, n=800):
        try:
            return self.log_path.read_bytes()[-n:].decode("utf-8", "replace")
        except OSError:
            return "(no log)"

    def _healthy(self):
        try:
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
            c.request("GET", "/health")
            ok = c.getresponse().status == 200
            c.close()
            return ok
        except (OSError, http.client.HTTPException):
            return False

    # ---- generation ------------------------------------------------------
    def _body(self, messages, max_tokens, temperature, schema):
        body = {"messages": messages, "max_tokens": max_tokens, "temperature": temperature, "stream": True}
        if schema:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "result", "strict": True, "schema": schema}}
        return body

    def generate(self, messages, max_tokens=512, schema=None, cancel=None, temperature=0.1):
        if not self.loaded:
            raise AIError("Model is not loaded.")
        t0 = time.time()
        try:
            text, n, finish = self._stream(self._body(messages, max_tokens, temperature, schema), cancel)
        except _BadRequest:
            # Some llama.cpp builds reject response_format; retry unconstrained (caller validates JSON).
            text, n, finish = self._stream(self._body(messages, max_tokens, temperature, None), cancel)
        return GenResult(text, n, round(time.time() - t0, 2), finish == "length")

    def _stream(self, body, cancel):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.request_timeout)
        done = threading.Event()
        sock_ref = []
        def watch():
            while not done.is_set():
                if cancel.wait(0.1):
                    # conn.sock becomes None once the response is marked will_close, so keep our own reference
                    try: sock_ref[0].shutdown(socket.SHUT_RDWR)
                    except (OSError, IndexError, AttributeError): pass
                    return
        try:
            conn.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
            sock_ref.append(conn.sock)
            if cancel is not None:
                threading.Thread(target=watch, daemon=True).start()
            resp = conn.getresponse()
            if resp.status == 400:
                raise _BadRequest(resp.read(300).decode("utf-8", "replace"))
            if resp.status != 200:
                raise AIError(f"llama-server error {resp.status}: {resp.read(300).decode('utf-8', 'replace')}")
            parts, n, finish = [], 0, None
            for raw in resp:
                if cancel is not None and cancel.is_set():
                    raise StopRequested("Stopped by user.")
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    obj = json.loads(payload)
                except ValueError:
                    continue
                ch = obj.get("choices") or []
                piece = (ch[0].get("delta") or {}).get("content") if ch else None
                if piece:
                    parts.append(piece); n += 1
                if ch and ch[0].get("finish_reason"):
                    finish = ch[0]["finish_reason"]
            if cancel is not None and cancel.is_set():
                raise StopRequested("Stopped by user.")
            return "".join(parts), n, finish
        except (OSError, http.client.HTTPException) as e:
            if cancel is not None and cancel.is_set():
                raise StopRequested("Stopped by user.")
            raise AIError(f"Lost connection to llama-server: {e}")
        finally:
            done.set()
            conn.close()
