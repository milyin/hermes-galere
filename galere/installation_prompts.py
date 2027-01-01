"""Edit the installation's existing override resources with revision checks."""

import io
import os
from tempfile import NamedTemporaryFile

from ruamel.yaml import YAML

from . import documents, host, logs
from . import prompt_templates as templates
from .safe_text import public
from .store import Error

FILES = {"staff": templates.STAFF_FILE, "standalone": templates.OLLAMA_FILE}


def _file(store, kind):
    if not isinstance(kind, str) or kind not in FILES:
        raise Error("Choose Staff instructions or the standalone Ollama system prompt.")
    path = store.root / FILES[kind]
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise Error("Use a regular installation prompt file.")
    return path


def _content(path):
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except UnicodeError:
        raise Error("Save the installation prompt file as UTF-8.") from None
    return documents.checked(text)


def _values(path, text, kind):
    if text is None:
        return {}
    if kind == "standalone":
        return {"ollama": templates.standalone_text(text.strip())}
    return templates.staff_overrides(documents.parse_prompt_resource(text, path.name))


def read(store, kind):
    path = _file(store, kind)
    text = _content(path)
    overrides = _values(path, text, kind)
    if kind == "staff":
        defaults, slots = templates.installation(), templates.INSTALLATION
    else:
        defaults = templates.local_instructions(templates.ROOT)
        slots = {"ollama": ()}
    return {
        "file": path.name,
        "revision": documents.digest(text) if text is not None else "absent",
        "slots": slots,
        "entries": {
            name: {"text": logs.redact(overrides.get(name, default)), "overridden": name in overrides}
            for name, default in defaults.items()
        },
    }


def save(store, data):
    kind, name = data.get("kind"), data.get("name")
    if "text" not in data:
        raise Error("Supply edited text or null to restore the packaged default.")
    text = data["text"]
    if text is not None:
        if not isinstance(text, str) or not text.strip() or len(text) > 32000:
            raise Error("Write 1–32,000 characters, or restore the packaged default.")
        public(text)
        if logs.redact(text) != text:
            raise Error("Remove credentials from the instruction before saving.")
    with host.lock(store.root / "host.lock"):
        path = _file(store, kind)
        current = _content(path)
        revision = documents.digest(current) if current is not None else "absent"
        if data.get("revision") != revision:
            raise Error("Installation instructions changed. Reload the current wording before saving.")
        overrides = _values(path, current, kind)
        if kind == "staff":
            if not isinstance(name, str) or name not in templates.INSTALLATION:
                raise Error("Choose a Staff instruction from the installation.")
            yaml = YAML()
            edits = yaml.load(current) if current is not None else {}
            if text is None:
                edits.pop(name, None)
            else:
                templates.staff_overrides({name: text})
                edits[name] = text
            output = io.StringIO()
            yaml.dump(edits, output)
            updated = output.getvalue() if edits or overrides else None
        else:
            if name != "ollama":
                raise Error("Choose the standalone Ollama system prompt.")
            updated = templates.standalone_text(text.strip()) + "\n" if text is not None else None
        if updated is None:
            path.unlink(missing_ok=True)
        elif updated != current:
            documents.checked(updated)
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
                try:
                    tmp.write(updated)
                    tmp.flush()
                    os.replace(tmp.name, path)
                finally:
                    if os.path.exists(tmp.name):
                        os.unlink(tmp.name)
        return read(store, kind)
