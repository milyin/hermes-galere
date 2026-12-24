"""Import GitHub App keys once. Only the interactive CLI accepts a filesystem path."""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import re
import stat
import sys
from pathlib import Path

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from . import host
from .store import Error, encode

MAX_PEM = 64 * 1024
APP_ID = re.compile(r"[1-9][0-9]{0,15}")


def valid_id(value):
    return bool(APP_ID.fullmatch(value)) and int(value) <= 2**53 - 1


def _rsa(pem):
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ValueError
    return key


def signing_key(app_id, secret):
    """The runtime accepts only credentials from Hermes. Never interpret a secret as a path."""
    try:
        value = json.loads(secret)[str(app_id)].strip()
        return _rsa(base64.b64decode(value, validate=True))
    except (ValueError, KeyError, TypeError, AttributeError, UnsupportedAlgorithm):
        raise Error(
            f"Import a .pem for GitHub App {app_id} in Galère or run hermes galere-import-key."
        ) from None


class KeyFileError(Error):
    """The interactive importer can retry file selection without repeating the App ID."""


def _encoded_pem(raw):
    # Reject concatenated keys, pasted paths and unrelated text before writing any secret.
    if not isinstance(raw, bytes) or len(raw) > MAX_PEM:
        raise KeyFileError("Choose a GitHub App .pem file up to 64 KiB.")
    try:
        if not re.fullmatch(
            rb"-----BEGIN ((?:RSA )?PRIVATE KEY)-----\s+[a-zA-Z0-9+/=\s]+-----END \1-----", raw.strip()
        ):
            raise ValueError
        _rsa(raw)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise KeyFileError(
            "Choose one unencrypted RSA private key downloaded from your GitHub App."
        ) from None
    return base64.b64encode(raw).decode("ascii")


def _existing_keys(value):
    value = (value or "").strip()
    if not value:
        return {}
    try:
        mapping = json.loads(value)
        if isinstance(mapping, dict) and all(valid_id(k) and isinstance(v, str) for k, v in mapping.items()):
            return mapping
    except ValueError:
        pass
    raise Error("Check the existing App ID map in Hermes GitHub keys before importing.")


def app_ids(secret):
    """Only numeric IDs leave the owner scope."""
    return sorted(map(int, _existing_keys(secret)))


def _load():
    try:
        credentials = host.credential_store()
        previous_value = credentials.get(host.KEYS)
    except Exception:
        raise Error("Hermes could not open the default profile's secret store.") from None
    keys = _existing_keys(previous_value)
    return credentials, keys


def _save(credentials, keys):
    # Never carry paths or malformed secrets into a new map.
    for number, value in keys.items():
        try:
            _rsa(base64.b64decode(value, validate=True))
        except (ValueError, TypeError, UnsupportedAlgorithm):
            raise Error(f"Repair the existing GitHub key for App {number} first.") from None
    encoded = encode(keys)
    try:
        credentials.set(host.KEYS, encoded, level="agent")
        # Verify the complete map, including the other App bindings.
        confirmed = credentials.get(host.KEYS) == encoded
    except Exception:
        # Hermes or an external provider can include input in an exception.
        confirmed = False
    if not confirmed:
        raise Error(
            "Hermes could not save and verify GitHub keys. Keep the .pem file and check "
            "the default profile's secret settings."
        )


def remove_key(app_id):
    """Called under the same lock as import, after checking active assignments."""
    credentials, keys = _load()
    if str(app_id) not in keys:
        raise Error("App no longer saved. Refresh the list.")
    del keys[str(app_id)]
    _save(credentials, keys)


def import_key(app_id, raw, *, replace=False):
    """Return False if replacing an existing secret needs the operator's consent."""
    store, staff = host.installation()
    if staff:
        raise Error("Switch to the default Hermes profile to import GitHub App keys.")
    app_id = str(app_id)
    if not valid_id(app_id) or type(replace) is not bool:
        raise Error("Enter the numeric GitHub App ID before importing the key.")
    value = _encoded_pem(raw)
    with host.lock(store.root / "github-keys.lock"):
        credentials, keys = _load()
        if app_id in keys and keys[app_id] != value and not replace:
            return False
        keys[app_id] = value
        _save(credentials, keys)
    return True


def _read_file(value):
    # A misconfigured pipe must not hang the interactive importer.
    def open_file(path, flags):
        return os.open(path, flags | os.O_NONBLOCK | os.O_NOCTTY)

    if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
        value = value[1:-1]
    try:
        with open(Path(value).expanduser(), "rb", opener=open_file) as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError
            return source.read(MAX_PEM + 1)
    except (OSError, RuntimeError, ValueError):
        raise KeyFileError("Cannot read the .pem file. Check its location and permissions.") from None


def import_parser(parser):
    parser.description = (
        "Import a GitHub App private key into the default Hermes profile.\n"
        "The bot uses it for GitHub access. Approve work from your own account.\n"
        "Find the numeric App ID in GitHub → Developer settings → GitHub Apps → Edit.\n"
        "Download a .pem from Credentials → Key pairs. Hermes reads the file once."
    )
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.epilog = (
        "Interactive import\n  hermes galere-import-key\n"
        "  Enter the App ID, then a path such as ~/Downloads/my-app.pem at the hidden prompt.\n\n"
        "Read PEM contents from standard input\n  hermes galere-import-key --app-id 123456 < app.pem\n\n"
        "Open hermes webapp → Galère → Prerequisites → Check again.\n"
        "When ready, choose Connect a project → Verify access.\n"
        "Key import and rotation https://milyin.github.io/hermes-galere/docs/keys/"
    )
    parser.add_argument(
        "--app-id", metavar="ID", help="Numeric App ID from registration. Required for piped input."
    )
    parser.add_argument(
        "--replace", action="store_true", help="Replace this App's key for all projects without asking."
    )
    parser.set_defaults(func=import_command)


def import_command(args):
    """A terminal supplies a path. Unattended invocations supply only PEM bytes on stdin."""
    try:
        interactive = sys.stdin.isatty()
        if interactive:
            print("Use the App ID from GitHub → Developer settings → GitHub Apps → Edit.")
            app_id = args.app_id
            while not app_id:
                value = input("GitHub App ID (numeric): ").strip()
                if not value:
                    raise SystemExit("Import cancelled.")
                if valid_id(value):
                    app_id = value
                else:
                    print("Use the number next to App ID. Client and installation IDs are separate.")
        else:
            if not args.app_id:
                raise Error("Supply --app-id and pipe the PEM contents on standard input.")
            app_id = args.app_id
        if not valid_id(app_id):
            raise Error("Use the numeric App ID from the GitHub App registration.")
        if interactive:
            print("Enter the path on this machine. Only the key is saved. Press Ctrl+C to cancel.")
        while True:
            try:
                if interactive:
                    path = getpass.getpass("Path to downloaded .pem file (hidden): ").strip()
                    if not path:
                        raise SystemExit("Import cancelled.")
                    raw = _read_file(path)
                else:
                    raw = sys.stdin.buffer.read(MAX_PEM + 1)
                saved = import_key(app_id, raw, replace=args.replace)
                break
            except KeyFileError as exc:
                if not interactive:
                    raise
                print(f"{exc} Try again or press Ctrl+C to cancel.")
        if not saved:
            if not interactive:
                raise Error("A key is already stored for this App. Use --replace to change it.")
            if input(f"Replace the key for App {app_id} across all projects? [y/N] ").strip().lower() not in (
                "y",
                "yes",
            ):
                print("Key unchanged.")
                return
            import_key(app_id, raw, replace=True)
        print(f"Imported the key for GitHub App {app_id} into Hermes. You can delete the download.")
        print(
            "Open hermes webapp → Galère → Prerequisites → Check again.\n"
            "For a new project choose Connect a project → Verify access. "
            "For an existing one use Project → GitHub access → Verify access."
        )
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("Import cancelled.") from None
    except Error as exc:
        raise SystemExit(str(exc)) from None
    except OSError:
        raise SystemExit("Could not import the key. Check file permissions.") from None
